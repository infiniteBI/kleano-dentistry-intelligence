"""
refresh_tracker.py — build / refresh the Treatment Follow-Up Tracker workbook
==============================================================================
Pulls the tracker tables from Postgres (dbt_dev.tracker_*), writes them into
excel/treatment_followup_tracker.xlsx, and lays the tracker logic on top as
Excel formulas (XLOOKUP, MAXIFS/MINIFS, LET + IFS, FILTER/SORTBY/CHOOSECOLS,
UNIQUE/HSTACK, COUNTIFS/SUMIFS/AVERAGEIFS).

Staff entries in the Task Tracker (Call Result, Last Call Date, Call Notes)
are read from the existing workbook and written back by Task ID, so they
survive every refresh.

The same follow-up logic is also computed independently in pandas; the
Dashboard's reconciliation check compares the two when the workbook opens.

Usage (from the repo root):
    python excel/refresh_tracker.py
"""

import os
import re
from datetime import datetime
from pathlib import Path

import pandas as pd
import xlsxwriter
from xlsxwriter.utility import xl_rowcol_to_cell, xl_col_to_name
from xlsxwriter.worksheet import FUTURE_FUNCTIONS, Worksheet
from dotenv import load_dotenv
from sqlalchemy import create_engine

HERE     = Path(__file__).resolve().parent
REPO     = HERE.parent
OUT_PATH = HERE / "treatment_followup_tracker.xlsx"
AS_OF    = pd.Timestamp("2026-06-01")   # last date in the dataset ("today")

MANUAL_COLS   = ["Call Result", "Last Call Date", "Call Notes"]
CALL_RESULTS  = ["Scheduled", "Left voicemail", "No answer", "Will call back",
                 "Declined treatment", "Wrong number"]
AGE_BUCKETS   = ["0-30", "31-60", "61-90", "91-180", "180+"]
HIGH_FEE      = 1500


# =============================================================================
# Formula helper — makes newer Excel functions safe in the file format
# =============================================================================
_FUNC_RE  = re.compile(r"(?<![\w.])([A-Z][A-Z0-9.]*)\(")
_SPILL_RE = re.compile(r"(?<![\w\[])(\$?[A-Z]{1,3}\$?\d+)#")
_THISROW_RE = re.compile(r"\[@([^\[\]]+)\]")


def fx(formula: str) -> str:
    """Prefix future/dynamic functions (_xlfn. / _xlfn._xlws.), convert
    spill references (A5#) to ANCHORARRAY(A5), and write [@Col] as
    [@[Col]] so it is stored as [[#This Row],[Col]]. LET variables are
    written with the _xlpm. prefix directly in the formulas below."""
    f = _THISROW_RE.sub(r"[@[\1]]", formula)
    f = _SPILL_RE.sub(r"ANCHORARRAY(\1)", f)

    def expand(m):
        kind = FUTURE_FUNCTIONS.get(m.group(1))
        if kind is None:
            return m.group(0)
        return ("_xlfn._xlws." if kind == 2 else "_xlfn.") + m.group(0)

    return _FUNC_RE.sub(expand, f)


def table_cell_formula(formula: str) -> str:
    """Structured-reference '@' → '[#This Row],' as stored in the file."""
    return Worksheet._prepare_table_formula(fx(formula))


# =============================================================================
# 1. Pull data
# =============================================================================
def load_data():
    load_dotenv(REPO / ".env")
    engine = create_engine(
        f"postgresql+psycopg2://{os.getenv('DB_USER')}:{os.getenv('DB_PASSWORD')}"
        f"@{os.getenv('DB_HOST', 'localhost')}:{os.getenv('DB_PORT', '5432')}"
        f"/{os.getenv('DB_NAME')}"
    )
    q = lambda t: pd.read_sql(f"SELECT * FROM dbt_dev.{t}", engine)
    data = {
        "tasks":    q("tracker_tasks").sort_values("task_id"),
        "preauths": q("tracker_preauths").sort_values("preauth_id"),
        "plan":     q("tracker_plan_items").sort_values("plan_item_id"),
        "appts":    q("tracker_appointments").sort_values("appointment_id"),
        "patients": q("tracker_patients").sort_values("patient_id"),
    }
    for df in data.values():
        for col in df.columns:
            if col.startswith("date") or col.endswith("_date"):
                df[col] = pd.to_datetime(df[col])
        df.reset_index(drop=True, inplace=True)
    return data


# =============================================================================
# 2. Independent pandas version of the tracker logic (for reconciliation)
# =============================================================================
def expected_results(d):
    t = (d["tasks"]
         .merge(d["preauths"], on="preauth_id", how="left")
         .merge(d["plan"][["plan_item_id", "ada_code", "tooth", "planned_fee"]],
                on="plan_item_id", how="left"))
    t["key"] = t["patient_id"].astype(str) + "|" + t["ada_code"] + "|" + t["tooth"]
    a = d["appts"].copy()
    a["key"] = a["patient_id"].astype(str) + "|" + a["ada_code"] + "|" + a["tooth"]

    m = t[["task_id", "key", "date_received"]].merge(a, on="key", how="left")
    m = m[m["appointment_date"] >= m["date_received"]]
    done  = m[m["appointment_status"] == "Completed"].groupby("task_id")["appointment_date"].max()
    sched = m[m["appointment_status"] == "Scheduled"].groupby("task_id")["appointment_date"].min()

    t["status"] = "Needs outreach"
    t.loc[t["task_id"].isin(sched.index), "status"] = "Scheduled"
    t.loc[t["task_id"].isin(done.index), "status"] = "Completed"

    need  = t["status"] == "Needs outreach"
    insured_ok = t["result"].isin(["Approved", "Partial"])
    return {
        "Tasks":                         len(t),
        "Completed":                     int((t["status"] == "Completed").sum()),
        "Scheduled":                     int((t["status"] == "Scheduled").sum()),
        "Needs outreach":                int(need.sum()),
        "Approved/partial not scheduled $": round(float(t.loc[need & insured_ok, "planned_fee"].sum()), 2),
        "Closed tasks not scheduled":    int(((t["task_status"] == "Closed") & need).sum()),
        "Denied pre-auths":              int((d["preauths"]["result"] == "Denied").sum()),
    }


# =============================================================================
# 3. Keep staff entries from the previous workbook
# =============================================================================
def read_manual_entries(path):
    if not path.exists():
        return {}
    from openpyxl import load_workbook
    ws = load_workbook(path, data_only=False)["Task Tracker"]
    header_row = next(r for r in range(1, 15) if ws.cell(r, 1).value == "Task ID")
    headers = {ws.cell(header_row, c).value: c for c in range(1, ws.max_column + 1)}
    keep = {}
    for r in range(header_row + 1, ws.max_row + 1):
        task_id = ws.cell(r, 1).value
        if task_id is None:
            continue
        vals = {c: ws.cell(r, headers[c]).value for c in MANUAL_COLS if c in headers}
        if any(v not in (None, "") for v in vals.values()):
            keep[int(task_id)] = vals
    return keep


# =============================================================================
# 4. Build the workbook
# =============================================================================
def build(d, manual, expected, path):
    wb = xlsxwriter.Workbook(str(path))
    wb.set_calc_mode("auto")
    wb.set_properties({"title": "Treatment Follow-Up Tracker",
                       "subject": "Kleano Dentistry — pre-auth and treatment follow-up"})

    # ---------- formats ----------
    F = {
        "title":  wb.add_format({"bold": True, "font_size": 18, "font_color": "#1F3864"}),
        "sub":    wb.add_format({"italic": True, "font_color": "#595959"}),
        "h2":     wb.add_format({"bold": True, "font_size": 12, "font_color": "#1F3864",
                                 "bottom": 2, "bottom_color": "#1F3864"}),
        "hdr":    wb.add_format({"bold": True, "bg_color": "#1F3864", "font_color": "white",
                                 "border": 1, "text_wrap": True, "valign": "vcenter"}),
        "label":  wb.add_format({"font_color": "#404040"}),
        "kpi":    wb.add_format({"bold": True, "font_size": 14, "num_format": "#,##0"}),
        "kpi$":   wb.add_format({"bold": True, "font_size": 14, "num_format": "$#,##0"}),
        "kpi%":   wb.add_format({"bold": True, "font_size": 14, "num_format": "0.0%"}),
        "kpid":   wb.add_format({"bold": True, "font_size": 14, "num_format": "0.0"}),
        "int":    wb.add_format({"num_format": "#,##0"}),
        "money":  wb.add_format({"num_format": "$#,##0"}),
        "money2": wb.add_format({"num_format": "$#,##0.00"}),
        "pct":    wb.add_format({"num_format": "0.0%"}),
        "dec":    wb.add_format({"num_format": "0.0"}),
        "date":   wb.add_format({"num_format": "mm/dd/yyyy;;"}),
        "input":  wb.add_format({"bg_color": "#FFF2CC", "border": 1}),
        "inputd": wb.add_format({"bg_color": "#FFF2CC", "border": 1, "num_format": "mm/dd/yyyy"}),
        "wrap":   wb.add_format({"text_wrap": True, "valign": "top"}),
        "bold":   wb.add_format({"bold": True}),
        "ok":     wb.add_format({"bold": True, "font_color": "#006100", "bg_color": "#C6EFCE"}),
        "bad":    wb.add_format({"bold": True, "font_color": "#9C0006", "bg_color": "#FFC7CE"}),
        "green":  wb.add_format({"font_color": "#006100", "bg_color": "#C6EFCE"}),
        "amber":  wb.add_format({"font_color": "#7F6000", "bg_color": "#FFEB9C"}),
        "red":    wb.add_format({"font_color": "#9C0006", "bg_color": "#FFC7CE"}),
        "blue":   wb.add_format({"font_color": "#1F3864", "bg_color": "#DDEBF7"}),
        "tooth":  wb.add_format({"bold": True, "align": "center", "border": 1, "bg_color": "#F2F2F2"}),
        "toothv": wb.add_format({"align": "center", "border": 1, "num_format": "0;;\"\""}),
    }

    sheets = {name: wb.add_worksheet(name) for name in [
        "About", "Dashboard", "Call List", "Task Tracker", "Denials",
        "Tooth & Code", "data_preauths", "data_plan", "data_appts",
        "data_patients", "Settings"]}

    clinics = sorted(d["preauths"]["clinic_name"].dropna().unique())

    # ---------- Settings ----------
    s = sheets["Settings"]
    s.set_column("A:A", 34); s.set_column("B:B", 22); s.set_column("C:C", 22)
    s.set_column("D:D", 4);  s.set_column("E:G", 24)
    s.write("A1", "Settings & lists", F["title"])
    s.write("A3", "Setting", F["hdr"]); s.write("B3", "Value", F["hdr"])
    s.write("A4", "As-of date (\"today\")")
    s.write_datetime("B4", AS_OF.to_pydatetime(), F["inputd"])
    s.write("C4", "Use =TODAY() in live use", F["sub"])
    s.write("A5", "High-value threshold (treatment fee)")
    s.write_number("B5", HIGH_FEE, wb.add_format({"bg_color": "#FFF2CC", "border": 1, "num_format": "$#,##0"}))
    s.write("A6", "Last refreshed")
    s.write_datetime("B6", datetime.now(), wb.add_format({"num_format": "mm/dd/yyyy hh:mm"}))
    s.write("A7", "Source")
    s.write("B7", "Postgres dbt_dev.tracker_*")
    wb.define_name("AsOfDate", "=Settings!$B$4")
    wb.define_name("HighFee", "=Settings!$B$5")

    s.write("E3", "Clinic filter", F["hdr"])
    s.write_column("E4", ["All clinics"] + clinics)
    s.write("F3", "Priority filter", F["hdr"])
    s.write_column("F4", ["All", "High", "Medium", "Low"])
    s.write("G3", "Call results", F["hdr"])
    s.write_column("G4", CALL_RESULTS)
    clinic_list_ref = f"=Settings!$E$4:$E${4 + len(clinics)}"
    call_list_ref   = f"=Settings!$G$4:$G${3 + len(CALL_RESULTS)}"

    # ---------- data sheets ----------
    def data_table(ws, name, df, fmt_map, extra_cols=()):
        """Write df as an Excel table; extra_cols = [(header, formula, fmt)]."""
        n = len(df)
        cols = []
        for c in df.columns:
            cols.append({"header": c, "format": fmt_map.get(c)})
        for header, formula, fmt in extra_cols:
            cols.append({"header": header, "formula": fx(formula), "format": fmt})
        width = len(df.columns) + len(extra_cols)
        ws.add_table(0, 0, n, width - 1, {"name": name, "columns": cols,
                                          "style": "Table Style Light 9"})
        for j, c in enumerate(df.columns):
            fmt = fmt_map.get(c)
            for i, v in enumerate(df[c].tolist(), start=1):
                if v is None or (isinstance(v, float) and pd.isna(v)) or v is pd.NaT:
                    ws.write_blank(i, j, None, fmt)
                elif isinstance(v, pd.Timestamp):
                    ws.write_datetime(i, j, v.to_pydatetime(), fmt)
                elif isinstance(v, str):
                    ws.write_string(i, j, v, fmt)
                else:
                    ws.write_number(i, j, float(v), fmt)
        for k, (header, formula, fmt) in enumerate(extra_cols):
            col = len(df.columns) + k
            for i in range(1, n + 1):
                ws.write_formula(i, col, table_cell_formula(formula), fmt)
        ws.set_column(0, width - 1, 16)
        ws.freeze_panes(1, 0)

    data_table(sheets["data_preauths"], "tblPreAuths", d["preauths"],
               {"date_sent": F["date"], "date_received": F["date"],
                "billed_amount": F["money2"], "approved_amount": F["money2"]},
               extra_cols=[
                   ("procedure", 'XLOOKUP([@plan_item_id], tblPlan[plan_item_id], tblPlan[procedure_name], "")', None),
                   ("fee_band", 'IF([@billed_amount]>HighFee, "Over $1,500", "$1,500 or less")', None),
               ])
    data_table(sheets["data_plan"], "tblPlan", d["plan"],
               {"date_planned": F["date"], "planned_fee": F["money2"]})
    data_table(sheets["data_appts"], "tblAppts", d["appts"],
               {"appointment_date": F["date"], "fee": F["money2"]},
               extra_cols=[("match_key", '[@patient_id]&"|"&[@ada_code]&"|"&[@tooth]', None)])
    data_table(sheets["data_patients"], "tblPatients", d["patients"], {})

    # ---------- Task Tracker ----------
    ws = sheets["Task Tracker"]
    ws.write("A1", "Task Tracker — one row per follow-up task", F["title"])
    ws.write("A2", "Grey columns come from the task export; blue columns are formulas; "
                   "yellow columns are for staff and are kept when the data is refreshed.", F["sub"])
    HR = 3  # header row index (0-based) → Excel row 4

    task_cols = [("Task ID", "task_id", None), ("PreAuth ID", "preauth_id", None),
                 ("Task Created", "task_created_date", F["date"]), ("Task Type", "task_type", None),
                 ("Assigned To", "assigned_to", None), ("Task Status", "task_status", None)]
    pa = 'XLOOKUP([@[PreAuth ID]], tblPreAuths[preauth_id], tblPreAuths[{c}], "")'
    pl = 'XLOOKUP([@[Plan Item ID]], tblPlan[plan_item_id], tblPlan[{c}], "")'
    ap = ('{fn}(tblAppts[appointment_date], tblAppts[match_key], [@[Match Key]], '
          'tblAppts[appointment_status], "{s}", tblAppts[appointment_date], ">="&[@[Date Received]])')
    formula_cols = [
        ("Patient ID",       pa.format(c="patient_id"), None),
        ("Patient Name",     'XLOOKUP([@[Patient ID]], tblPatients[patient_id], tblPatients[patient_name], "Not found")', None),
        ("Phone",            'XLOOKUP([@[Patient ID]], tblPatients[patient_id], tblPatients[phone], "")', None),
        ("Clinic",           pa.format(c="clinic_name"), None),
        ("Carrier",          pa.format(c="carrier"), None),
        ("Result",           pa.format(c="result"), None),
        ("Date Received",    pa.format(c="date_received"), F["date"]),
        ("Plan Item ID",     pa.format(c="plan_item_id"), None),
        ("ADA Code",         pl.format(c="ada_code"), None),
        ("Procedure",        pl.format(c="procedure_name"), None),
        ("Tooth",            pl.format(c="tooth"), None),
        ("Treatment Fee",    pl.format(c="planned_fee"), F["money"]),
        ("Approved Amount",  pa.format(c="approved_amount"), F["money"]),
        ("Patient Portion",  '[@[Treatment Fee]]-[@[Approved Amount]]', F["money"]),
        ("Match Key",        '[@[Patient ID]]&"|"&[@[ADA Code]]&"|"&[@Tooth]', None),
        ("Completed On",     ap.format(fn="MAXIFS", s="Completed"), F["date"]),
        ("Scheduled For",    ap.format(fn="MINIFS", s="Scheduled"), F["date"]),
        ("Last No Show",     ap.format(fn="MAXIFS", s="No-show"), F["date"]),
        ("Treatment Status", 'LET(_xlpm.done, [@[Completed On]], _xlpm.booked, [@[Scheduled For]], '
                             'IFS(_xlpm.done>0, "Completed", _xlpm.booked>0, "Scheduled", TRUE, "Needs outreach"))', None),
        ("Outreach Reason",  'IF([@[Treatment Status]]<>"Needs outreach", "", '
                             'IFS([@[Last No Show]]>0, "No-show - rebook", '
                             '[@Result]="Denied", "Denied - discuss options", '
                             '[@Result]="Partial", "Partial - review balance", '
                             'TRUE, "Approved - not scheduled"))', None),
        ("Days Since Received", 'AsOfDate-[@[Date Received]]', F["int"]),
        ("Age Bucket",       'IFS([@[Days Since Received]]<=30, "0-30", [@[Days Since Received]]<=60, "31-60", '
                             '[@[Days Since Received]]<=90, "61-90", [@[Days Since Received]]<=180, "91-180", TRUE, "180+")', None),
        ("Priority",         'IF([@[Treatment Status]]<>"Needs outreach", "", '
                             'IFS([@[Days Since Received]]>180, "Low", '
                             'AND([@Result]<>"Denied", [@[Treatment Fee]]>=HighFee), "High", TRUE, "Medium"))', None),
        ("Task Flag",        'IFS(AND([@[Task Status]]="Closed", [@[Treatment Status]]="Needs outreach"), "Closed - not scheduled", '
                             'AND([@[Task Status]]="Open", [@[Treatment Status]]<>"Needs outreach"), "Open - can close", TRUE, "")', None),
    ]
    manual_cols = [("Call Result", F["input"]), ("Last Call Date", F["inputd"]), ("Call Notes", F["input"])]

    tasks = d["tasks"]
    n = len(tasks)
    headers = [c[0] for c in task_cols] + [c[0] for c in formula_cols] + [c[0] for c in manual_cols]
    table_cols = ([{"header": h, "format": f} for h, _, f in task_cols]
                  + [{"header": h, "formula": fx(f), "format": fm} for h, f, fm in formula_cols]
                  + [{"header": h, "format": fm} for h, fm in manual_cols])
    ws.add_table(HR, 0, HR + n, len(headers) - 1,
                 {"name": "tblTracker", "columns": table_cols, "style": "Table Style Light 1"})
    for i, row in enumerate(tasks.itertuples(index=False), start=HR + 1):
        for j, (_, src, fmt) in enumerate(task_cols):
            v = getattr(row, src)
            if isinstance(v, pd.Timestamp):
                ws.write_datetime(i, j, v.to_pydatetime(), fmt)
            elif isinstance(v, str):
                ws.write_string(i, j, v, fmt)
            else:
                ws.write_number(i, j, float(v), fmt)
        for k, (_, f, fmt) in enumerate(formula_cols):
            col = len(task_cols) + k
            ws.write_formula(i, col, table_cell_formula(f), fmt)
        saved = manual.get(int(row.task_id), {})
        base = len(task_cols) + len(formula_cols)
        for k, (h, fmt) in enumerate(manual_cols):
            v = saved.get(h)
            if isinstance(v, datetime):
                ws.write_datetime(i, base + k, v, fmt)
            elif v not in (None, ""):
                ws.write(i, base + k, v, fmt)
            else:
                ws.write_blank(i, base + k, None, fmt)

    col_of = {h: j for j, h in enumerate(headers)}
    L = lambda h: xl_col_to_name(col_of[h])
    first, last = HR + 1, HR + n
    ws.data_validation(first, col_of["Call Result"], last, col_of["Call Result"],
                       {"validate": "list", "source": call_list_ref})
    ws.data_validation(first, col_of["Last Call Date"], last, col_of["Last Call Date"],
                       {"validate": "date", "criteria": ">", "value": datetime(2020, 1, 1),
                        "error_message": "Enter a date"})
    st = f"{L('Treatment Status')}{first + 1}:{L('Treatment Status')}{last + 1}"
    for text, fmt in [("Completed", F["green"]), ("Scheduled", F["blue"]), ("Needs outreach", F["amber"])]:
        ws.conditional_format(st, {"type": "cell", "criteria": "==", "value": f'"{text}"', "format": fmt})
    pr = f"{L('Priority')}{first + 1}:{L('Priority')}{last + 1}"
    ws.conditional_format(pr, {"type": "cell", "criteria": "==", "value": '"High"', "format": F["red"]})
    fl = f"{L('Task Flag')}{first + 1}:{L('Task Flag')}{last + 1}"
    ws.conditional_format(fl, {"type": "cell", "criteria": "!=", "value": '""', "format": F["amber"]})

    widths = {"Task ID": 8, "PreAuth ID": 10, "Task Created": 12, "Task Type": 27, "Assigned To": 15,
              "Task Status": 10, "Patient ID": 10, "Patient Name": 20, "Phone": 18, "Clinic": 26,
              "Carrier": 18, "Result": 10, "Date Received": 12, "Plan Item ID": 10, "ADA Code": 9,
              "Procedure": 20, "Tooth": 7, "Treatment Fee": 11, "Approved Amount": 11,
              "Patient Portion": 11, "Match Key": 20, "Completed On": 12, "Scheduled For": 12,
              "Last No Show": 12, "Treatment Status": 15, "Outreach Reason": 24,
              "Days Since Received": 10, "Age Bucket": 9, "Priority": 9, "Task Flag": 20,
              "Call Result": 18, "Last Call Date": 13, "Call Notes": 30}
    for h, w in widths.items():
        ws.set_column(col_of[h], col_of[h], w)
    ws.set_row(HR, 32)
    ws.freeze_panes(HR + 1, 2)

    # ---------- Call List ----------
    cl = sheets["Call List"]
    cl.write("A1", "Call List — patients who need outreach", F["title"])
    cl.write("A2", "Built by one dynamic formula (FILTER + SORTBY + CHOOSECOLS on tblTracker). "
                   "Sorted High → Medium → Low, then by treatment value. "
                   "Record call results in the Task Tracker (yellow columns).", F["sub"])
    cl.write("A4", "Clinic", F["bold"]);   cl.write("B4", "All clinics", F["input"])
    cl.write("A5", "Priority", F["bold"]); cl.write("B5", "All", F["input"])
    cl.data_validation("B4", {"validate": "list", "source": clinic_list_ref})
    cl.data_validation("B5", {"validate": "list", "source": "=Settings!$F$4:$F$7"})
    keep = ('(tblTracker[Treatment Status]="Needs outreach")'
            '*IF($B$4="All clinics", 1, tblTracker[Clinic]=$B$4)'
            '*IF($B$5="All", 1, tblTracker[Priority]=$B$5)')
    cl.write("D4", "Patients to call", F["bold"])
    cl.write_dynamic_array_formula("E4:E4", fx(f"SUM({keep})"), F["kpi"])
    cl.write("D5", "Treatment value", F["bold"])
    cl.write_dynamic_array_formula("E5:E5", fx(f"SUM({keep}*tblTracker[Treatment Fee])"), F["kpi$"])

    out_cols = ["Priority", "Patient Name", "Phone", "Clinic", "Procedure", "Tooth", "Treatment Fee",
                "Result", "Outreach Reason", "Days Since Received", "Assigned To", "Task ID",
                "Call Result", "Last Call Date"]
    for j, h in enumerate(out_cols):
        cl.write(6, j, h, F["hdr"])
    pick = "{" + ",".join(f'"{h}"' for h in out_cols) + "}"
    call_formula = (
        "IFERROR(LET("
        "_xlpm.hdrs, tblTracker[#Headers], "
        f"_xlpm.hits, FILTER(tblTracker, {keep}), "
        '_xlpm.pri, XMATCH(CHOOSECOLS(_xlpm.hits, XMATCH("Priority", _xlpm.hdrs)), {"High","Medium","Low"}), '
        '_xlpm.fee, CHOOSECOLS(_xlpm.hits, XMATCH("Treatment Fee", _xlpm.hdrs)), '
        f"CHOOSECOLS(SORTBY(_xlpm.hits, _xlpm.pri, 1, _xlpm.fee, -1), XMATCH({pick}, _xlpm.hdrs))"
        '), "No patients to call for this selection")'
    )
    cl.write_dynamic_array_formula("A8:A8", fx(call_formula))
    for j, (h, w) in enumerate(zip(out_cols, [9, 20, 18, 26, 20, 7, 12, 10, 24, 10, 15, 8, 16, 13])):
        fmt = {"Treatment Fee": F["money"], "Last Call Date": F["date"]}.get(h)
        cl.set_column(j, j, w, fmt)
    cl.set_row(6, 30)
    cl.freeze_panes(7, 2)
    cl.conditional_format("A8:A6000", {"type": "cell", "criteria": "==", "value": '"High"', "format": F["red"]})

    # ---------- Dashboard ----------
    db = sheets["Dashboard"]
    db.set_column("A:A", 2); db.set_column("B:B", 34); db.set_column("C:C", 14)
    db.set_column("D:D", 3); db.set_column("E:E", 34); db.set_column("F:F", 14)
    db.set_column("G:G", 3); db.set_column("H:H", 28); db.set_column("I:L", 13)
    db.write("B1", "Treatment Follow-Up Dashboard", F["title"])
    db.write_formula("B2", '="Kleano Dentistry  |  as of "&TEXT(AsOfDate,"mm/dd/yyyy")', F["sub"])

    def kpis(col, top, title, rows):
        c = xl_col_to_name(col)
        db.write(f"{c}{top}", title, F["h2"])
        db.write(f"{xl_col_to_name(col + 1)}{top}", "", F["h2"])
        for k, (label, formula, fmt) in enumerate(rows, start=1):
            db.write(f"{c}{top + k}", label, F["label"])
            db.write_dynamic_array_formula(f"{xl_col_to_name(col + 1)}{top + k}:"
                                           f"{xl_col_to_name(col + 1)}{top + k}", fx(formula), F[fmt])

    R = 'tblPreAuths[result]'
    kpis(1, 4, "Pre-authorizations", [
        ("Sent", f'ROWS({R})', "kpi"),
        ("Response received", f'COUNTIFS({R},"<>Pending")', "kpi"),
        ("Pending", f'COUNTIFS({R},"Pending")', "kpi"),
        ("Approved", f'COUNTIFS({R},"Approved")', "kpi"),
        ("Partially approved", f'COUNTIFS({R},"Partial")', "kpi"),
        ("Denied", f'COUNTIFS({R},"Denied")', "kpi"),
        ("Approval rate (full)", f'COUNTIFS({R},"Approved")/COUNTIFS({R},"<>Pending")', "kpi%"),
        ("Avg days to response", 'AVERAGE(tblPreAuths[days_to_response])', "kpid"),
    ])
    S, FEE, RES = 'tblTracker[Treatment Status]', 'tblTracker[Treatment Fee]', 'tblTracker[Result]'
    kpis(4, 4, "Treatment follow-up (tasks)", [
        ("Tasks created", 'ROWS(tblTracker[Task ID])', "kpi"),
        ("Completed", f'COUNTIFS({S},"Completed")', "kpi"),
        ("Scheduled", f'COUNTIFS({S},"Scheduled")', "kpi"),
        ("Needs outreach", f'COUNTIFS({S},"Needs outreach")', "kpi"),
        ("Completion rate", f'COUNTIFS({S},"Completed")/ROWS(tblTracker[Task ID])', "kpi%"),
        ("Completed treatment $", f'SUMIFS({FEE},{S},"Completed")', "kpi$"),
        ("Scheduled treatment $", f'SUMIFS({FEE},{S},"Scheduled")', "kpi$"),
        ("Approved/partial NOT scheduled $",
         f'SUMIFS({FEE},{S},"Needs outreach",{RES},"Approved")+SUMIFS({FEE},{S},"Needs outreach",{RES},"Partial")', "kpi$"),
    ])
    kpis(1, 15, "Task hygiene", [
        ("Closed tasks, treatment not scheduled", 'COUNTIFS(tblTracker[Task Flag],"Closed - not scheduled")', "kpi"),
        ("Open tasks that can be closed", 'COUNTIFS(tblTracker[Task Flag],"Open - can close")', "kpi"),
    ])

    # Outreach by age bucket (+ chart)
    db.write("E15", "Needs outreach by age (days since received)", F["h2"])
    db.write("F15", "", F["h2"])
    db.write_row("E16", ["Age bucket", "Patients"], F["hdr"])
    for k, b in enumerate(AGE_BUCKETS):
        r = 17 + k
        db.write(f"E{r}", b)
        db.write_formula(f"F{r}", fx(f'COUNTIFS({S},"Needs outreach",tblTracker[Age Bucket],E{r})'), F["int"])
    chart = wb.add_chart({"type": "column"})
    chart.add_series({"name": "Needs outreach", "categories": "=Dashboard!$E$17:$E$21",
                      "values": "=Dashboard!$F$17:$F$21", "fill": {"color": "#C55A11"},
                      "data_labels": {"value": True}})
    chart.set_title({"name": "Unscheduled follow-ups by age"})
    chart.set_legend({"none": True})
    chart.set_y_axis({"major_gridlines": {"visible": False}})
    db.insert_chart("B24", chart, {"x_scale": 1.05, "y_scale": 1.0})

    # By clinic (+ stacked chart)
    db.write("H4", "Follow-up by clinic", F["h2"])
    for c in "IJKL":
        db.write(f"{c}4", "", F["h2"])
    db.write_row("H5", ["Clinic", "Completed", "Scheduled", "Needs outreach", "Unscheduled $"], F["hdr"])
    for k, clinic in enumerate(clinics):
        r = 6 + k
        db.write(f"H{r}", clinic)
        for c, status in zip("IJK", ["Completed", "Scheduled", "Needs outreach"]):
            db.write_formula(f"{c}{r}", fx(f'COUNTIFS(tblTracker[Clinic],$H{r},{S},"{status}")'), F["int"])
        db.write_formula(f"L{r}", fx(f'SUMIFS({FEE},tblTracker[Clinic],$H{r},{S},"Needs outreach")'), F["money"])
    last_clinic = 5 + len(clinics)
    db.conditional_format(f"L6:L{last_clinic}", {"type": "data_bar", "bar_color": "#F4B183",
                                                 "bar_solid": True})
    chart2 = wb.add_chart({"type": "bar", "subtype": "stacked"})
    for c, status, color in zip("IJK", ["Completed", "Scheduled", "Needs outreach"],
                                ["#70AD47", "#4472C4", "#C55A11"]):
        chart2.add_series({"name": status, "categories": f"=Dashboard!$H$6:$H${last_clinic}",
                           "values": f"=Dashboard!${c}$6:${c}${last_clinic}", "fill": {"color": color}})
    chart2.set_title({"name": "Follow-up status by clinic"})
    chart2.set_legend({"position": "bottom"})
    chart2.set_y_axis({"reverse": True})
    db.insert_chart(f"H{last_clinic + 3}", chart2, {"x_scale": 1.25, "y_scale": 1.25})

    # Reconciliation check: Excel formulas vs independent pandas calculation
    top = 41
    db.write(f"B{top}", "Reconciliation check — Excel formulas vs. independent Python calculation", F["h2"])
    for c in "CDEF":
        db.write(f"{c}{top}", "", F["h2"])
    db.write_row(f"B{top + 1}", ["Metric", "Excel", "", "Python (at refresh)", "Check"], F["hdr"])
    excel_formulas = {
        "Tasks": 'ROWS(tblTracker[Task ID])',
        "Completed": f'COUNTIFS({S},"Completed")',
        "Scheduled": f'COUNTIFS({S},"Scheduled")',
        "Needs outreach": f'COUNTIFS({S},"Needs outreach")',
        "Approved/partial not scheduled $":
            f'SUMIFS({FEE},{S},"Needs outreach",{RES},"Approved")+SUMIFS({FEE},{S},"Needs outreach",{RES},"Partial")',
        "Closed tasks not scheduled": 'COUNTIFS(tblTracker[Task Flag],"Closed - not scheduled")',
        "Denied pre-auths": f'COUNTIFS({R},"Denied")',
    }
    for k, (metric, formula) in enumerate(excel_formulas.items()):
        r = top + 2 + k
        money = metric.endswith("$")
        db.write(f"B{r}", metric)
        db.write_dynamic_array_formula(f"C{r}:C{r}", fx(formula), F["money2" if money else "int"])
        db.write_number(f"E{r}", expected[metric], F["money2" if money else "int"])
        db.write_formula(f"F{r}", f'=IF(ROUND(C{r}-E{r},2)=0,"Match","MISMATCH")')
    rng = f"F{top + 2}:F{top + 1 + len(excel_formulas)}"
    db.conditional_format(rng, {"type": "cell", "criteria": "==", "value": '"Match"', "format": F["ok"]})
    db.conditional_format(rng, {"type": "cell", "criteria": "==", "value": '"MISMATCH"', "format": F["bad"]})
    db.activate()

    # ---------- Denials ----------
    dn = sheets["Denials"]
    dn.write("A1", "Pre-Auth Denials & Turnaround", F["title"])
    dn.write("A2", "Each table is one LET formula (UNIQUE + COUNTIFS + AVERAGEIFS + HSTACK + SORTBY), "
                   "sorted by denial rate. Pending pre-auths are excluded.", F["sub"])
    dn.set_column("A:A", 30); dn.set_column("B:F", 13)

    def preformat(ws, r1, c1, r2, c2, fmt):
        """Format the empty cells a spilled result will land in."""
        for rr in range(r1, r2 + 1):
            for cc in range(c1, c2 + 1):
                ws.write_blank(rr, cc, None, fmt)

    def denial_block(row, title, group_col, n_groups):
        dn.write(row, 0, title, F["h2"])
        dn.write_row(row + 1, 0, ["Group", "Responses", "Denied", "Partial", "Denial rate",
                                  "Avg days to response"], F["hdr"])
        g = f"tblPreAuths[{group_col}]"
        formula = (
            f"LET(_xlpm.grp, {g}, _xlpm.res, tblPreAuths[result], "
            '_xlpm.keys, UNIQUE(FILTER(_xlpm.grp, _xlpm.res<>"Pending")), '
            '_xlpm.total, COUNTIFS(_xlpm.grp, _xlpm.keys, _xlpm.res, "<>Pending"), '
            '_xlpm.denied, COUNTIFS(_xlpm.grp, _xlpm.keys, _xlpm.res, "Denied"), '
            '_xlpm.partial, COUNTIFS(_xlpm.grp, _xlpm.keys, _xlpm.res, "Partial"), '
            "_xlpm.avgdays, AVERAGEIFS(tblPreAuths[days_to_response], _xlpm.grp, _xlpm.keys), "
            "SORTBY(HSTACK(_xlpm.keys, _xlpm.total, _xlpm.denied, _xlpm.partial, _xlpm.denied/_xlpm.total, _xlpm.avgdays), _xlpm.denied/_xlpm.total, -1))"
        )
        cell = xl_rowcol_to_cell(row + 2, 0)
        dn.write_dynamic_array_formula(f"{cell}:{cell}", fx(formula))
        preformat(dn, row + 2, 4, row + 1 + n_groups, 4, F["pct"])
        preformat(dn, row + 2, 5, row + 1 + n_groups, 5, F["dec"])
        dn.conditional_format(row + 2, 4, row + 1 + n_groups, 4,
                              {"type": "data_bar", "bar_color": "#FF7C80", "bar_solid": True})
        return row + 2 + n_groups + 2

    pr_ = d["preauths"]
    proc_count = d["plan"]["procedure_name"].nunique()
    r = 4
    r = denial_block(r, "By carrier", "carrier", pr_["carrier"].nunique())
    r = denial_block(r, "By procedure", "procedure", proc_count)
    r = denial_block(r, "By insurance type", "preauth_type", pr_["preauth_type"].nunique())
    r = denial_block(r, "By treatment fee", "fee_band", 2)

    dn.write(r, 0, "Denial reasons (denied pre-auths)", F["h2"])
    dn.write_row(r + 1, 0, ["Reason", "Denied", "Share"], F["hdr"])
    reason_formula = (
        "LET(_xlpm.why, tblPreAuths[denial_reason], _xlpm.res, tblPreAuths[result], "
        '_xlpm.keys, UNIQUE(FILTER(_xlpm.why, _xlpm.res="Denied")), '
        '_xlpm.cnt, COUNTIFS(_xlpm.why, _xlpm.keys, _xlpm.res, "Denied"), '
        "SORTBY(HSTACK(_xlpm.keys, _xlpm.cnt, _xlpm.cnt/SUM(_xlpm.cnt)), _xlpm.cnt, -1))"
    )
    cell = xl_rowcol_to_cell(r + 2, 0)
    dn.write_dynamic_array_formula(f"{cell}:{cell}", fx(reason_formula))
    n_reasons = pr_.loc[pr_["result"] == "Denied", "denial_reason"].nunique()
    preformat(dn, r + 2, 2, r + 1 + n_reasons, 2, F["pct"])
    dn.conditional_format(r + 2, 2, r + 1 + n_reasons, 2, {"type": "data_bar", "bar_color": "#FF7C80",
                                                           "bar_solid": True})
    dn.freeze_panes(3, 0)

    # ---------- Tooth & Code ----------
    tc = sheets["Tooth & Code"]
    tc.write("A1", "Unscheduled Treatment by Procedure & Tooth", F["title"])
    tc.write("A2", "Dental chart counts treatment that still needs outreach (universal numbering). "
                   "Bridge spans (e.g. 3-5) and arch items are listed separately.", F["sub"])
    tc.set_column("A:A", 26); tc.set_column("B:Q", 10)

    tc.write("A4", "Dental chart — needs outreach", F["h2"])
    tc.write("A6", "Upper — tooth #", F["bold"])
    tc.write("A7", "   needs outreach", F["label"])
    tc.write("A9", "Lower — tooth #", F["bold"])
    tc.write("A10", "   needs outreach", F["label"])
    for k in range(16):
        upper, lower = k + 1, 32 - k
        for hdr_row, val_row, tooth in [(5, 6, upper), (8, 9, lower)]:
            tc.write(hdr_row, k + 1, tooth, F["tooth"])
            tc.write_formula(val_row, k + 1,
                             fx(f'COUNTIFS(tblTracker[Tooth],"{tooth}",{S},"Needs outreach")'), F["toothv"])
    tc.conditional_format(6, 1, 6, 16, {"type": "3_color_scale", "min_color": "#FFFFFF",
                                        "mid_color": "#F8CBAD", "max_color": "#C00000"})
    tc.conditional_format(9, 1, 9, 16, {"type": "3_color_scale", "min_color": "#FFFFFF",
                                        "mid_color": "#F8CBAD", "max_color": "#C00000"})
    tc.write("A12", "Upper arch items (UA)", F["label"])
    tc.write_formula("B12", fx(f'COUNTIFS(tblTracker[Tooth],"UA",{S},"Needs outreach")'), F["int"])
    tc.write("A13", "Lower arch items (LA)", F["label"])
    tc.write_formula("B13", fx(f'COUNTIFS(tblTracker[Tooth],"LA",{S},"Needs outreach")'), F["int"])
    tc.write("A14", "Bridge spans", F["label"])
    tc.write_formula("B14", fx(f'COUNTIFS(tblTracker[Tooth],"*-*",{S},"Needs outreach")'), F["int"])

    tc.write("A16", "By procedure", F["h2"])
    tc.write_row(16, 0, ["Procedure", "ADA code", "Tasks", "Completed", "Scheduled",
                         "Needs outreach", "Unscheduled $"], F["hdr"])
    proc_formula = (
        "LET(_xlpm.proc, tblTracker[Procedure], _xlpm.stat, tblTracker[Treatment Status], "
        "_xlpm.keys, UNIQUE(_xlpm.proc), "
        "_xlpm.ada, XLOOKUP(_xlpm.keys, _xlpm.proc, tblTracker[ADA Code]), "
        '_xlpm.total, COUNTIFS(_xlpm.proc, _xlpm.keys), '
        '_xlpm.done, COUNTIFS(_xlpm.proc, _xlpm.keys, _xlpm.stat, "Completed"), '
        '_xlpm.booked, COUNTIFS(_xlpm.proc, _xlpm.keys, _xlpm.stat, "Scheduled"), '
        '_xlpm.todo, COUNTIFS(_xlpm.proc, _xlpm.keys, _xlpm.stat, "Needs outreach"), '
        '_xlpm.dollars, SUMIFS(tblTracker[Treatment Fee], _xlpm.proc, _xlpm.keys, _xlpm.stat, "Needs outreach"), '
        "SORTBY(HSTACK(_xlpm.keys, _xlpm.ada, _xlpm.total, _xlpm.done, _xlpm.booked, _xlpm.todo, _xlpm.dollars), _xlpm.dollars, -1))"
    )
    tc.write_dynamic_array_formula("A18:A18", fx(proc_formula))
    preformat(tc, 17, 6, 16 + proc_count, 6, F["money"])
    tc.set_row(16, 30)
    tc.conditional_format(17, 6, 16 + proc_count, 6, {"type": "data_bar", "bar_color": "#F4B183",
                                                      "bar_solid": True})

    # ---------- About ----------
    ab = sheets["About"]
    ab.set_column("A:A", 2); ab.set_column("B:B", 110)
    lines = [
        ("Treatment Follow-Up Tracker", "title"),
        ("Kleano Dentistry Revenue Intelligence Platform — synthetic data", "sub"),
        ("", None),
        ("What it does", "h2"),
        ("Dental offices send a pre-determination or prior authorization to the insurance carrier before "
         "major treatment (crowns, root canals, implants...). When the response comes back — approved, "
         "partially approved or denied — a follow-up task is created so staff can contact the patient.", "wrap"),
        ("This workbook checks every task against the appointment book and decides whether the treatment "
         "is Completed, Scheduled, or still Needs outreach, then builds a prioritised call list.", "wrap"),
        ("", None),
        ("How the status is decided (Task Tracker sheet)", "h2"),
        ("1. XLOOKUP pulls the patient, carrier, result and date received from the pre-auth, and the "
         "procedure (ADA code), tooth and fee from the treatment plan.", "wrap"),
        ("2. A match key (patient | ADA code | tooth) links the task to appointments — appointments are "
         "not linked to tasks in the source system, exactly like a real practice-management export.", "wrap"),
        ("3. MAXIFS / MINIFS find the latest completed visit, the next scheduled visit and the last no-show "
         "on or after the date the response was received.", "wrap"),
        ("4. LET + IFS: Completed if a completed visit exists, otherwise Scheduled if a future visit exists, "
         "otherwise Needs outreach. Priority: High = approved/partial with fee ≥ $1,500, Low = older than "
         "180 days, otherwise Medium.", "wrap"),
        ("5. Task Flag catches hygiene problems: tasks closed without the treatment being scheduled, and open "
         "tasks whose treatment is already done.", "wrap"),
        ("", None),
        ("Sheets", "h2"),
        ("Dashboard — KPIs, outreach by age and clinic, and a reconciliation check against Python.", "wrap"),
        ("Call List — one FILTER/SORTBY/CHOOSECOLS formula; pick a clinic and priority at the top.", "wrap"),
        ("Task Tracker — the engine. Yellow columns are for staff and survive every refresh.", "wrap"),
        ("Denials — denial rate and turnaround by carrier, procedure, insurance type and fee; denial reasons.", "wrap"),
        ("Tooth & Code — dental chart of unscheduled treatment and a procedure summary.", "wrap"),
        ("data_* — tables loaded from Postgres (dbt models dbt_dev.tracker_*). Settings — as-of date and lists.", "wrap"),
        ("", None),
        ("Refreshing", "h2"),
        ("Run  python excel/refresh_tracker.py  from the repo root. It pulls the latest tables from Postgres, "
         "rebuilds the workbook, and carries over Call Result / Last Call Date / Call Notes by Task ID. "
         "Close the workbook first. With a desktop Excel licence the data_* tables can be switched to Power "
         "Query connections instead; the formulas do not change.", "wrap"),
        ("Requires Excel 365 / Excel 2021+ or Excel for the web (XLOOKUP, LET, FILTER, CHOOSECOLS, HSTACK).", "sub"),
    ]
    for i, (text, style) in enumerate(lines):
        ab.write(i, 1, text, F[style] if style else None)

    for name in ["data_preauths", "data_plan", "data_appts", "data_patients"]:
        sheets[name].set_tab_color("#A6A6A6")
    sheets["Settings"].set_tab_color("#A6A6A6")
    sheets["Dashboard"].set_tab_color("#1F3864")
    sheets["Call List"].set_tab_color("#C55A11")
    wb.close()


def main():
    d = load_data()
    manual = read_manual_entries(OUT_PATH)
    expected = expected_results(d)
    tmp = OUT_PATH.with_name("~build_" + OUT_PATH.name)
    build(d, manual, expected, tmp)
    try:
        tmp.replace(OUT_PATH)
    except PermissionError:
        raise SystemExit(f"Close {OUT_PATH.name} in Excel and run again (new build left at {tmp.name}).")
    print(f"Wrote {OUT_PATH.relative_to(REPO)}")
    print(f"Staff entries carried over: {len(manual)} tasks")
    print("Expected values (pandas):")
    for k, v in expected.items():
        print(f"  {k:<36} {v:,}")


if __name__ == "__main__":
    main()

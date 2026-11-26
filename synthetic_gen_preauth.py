"""
synthetic_gen_preauth.py — Kleano Dentistry treatment follow-up data
=====================================================================
Adds the data behind the Treatment Follow-Up Tracker:

    treatment_plan          treatment recommended at a completed exam (code + tooth)
    preauth_claim           pre-determination / prior authorization sent to the carrier
    task                    follow-up task created once the response is received
    treatment_appointment   appointments for planned treatment (completed, no-show,
                            or scheduled after the as-of date)

Flow:  exam → treatment plan → pre-auth SENT → RECEIVED (approved / partial /
denied) → task created → patient books (or not) → completed / scheduled / no-show

Appointments are NOT linked to the pre-auth or task. As in a real practice
management system, the tracker has to match them by patient + procedure code +
tooth — that is the job of the Excel workbook.

This script only READS the CSVs produced by synthetic_gen.py; it never modifies
them, so the no-show analysis is unaffected.

Usage:
    python synthetic_gen_preauth.py           # write the four CSVs
    python synthetic_gen_preauth.py --load    # ...and load them into Postgres (.env)
"""

import os
import sys
import random
from datetime import timedelta
from pathlib import Path

import numpy as np
import pandas as pd

SEED   = 2026
AS_OF  = pd.Timestamp("2026-06-01")      # "today" — last date in the dataset
HERE   = Path(__file__).resolve().parent

random.seed(SEED)
rng = np.random.default_rng(SEED)

# =========================
# INPUTS (read-only)
# =========================
patients  = pd.read_csv(HERE / "patient.csv",  usecols=["PatNum", "HasIns", "ClinicNum"])
procs     = pd.read_csv(HERE / "procedurelist.csv",
                        usecols=["ProcNum", "PatNum", "ProcDate", "ProcStatus",
                                 "ProvNum", "ClinicNum", "CodeNum"],
                        parse_dates=["ProcDate"])
providers = pd.read_csv(HERE / "provider.csv", usecols=["ProvNum", "Specialty", "ClinicNum"])
users     = pd.read_csv(HERE / "user_tb.csv",  usecols=["UserNum", "ClinicNum"])
max_apt   = pd.read_csv(HERE / "appointment.csv", usecols=["AptNum"])["AptNum"].max()

# =========================
# REFERENCE DATA
# =========================
FEES = {  # CodeNum: (min, max) — same ranges as synthetic_gen.py
    3: (900, 1400), 9: (300, 600), 11: (700, 1200), 12: (800, 1400),
    13: (1000, 1800), 14: (1000, 1600), 15: (300, 700), 17: (2500, 4500),
    18: (1800, 3500), 19: (1200, 2500), 20: (1200, 2500),
}
TREATMENT_MIX = {  # CodeNum: weight
    3: 0.20, 14: 0.12, 11: 0.05, 12: 0.07, 13: 0.12, 9: 0.12,
    17: 0.10, 18: 0.07, 19: 0.03, 20: 0.03, 15: 0.09,
}
ANTERIOR = [6, 7, 8, 9, 10, 11, 22, 23, 24, 25, 26, 27]
PREMOLAR = [4, 5, 12, 13, 20, 21, 28, 29]
MOLAR    = [2, 3, 14, 15, 18, 19, 30, 31]
WISDOM   = [1, 16, 17, 32]
NON_WISDOM = [t for t in range(2, 32) if t not in (16, 17)]

COMMERCIAL = ["Delta Dental", "Cigna Dental", "MetLife", "Guardian", "Aetna", "United Concordia"]
MEDICAID   = "Medicaid State Plan"

SURGICAL_CODES = {9, 17}          # handled by the oral surgeon
HIGH_COST      = 1500


def pick_tooth(code):
    """Universal tooth numbering (1-32); arch codes for dentures/night guards."""
    if code in (3, 14, 17):
        return str(random.choice(NON_WISDOM))
    if code == 11:
        return str(random.choice(ANTERIOR))
    if code == 12:
        return str(random.choice(PREMOLAR))
    if code == 13:
        return str(random.choice(MOLAR))
    if code == 9:
        return str(random.choice(WISDOM if random.random() < 0.8 else MOLAR))
    if code == 18:   # 3-unit bridge span, e.g. "3-5"
        start = random.choice(list(range(2, 14)) + list(range(18, 30)))
        return f"{start}-{start + 2}"
    if code == 19:
        return "UA"
    if code == 20:
        return "LA"
    return "UA"      # night guard


def denial_reason(code, carrier):
    if code in (17, 15) and (carrier == MEDICAID or random.random() < 0.5):
        return "Not a covered benefit"
    if code in (3, 14, 11, 12, 13, 18):
        return random.choices(
            ["Missing radiographs", "Frequency limitation",
             "Missing narrative", "Waiting period not met", "Patient not eligible"],
            weights=[0.40, 0.20, 0.15, 0.15, 0.10])[0]
    if code in (17, 18, 19, 20):
        return random.choices(
            ["Missing periodontal charting", "Missing radiographs", "Waiting period not met"],
            weights=[0.45, 0.35, 0.20])[0]
    return random.choices(
        ["Patient not eligible", "Missing radiographs", "Missing narrative"],
        weights=[0.4, 0.4, 0.2])[0]


def partial_reason(code):
    if code == 14:
        return "Alternate benefit applied"
    return random.choices(["Annual maximum reached", "Alternate benefit applied"],
                          weights=[0.7, 0.3])[0]


def appt_time(day):
    return day.normalize() + timedelta(hours=random.randint(9, 16),
                                          minutes=random.choice([0, 15, 30, 45]))


prov_pool = {
    (c, surg): g["ProvNum"].tolist()
    for (c, surg), g in providers.assign(
        surg=providers["Specialty"].eq(3)).groupby(["ClinicNum", "surg"])
}
user_pool = users.groupby("ClinicNum")["UserNum"].apply(list).to_dict()

# =========================
# 1. TREATMENT PLANS — from completed exams of insured patients
# =========================
exams = (
    procs[(procs["CodeNum"] == 1) & (procs["ProcStatus"] == 2)]
    .merge(patients[["PatNum", "HasIns"]], on="PatNum")
)
exams = exams[exams["HasIns"].isin([2, 3]) & (exams["ProcDate"] <= AS_OF - timedelta(days=7))]
exams = exams.sort_values("ProcNum").reset_index(drop=True)
exams = exams[rng.random(len(exams)) < 0.30].reset_index(drop=True)

codes = list(TREATMENT_MIX)
weights = list(TREATMENT_MIX.values())

plans, claims, tasks, appts = [], [], [], []
plan_id = claim_id = task_id = 1
apt_id = int(max_apt) + 1

for ex in exams.itertuples(index=False):
    code  = random.choices(codes, weights=weights)[0]
    tooth = pick_tooth(code)
    fee   = round(random.uniform(*FEES[code]), 2)
    prov  = random.choice(prov_pool.get((ex.ClinicNum, code in SURGICAL_CODES))
                          or prov_pool[(ex.ClinicNum, False)])
    plans.append([plan_id, ex.PatNum, ex.ClinicNum, prov, ex.ProcNum,
                  ex.ProcDate.date(), code, tooth, fee])

    # =========================
    # 2. PRE-AUTH — sent, then received with a result (or still pending)
    # =========================
    medicaid = ex.HasIns == 2
    carrier  = MEDICAID if medicaid else random.choice(COMMERCIAL)
    pa_type  = "Prior Authorization" if medicaid else "Pre-Determination"
    sent     = ex.ProcDate + timedelta(days=random.randint(0, 5))

    if medicaid:
        turnaround = random.randint(10, 45)
    elif carrier == "Guardian":
        turnaround = random.randint(14, 40)
    elif carrier == "Delta Dental":
        turnaround = random.randint(5, 18)
    else:
        turnaround = random.randint(7, 30)
    received = sent + timedelta(days=turnaround)

    if received > AS_OF:
        claims.append([claim_id, plan_id, ex.PatNum, ex.ClinicNum, carrier, pa_type,
                       sent.date(), None, "Pending", fee, None, None])
        claim_id += 1; plan_id += 1
        continue

    p_approve = 0.80
    if medicaid:                   p_approve -= 0.15
    if fee > HIGH_COST:            p_approve -= 0.10
    if code == 15:                 p_approve -= 0.20
    if code == 17 and medicaid:    p_approve  = 0.10

    if random.random() < p_approve:
        result, approved, reason = "Approved", round(fee * random.uniform(0.6, 0.9), 2), None
    elif random.random() < 0.35:
        result, approved, reason = "Partial", round(fee * random.uniform(0.25, 0.5), 2), partial_reason(code)
    else:
        result, approved, reason = "Denied", 0.0, denial_reason(code, carrier)

    claims.append([claim_id, plan_id, ex.PatNum, ex.ClinicNum, carrier, pa_type,
                   sent.date(), received.date(), result, fee, approved, reason])

    # =========================
    # 3. APPOINTMENTS — matched later by patient + code + tooth only
    # =========================
    p_book = {"Approved": 0.70, "Partial": 0.55, "Denied": 0.25}[result]
    outcome = "none"
    if random.random() < p_book:
        day = received + timedelta(days=random.randint(3, 120))
        for _attempt in range(2):           # a no-show may be rebooked once
            if day > AS_OF:
                appts.append([apt_id, ex.PatNum, ex.ClinicNum, prov, appt_time(day), 1, code, tooth, fee])
                apt_id += 1; outcome = "scheduled"; break
            status = 2 if random.random() < 0.88 else 4
            appts.append([apt_id, ex.PatNum, ex.ClinicNum, prov, appt_time(day), status, code, tooth, fee])
            apt_id += 1
            if status == 2:
                outcome = "completed"; break
            outcome = "no_show"
            if random.random() < 0.5:
                break
            day = day + timedelta(days=random.randint(7, 45))

    # =========================
    # 4. TASK — created once the response is received
    # =========================
    created = min(received + timedelta(days=random.randint(0, 2)), AS_OF)
    task_type = {"Approved": "Schedule approved treatment",
                 "Partial":  "Review balance and schedule",
                 "Denied":   "Discuss denial options"}[result]
    p_closed = {"completed": 0.85, "scheduled": 0.50, "no_show": 0.20, "none": 0.10}[outcome]
    status = "Closed" if random.random() < p_closed else "Open"
    tasks.append([task_id, claim_id, ex.PatNum, ex.ClinicNum, created.date(), task_type,
                  random.choice(user_pool[ex.ClinicNum]), status])

    task_id += 1; claim_id += 1; plan_id += 1

# =========================
# OUTPUT
# =========================
plan_df = pd.DataFrame(plans, columns=[
    "PlanItemNum", "PatNum", "ClinicNum", "ProvNum", "ExamProcNum",
    "DatePlanned", "CodeNum", "ToothNum", "PlannedFee"])
claim_df = pd.DataFrame(claims, columns=[
    "PreAuthNum", "PlanItemNum", "PatNum", "ClinicNum", "CarrierName", "PreAuthType",
    "DateSent", "DateReceived", "Result", "BilledAmount", "ApprovedAmount", "DenialReason"])
task_df = pd.DataFrame(tasks, columns=[
    "TaskNum", "PreAuthNum", "PatNum", "ClinicNum", "DateCreated", "TaskType",
    "AssignedUserNum", "TaskStatus"])
appt_df = pd.DataFrame(appts, columns=[
    "AptNum", "PatNum", "ClinicNum", "ProvNum", "AptDateTime", "AptStatus",
    "CodeNum", "ToothNum", "ProcFee"])

outputs = {
    "treatment_plan": plan_df,
    "preauth_claim": claim_df,
    "task": task_df,
    "treatment_appointment": appt_df,
}
for name, frame in outputs.items():
    frame.to_csv(HERE / f"{name}.csv", index=False)
    print(f"{name + '.csv':<28} {len(frame):>6,} rows")

print("\nPre-auth results:", claim_df["Result"].value_counts().to_dict())
print("Appointment status:", appt_df["AptStatus"].value_counts().sort_index().to_dict())

# =========================
# OPTIONAL: LOAD INTO POSTGRES
# =========================
if "--load" in sys.argv:
    from dotenv import load_dotenv
    from sqlalchemy import create_engine

    load_dotenv(HERE / ".env")
    engine = create_engine(
        f"postgresql+psycopg2://{os.getenv('DB_USER')}:{os.getenv('DB_PASSWORD')}"
        f"@{os.getenv('DB_HOST', 'localhost')}:{os.getenv('DB_PORT', '5432')}"
        f"/{os.getenv('DB_NAME')}"
    )
    for name, frame in outputs.items():
        frame.rename(columns=str.lower).to_sql(
            name, engine, schema="public", if_exists="replace", index=False)
        print(f"Loaded public.{name}")

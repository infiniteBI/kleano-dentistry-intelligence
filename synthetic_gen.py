"""
generate_clinic_data.py
------------------------
Synthetic dental clinic dataset generator for portfolio ML/ETL projects.

Generates: patient, clinic, provider, user_tb, appointment, procedurelist,
           procedurecode, claim, payment, call_history, reminder_history

Outputs both CSVs (for inspection/backup) and loads directly into PostgreSQL.

Before running:
  1. Update the four DB_* variables near the bottom with your real Postgres credentials.
  2. Create all tables in Postgres first (order: clinic, provider, user_tb, patient,
     procedurecode, appointment, procedurelist, claim, payment, call_history,
     reminder_history — matching the FK dependency chain).
"""

import pandas as pd
import numpy as np
from faker import Faker
from datetime import datetime, timedelta
import random
from tqdm import tqdm
from sqlalchemy import create_engine

fake = Faker()
random.seed(42)
np.random.seed(42)

# =========================
# DATE RANGE (Mon-Sat only)
# =========================
start_date = datetime(2024, 1, 1)
end_date   = datetime(2026, 6, 1)

all_dates = []
current = start_date
while current <= end_date:
    if current.weekday() != 6:   # exclude Sunday
        all_dates.append(current)
    current += timedelta(days=1)

# =========================
# CLINICS
# =========================
ny = ["Brooklyn", "Queens", "Bronx", "Buffalo", "Rochester"]
ma = ["Boston", "Worcester", "Springfield", "Lowell"]
ct = ["Hartford", "New Haven"]

clinics = []
clinic_id = 1
for city in ny:
    clinics.append((clinic_id, f"Kleano Dentistry {city}", city, "NY"))
    clinic_id += 1
for city in ma:
    clinics.append((clinic_id, f"Kleano Dentistry {city}", city, "MA"))
    clinic_id += 1
for city in ct:
    clinics.append((clinic_id, f"Kleano Dentistry {city}", city, "CT"))
    clinic_id += 1

clinic_rows = []
for cid, desc, city, state in clinics:
    clinic_rows.append([
        cid, desc, desc.replace("Kleano Dentistry ", "")[:10].upper(),
        fake.street_address(), "", city, state, fake.zipcode(),
        fake.numerify("##########"),   # 10-digit phone, no punctuation
        fake.company_email()
    ])

clinic_df = pd.DataFrame(clinic_rows, columns=[
    "ClinicNum", "Description", "Abbr", "Address", "Address2",
    "City", "State", "Zip", "Phone", "Email"
])

# =========================
# PROVIDERS
# =========================
specialties = {0: "General", 1: "Pedo", 2: "Ortho", 3: "OralSurgery"}

providers = []
prov_id = 1
for _, clinic in clinic_df.iterrows():
    for spec in specialties.keys():
        providers.append([
            prov_id,
            fake.last_name(),
            fake.first_name(),
            spec,
            fake.date_of_birth(minimum_age=30, maximum_age=65),
            random.choice([1, 2, 3]),   # TakeINS
            1,                          # Status - active
            clinic["ClinicNum"]
        ])
        prov_id += 1

provider_df = pd.DataFrame(providers, columns=[
    "ProvNum", "LName", "FName", "Specialty", "Birthdate",
    "TakeINS", "Status", "ClinicNum"
])

# =========================
# USERS — tied to a home clinic
# =========================
users = []
user_id = 1

def add_users(n, clinic_df):
    global user_id
    for _ in range(n):
        home_clinic = clinic_df.sample(1).iloc[0]["ClinicNum"]
        users.append([user_id, fake.user_name(), "pass", 1, home_clinic])
        user_id += 1

add_users(25, clinic_df)
add_users(5, clinic_df)
add_users(8, clinic_df)
add_users(6, clinic_df)

user_df = pd.DataFrame(users, columns=[
    "UserNum", "UserName", "Password", "UserGroupNum", "ClinicNum"
])

clinic_user_map = user_df.groupby("ClinicNum")["UserNum"].apply(list).to_dict()

def get_user_for_clinic(clinic_id):
    pool = clinic_user_map.get(clinic_id)
    if not pool:
        return user_df.sample(1).iloc[0]["UserNum"]
    return random.choice(pool)

# =========================
# PATIENTS — real family/guarantor units
# =========================
patients = []
pat_id = 1

def random_city_for_state(state):
    if state == "NY": return random.choice(ny)
    if state == "MA": return random.choice(ma)
    return random.choice(ct)

family_pool = []

for year in [2024, 2025, 2026]:
    count = {2024: 15000, 2025: 18000, 2026: 10000}[year]

    for _ in range(count):
        clinic_row = clinic_df.sample(1).iloc[0]
        clinic_num = clinic_row["ClinicNum"]
        state      = clinic_row["State"]
        city       = clinic_row["City"]

        if family_pool and random.random() < 0.30:
            guarantor_candidate = random.choice(family_pool)
            guarantor_id = guarantor_candidate[0]
        else:
            guarantor_id = pat_id

        patients.append([
            pat_id, fake.last_name(), fake.first_name(), 0,
            random.randint(0, 1),
            fake.date_of_birth(minimum_age=5, maximum_age=75),
            fake.street_address(), "", city, state, fake.zipcode(),
            fake.phone_number(), fake.phone_number(), fake.email(),
            guarantor_id,
            clinic_num,
            random.choice([0, 1, 2, 3]),   # HasIns
            datetime(year, random.randint(1, 12), random.randint(1, 28))
        ])

        if guarantor_id == pat_id:
            family_pool.append((pat_id, clinic_num))

        pat_id += 1

patient_df = pd.DataFrame(patients, columns=[
    "PatNum", "LName", "FName", "PatStatus", "Gender", "Birthdate",
    "Address", "Address2", "City", "State", "Zip",
    "HmPhone", "CellPhone", "Email", "Guarantor", "ClinicNum",
    "HasIns", "DateCreated"
])

# ── Performance: pre-sample patient indices in bulk ──
N_PATIENTS        = len(patient_df)
ESTIMATED_APPTS   = len(all_dates) * 11 * 36
patient_idx_pool  = np.random.randint(0, N_PATIENTS, size=ESTIMATED_APPTS)
patient_pool_ptr  = 0

def next_random_patient():
    global patient_pool_ptr
    if patient_pool_ptr >= len(patient_idx_pool):
        idx = np.random.randint(0, N_PATIENTS)
    else:
        idx = patient_idx_pool[patient_pool_ptr]
        patient_pool_ptr += 1
    return patient_df.iloc[idx]

# Pre-build provider lookup per clinic
provider_by_clinic = {
    cid: provider_df[provider_df["ClinicNum"] == cid].reset_index(drop=True)
    for cid in clinic_df["ClinicNum"]
}

def random_provider_for_clinic(clinic_id):
    pool = provider_by_clinic[clinic_id]
    return pool.iloc[random.randint(0, len(pool) - 1)]

# =========================
# PROCEDURE CODES
# =========================
procedure_codes = [
    (1,  "Periodic Exam",         "D0120",   50,   90),
    (2,  "Cleaning Adult",        "D1110",   90,  150),
    (3,  "Crown",                 "D2740",  900, 1400),
    (4,  "Filling",               "D2391",  150,  300),
    (5,  "Child Prophy",          "D1120",   60,  100),
    (6,  "Sealant",               "D1351",   40,   70),
    (7,  "Ortho Adjustment",      "D8670",  100,  200),
    (8,  "Extraction",            "D7140",  150,  350),
    (9,  "Surgical Extraction",   "D7210",  300,  600),
    (10, "Ortho Consultation",    "D0191",    0,   50),
    (11, "Root Canal Anterior",   "D3310",  700, 1200),
    (12, "Root Canal Premolar",   "D3320",  800, 1400),
    (13, "Root Canal Molar",      "D3330", 1000, 1800),
    (14, "Porcelain Crown",       "D2740", 1000, 1600),
    (15, "Night Guard",           "D9944",  300,  700),
    (16, "Implant Consultation",  "D9310",   50,  150),
    (17, "Dental Implant",        "D6010", 2500, 4500),
    (18, "Bridge",                "D6240", 1800, 3500),
    (19, "Denture Upper",         "D5110", 1200, 2500),
    (20, "Denture Lower",         "D5120", 1200, 2500),
]

proc_code_df_full = pd.DataFrame(procedure_codes, columns=[
    "CodeNum", "Descript", "AbbrDesc", "FeeMin", "FeeMax"
])
# Schema version — no fee columns in DB
proc_code_df = proc_code_df_full[["CodeNum", "Descript", "AbbrDesc"]].copy()

fee_lookup = {
    row.CodeNum: (row.FeeMin, row.FeeMax)
    for row in proc_code_df_full.itertuples()
}

# =========================
# CARRIERS / DENIAL CODES
# =========================
carriers = [
    "Delta Dental", "Cigna Dental", "MetLife", "Guardian", "Aetna",
    "United Concordia", "Medicaid State Plan", "Self Pay"
]

DENIAL_REASON_CODES = {
    "CO-16":  "Missing Info",
    "CO-50":  "Not Covered",
    "CO-119": "Frequency Limit Exceeded",
    "CO-197": "Pre-Auth Required",
    "CO-18":  "Duplicate Claim",
    "CO-22":  "Coordination of Benefits",
}
denial_codes_list = list(DENIAL_REASON_CODES.keys())

# =========================
# MAIN LOOP — Appointments, Procedures, Claims, Payments, Calls, Reminders
# =========================
appointments     = []
procedures       = []
claims           = []
payments         = []
call_history     = []
reminder_history = []

apt_id = proc_id = claim_id = payment_id = 1
call_id = reminder_id = 1

CALL_RESULTS      = {1: "Answered-Confirmed", 2: "No Answer", 3: "Voicemail", 4: "Answered-Rescheduled"}
call_result_codes = list(CALL_RESULTS.keys())

def is_saturday(date):
    return date.weekday() == 5

for date in tqdm(all_dates, desc="Generating daily data"):
    for clinic_id in range(1, 12):
        appt_count = (
            random.randint(10, 20) if is_saturday(date)
            else random.randint(25, 45)
        )

        for _ in range(appt_count):
            patient  = next_random_patient()
            provider = random_provider_for_clinic(clinic_id)

            is_new    = 1 if patient["DateCreated"].date() == date.date() else 0
            lead_days = random.randint(0, 60)
            apt_time  = date + timedelta(
                hours=random.randint(9, 17),
                minutes=random.randint(0, 59)
            )

            confirm_status = random.choice([1, 2, 3, 4])
            reminder_sms   = random.randint(0, 1)
            reminder_call  = random.randint(0, 1)

            no_show_prob = 0.04
            if lead_days > 30:                           no_show_prob += 0.06
            if is_new:                                   no_show_prob += 0.05
            if confirm_status == 1:                      no_show_prob += 0.07
            if reminder_sms == 0 and reminder_call == 0: no_show_prob += 0.05
            if random.random() < 0.2:                    no_show_prob += 0.08

            status         = 2 if random.random() > no_show_prob else 4
            user_for_appt  = get_user_for_clinic(clinic_id)

            appointments.append([
                apt_id, patient["PatNum"], status, apt_time, clinic_id,
                user_for_appt, date, confirm_status,
                random.randint(30, 90), is_new, reminder_sms, reminder_call, lead_days
            ])

            # ── SMS reminder history ──
            if reminder_sms == 1:
                sent_date = apt_time - timedelta(days=random.randint(1, 3))
                reminder_history.append([
                    reminder_id, apt_id, sent_date, 1,
                    1 if random.random() > 0.05 else 0   # 95% delivered
                ])
                reminder_id += 1

            # ── Call history ──
            if reminder_call == 1 or confirm_status in (3, 4):
                call_dt = apt_time - timedelta(
                    days=random.randint(1, 5),
                    hours=random.randint(0, 8)
                )
                call_history.append([
                    call_id, patient["PatNum"], apt_id, call_dt,
                    random.choice(call_result_codes),
                    user_for_appt
                ])
                call_id += 1

            # ── Completed appointment → procedure + claim + payment ──
            if status == 2:
                code = (
                    10 if random.random() < 0.08
                    else random.choice([1, 2, 3, 4, 5, 6, 7, 8, 9])
                )
                fee_min, fee_max = fee_lookup[code]
                fee = round(random.uniform(fee_min, fee_max), 2)

                procedures.append([
                    proc_id, patient["PatNum"], apt_id, date.date(),
                    fee, 2, provider["ProvNum"], clinic_id, code, datetime.now()
                ])

                # ── Patient out-of-pocket payment ──
                patient_portion = round(fee * random.uniform(0.05, 0.40), 2)
                payments.append([
                    payment_id,
                    patient["PatNum"],
                    proc_id,
                    clinic_id,
                    date.date(),
                    random.choice(["Cash", "Credit Card", "Debit Card", "HSA"]),
                    patient_portion,
                    1   # PaymentSource: patient
                ])
                payment_id += 1

                # ── Insurance claim (Medicaid or PPO only) ──
                if patient["HasIns"] in (2, 3):
                    date_sent       = date.date() + timedelta(days=random.randint(1, 5))
                    processing_days = random.randint(7, 30)
                    date_received   = date_sent + timedelta(days=processing_days)

                    approval_prob = 0.85
                    if patient["HasIns"] == 2: approval_prob -= 0.15
                    if fee > 500:              approval_prob -= 0.10
                    if code == 10:             approval_prob += 0.10

                    is_approved = random.random() < approval_prob

                    if is_approved:
                        claim_status = 2   # Approved
                        allowed      = round(fee * random.uniform(0.7, 1.0), 2)
                        paid         = round(allowed * random.uniform(0.8, 1.0), 2)
                        denial_code  = None
                    else:
                        if random.random() < 0.3:
                            claim_status = 4   # Partial
                            allowed      = round(fee * random.uniform(0.3, 0.6), 2)
                            paid         = round(allowed * random.uniform(0.5, 0.9), 2)
                        else:
                            claim_status = 3   # Denied
                            allowed      = 0.0
                            paid         = 0.0
                        denial_code = random.choice(denial_codes_list)

                    claims.append([
                        claim_id, patient["PatNum"], proc_id, clinic_id,
                        random.choice(carriers), 1, date_sent, date_received,
                        claim_status, fee, allowed, paid, denial_code
                    ])
                    claim_id += 1

                    # ── Insurance payment (if claim paid) ──
                    if paid > 0:
                        payments.append([
                            payment_id,
                            patient["PatNum"],
                            proc_id,
                            clinic_id,
                            date_received,
                            "Insurance",
                            paid,
                            2   # PaymentSource: insurance
                        ])
                        payment_id += 1

                proc_id += 1

            apt_id += 1

# =========================
# DATAFRAMES
# =========================
appointment_df = pd.DataFrame(appointments, columns=[
    "AptNum", "PatNum", "AptStatus", "AptDateTime", "ClinicNum",
    "UserNumEntry", "DateEntry", "ConfirmStatus", "AptLengthMinutes",
    "IsNewPatient", "ReminderSMS", "ReminderCall", "LeadTimeDays"
])

procedure_df = pd.DataFrame(procedures, columns=[
    "ProcNum", "PatNum", "AptNum", "ProcDate", "ProcFee",
    "ProcStatus", "ProvNum", "ClinicNum", "CodeNum", "DateEntry"
])

claim_df = pd.DataFrame(claims, columns=[
    "ClaimNum", "PatNum", "ProcNum", "ClinicNum", "CarrierName", "ClaimType",
    "DateSent", "DateReceived", "ClaimStatus", "BilledAmount",
    "AllowedAmount", "PaidAmount", "DenialReasonCode"
])

payment_df = pd.DataFrame(payments, columns=[
    "PaymentNum", "PatNum", "ProcNum", "ClinicNum",
    "PaymentDate", "PaymentMethod", "Amount", "PaymentSource"
])

call_history_df = pd.DataFrame(call_history, columns=[
    "CallNum", "PatNum", "AptNum", "CallDateTime", "CallResult", "AgentID"
])

reminder_history_df = pd.DataFrame(reminder_history, columns=[
    "ReminderNum", "AptNum", "SentDate", "ReminderType", "Delivered"
])

provider_df_export = provider_df.copy()

print(f"\nGenerated:")
print(f"  {len(patient_df):,} patients")
print(f"  {len(appointment_df):,} appointments")
print(f"  {len(procedure_df):,} procedures")
print(f"  {len(claim_df):,} claims")
print(f"  {len(payment_df):,} payments")
print(f"  {len(call_history_df):,} calls")
print(f"  {len(reminder_history_df):,} SMS reminders")

# =========================
# EXPORT CSVs
# =========================
patient_df.to_csv("patient.csv", index=False)
clinic_df.to_csv("clinic.csv", index=False)
provider_df_export.to_csv("provider.csv", index=False)
user_df.to_csv("user_tb.csv", index=False)
appointment_df.to_csv("appointment.csv", index=False)
procedure_df.to_csv("procedurelist.csv", index=False)
proc_code_df.to_csv("procedurecode.csv", index=False)
claim_df.to_csv("claim.csv", index=False)
payment_df.to_csv("payment.csv", index=False)
call_history_df.to_csv("call_history.csv", index=False)
reminder_history_df.to_csv("reminder_history.csv", index=False)

print("\nCSV files saved to current directory.")

# =========================
# LOAD TO POSTGRESQL
# =========================
# pandas' to_sql quotes every column name, so mixed-case names like "ClinicNum"
# won't match lowercase Postgres columns.  Rename to lowercase for the DB load
# only — CSVs above already saved with the original readable names.

from dotenv import load_dotenv
import os

load_dotenv()
LOAD_TO_DB = True

if LOAD_TO_DB:
    DB_USER     = os.environ.get("DB_USER",     "your_username")
    DB_PASSWORD = os.environ.get("DB_PASSWORD", "your_password")
    DB_HOST     = os.environ.get("DB_HOST",     "localhost")
    DB_PORT     = os.environ.get("DB_PORT",     "5432")
    DB_NAME     = os.environ.get("DB_NAME",     "clinic_db")

    engine = create_engine(
        f"postgresql+psycopg2://{DB_USER}:{DB_PASSWORD}@{DB_HOST}:{DB_PORT}/{DB_NAME}"
    )

    # Load order respects FK dependencies
    tables_in_order = [
        ("clinic",            clinic_df),
        ("provider",          provider_df_export),
        ("user_tb",           user_df),
        ("patient",           patient_df),
        ("procedurecode",     proc_code_df),
        ("appointment",       appointment_df),
        ("procedurelist",     procedure_df),
        ("claim",             claim_df),
        ("payment",           payment_df),
        ("call_history",      call_history_df),
        ("reminder_history",  reminder_history_df),
    ]

    for table_name, df in tables_in_order:
        # Lowercase all column names so Postgres doesn't need quoted identifiers
        df_db = df.rename(columns={c: c.lower() for c in df.columns})
        df_db.to_sql(table_name, engine, if_exists="append", index=False,
                     method="multi", chunksize=5000)
        print(f"Loaded {len(df_db):,} rows into {table_name}")

    print("\nDONE — all tables loaded into PostgreSQL")
else:
    print("\nLOAD_TO_DB is False — CSVs only, skipped database load.")

# =========================
# psql \copy commands (alternative to SQLAlchemy load)
# =========================
# Run these inside psql after creating the schema:
#
# \copy clinic           FROM 'clinic.csv'         WITH (FORMAT csv, HEADER true);
# \copy provider         FROM 'provider.csv'        WITH (FORMAT csv, HEADER true);
# \copy user_tb          FROM 'user_tb.csv'          WITH (FORMAT csv, HEADER true);
# \copy patient          FROM 'patient.csv'          WITH (FORMAT csv, HEADER true);
# \copy procedurecode    FROM 'procedurecode.csv'    WITH (FORMAT csv, HEADER true);
# \copy appointment      FROM 'appointment.csv'      WITH (FORMAT csv, HEADER true);
# \copy procedurelist    FROM 'procedurelist.csv'    WITH (FORMAT csv, HEADER true);
# \copy claim            FROM 'claim.csv'            WITH (FORMAT csv, HEADER true);
# \copy payment          FROM 'payment.csv'          WITH (FORMAT csv, HEADER true);
# \copy call_history     FROM 'call_history.csv'     WITH (FORMAT csv, HEADER true);
# \copy reminder_history FROM 'reminder_history.csv' WITH (FORMAT csv, HEADER true);

-- One row per appointment.
-- Used for: no-show rate analysis, reminder effectiveness,
-- lead time impact, and no-show prediction model (Layer 3).

with base as (
    select * from {{ ref('int_appointments_with_outcomes') }}
)

select
    -- identifiers
    appointment_id,
    patient_id,
    clinic_id,
    provider_id,
    procedure_code,

    -- appointment timing
    aptdatetime                     as appointment_datetime,
    day_of_week,
    hour_of_day,
    month,
    year,
    lead_time_days,

    -- patient context
    is_new_patient,
    has_insurance,
    patient_age,
    patient_state,

    -- provider context
    provider_specialty,

    -- clinic context
    clinic_name,
    clinic_city,
    clinic_state,

    -- reminder flags
    reminder_sms,
    reminder_call,
    confirm_status,

    -- outcomes (your target variables)
    no_show_flag,
    is_completed,
    procedure_fee,

    -- revenue at risk
    case
        when no_show_flag = 1 then procedure_fee
        else 0
    end                             as revenue_at_risk

from base
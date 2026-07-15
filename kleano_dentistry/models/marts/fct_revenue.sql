-- One row per completed procedure with full payment context.
-- Used for: revenue leakage analysis, clinic benchmarking,
-- patient LTV segmentation (Layer 3).

with procedures as (
    select * from {{ ref('int_appointments_with_outcomes') }}
    where is_completed = 1      -- completed appointments only
),

payments as (
    select * from {{ ref('stg_payments') }}
),

patient_payments as (
    select
        procnum         as procedure_id,
        sum(amount)     as total_patient_paid
    from payments
    where paymentsource = 1     -- patient payments only
    group by procnum
),

insurance_payments as (
    select
        procnum         as procedure_id,
        sum(amount)     as total_insurance_paid
    from payments
    where paymentsource = 2     -- insurance payments only
    group by procnum
)

select
    -- identifiers
    p.appointment_id,
    p.patient_id,
    p.clinic_id,
    p.provider_id,
    p.procedure_id,
    p.procedure_code,

    -- procedure details
    p.aptdatetime               as appointment_datetime,
    p.month,
    p.year,
    p.clinic_name,
    p.clinic_city,
    p.clinic_state,
    p.provider_specialty,
    p.patient_age,
    p.has_insurance,

    -- revenue breakdown
    p.procedure_fee             as billed_fee,
    coalesce(pp.total_patient_paid,   0)  as patient_paid,
    coalesce(ip.total_insurance_paid, 0)  as insurance_paid,
    coalesce(pp.total_patient_paid, 0)
        + coalesce(ip.total_insurance_paid, 0) as total_collected,

    -- leakage calculation
    p.procedure_fee - (
        coalesce(pp.total_patient_paid,   0) +
        coalesce(ip.total_insurance_paid, 0)
    )                           as revenue_leakage,

    -- collection rate
    case
        when p.procedure_fee > 0 then round((
            coalesce(pp.total_patient_paid,   0) +
            coalesce(ip.total_insurance_paid, 0)
        ) / p.procedure_fee * 100, 2)
        else 0
    end                         as collection_rate_pct

from procedures             p
left join patient_payments  pp on p.procedure_id = pp.procedure_id
left join insurance_payments ip on p.procedure_id = ip.procedure_id
-- One row per insurance claim.
-- Used for: denial rate analysis, carrier benchmarking,
-- revenue leakage, and denial prediction model (Layer 3).

with base as (
    select * from {{ ref('int_claims_with_patients') }}
)

select
    -- identifiers
    claim_id,
    patient_id,
    procedure_id,
    clinic_id,

    -- claim details
    carrier_name,
    claim_type,
    claim_status,
    denial_reason_code,
    procedure_description,
    procedure_abbr,

    -- financials
    billed_amount,
    allowed_amount,
    paid_amount,
    revenue_gap,
    procedure_fee,

    -- collection rate
    case
        when billed_amount > 0
        then round(paid_amount / billed_amount * 100, 2)
        else 0
    end                             as collection_rate_pct,

    -- denial flags (target variables for ML)
    is_approved,
    is_denied,
    is_partial,

    -- timing
    date_sent,
    date_received,
    processing_days,
    submission_month,
    submission_year,

    -- context
    has_insurance,
    patient_state,
    clinic_name,
    clinic_city,
    clinic_state

from base

-- One row per claim with patient context, procedure details, and denial info.

with claims as (
    select * from {{ ref('stg_claims') }}
),

patients as (
    select * from {{ ref('stg_patients') }}
),

procedures as (
    select * from {{ ref('stg_procedurelist') }}
),

procedure_codes as (
    select * from {{ ref('stg_procedurecode') }}
),

clinics as (
    select * from {{ ref('stg_clinics') }}
),

joined as (
    select
        -- claim identifiers
        c.claimnum                                  as claim_id,
        c.patnum                                    as patient_id,
        c.procnum                                   as procedure_id,
        c.clinicnum                                 as clinic_id,

        -- claim financials
        c.carriername                               as carrier_name,
        c.claimtype                                 as claim_type,
        c.claimstatus                               as claim_status,
        c.billedamount                              as billed_amount,
        c.allowedamount                             as allowed_amount,
        c.paidamount                                as paid_amount,
        c.billedamount - c.paidamount               as revenue_gap,
        c.denialreasoncode                          as denial_reason_code,
        c.datesent                                  as date_sent,
        c.datereceived                              as date_received,

        -- processing time in days
        c.datereceived - c.datesent                 as processing_days,

        -- denial flags
        case when c.claimstatus = 3 then 1 else 0
        end                                         as is_denied,
        case when c.claimstatus = 4 then 1 else 0
        end                                         as is_partial,
        case when c.claimstatus = 2 then 1 else 0
        end                                         as is_approved,

        -- procedure details
        pc.descript                                 as procedure_description,
        pc.abbrdesc                                 as procedure_abbr,
        p.procfee                                   as procedure_fee,

        -- patient context
        pat.hasins                                  as has_insurance,
        pat.state                                   as patient_state,

        -- clinic context
        cl.description                              as clinic_name,
        cl.city                                     as clinic_city,
        cl.state                                    as clinic_state,

        -- date parts for trend analysis
        extract(month from c.datesent)              as submission_month,
        extract(year  from c.datesent)              as submission_year

    from claims             c
    left join patients      pat  on c.patnum   = pat.patnum
    left join procedures    p    on c.procnum  = p.procnum
    left join procedure_codes pc on p.codenum  = pc.codenum
    left join clinics       cl   on c.clinicnum = cl.clinicnum
)

select * from joined
-- Core analytical table joining appointments, procedures, and patients.
-- One row per appointment. Completed appointments include procedure and fee data.

with appointments as (
    select * from {{ ref('stg_appointments') }}
),

procedures as (
    select * from {{ ref('stg_procedurelist') }}
),

patients as (
    select * from {{ ref('stg_patients') }}
),

providers as (
    select * from {{ ref('stg_providers') }}
),

clinics as (
    select * from {{ ref('stg_clinics') }}
),

joined as (
    select
        -- appointment identifiers
        a.aptnum                                    as appointment_id,
        a.patnum                                    as patient_id,
        a.clinicnum                                 as clinic_id,

        -- appointment details
        a.aptdatetime,
        a.aptstatus                                 as appointment_status,
        a.confirmstatus                             as confirm_status,
        a.aptlengthminutes                          as appointment_length_minutes,
        a.leadtimedays                              as lead_time_days,
        a.isnewpatient                              as is_new_patient,
        a.remindersms                               as reminder_sms,
        a.remindercall                              as reminder_call,

        -- no show flag (status 4 = no show, status 2 = completed)
        case when a.aptstatus = 4 then 1 else 0
        end                                         as no_show_flag,

        -- completed flag
        case when a.aptstatus = 2 then 1 else 0
        end                                         as is_completed,

        -- date parts (useful for analysis and ML features)
        extract(dow  from a.aptdatetime)            as day_of_week,
        extract(hour from a.aptdatetime)            as hour_of_day,
        extract(month from a.aptdatetime)           as month,
        extract(year  from a.aptdatetime)           as year,

        -- procedure details (null if no show)
        p.procnum                                   as procedure_id,
        p.procfee                                   as procedure_fee,
        p.codenum                                   as procedure_code,
        p.provnum                                   as provider_id,

        -- patient details
        pat.lname                                   as patient_last_name,
        pat.fname                                   as patient_first_name,
        pat.gender,
        pat.birthdate,
        pat.hasins                                  as has_insurance,
        pat.state                                   as patient_state,
        extract(year from age(a.aptdatetime, 
            pat.birthdate::timestamp))              as patient_age,

        -- provider details
        prov.lname                                  as provider_last_name,
        prov.specialty                              as provider_specialty,

        -- clinic details
        c.description                               as clinic_name,
        c.city                                      as clinic_city,
        c.state                                     as clinic_state

    from appointments       a
    left join procedures    p    on a.aptnum   = p.aptnum
    left join patients      pat  on a.patnum   = pat.patnum
    left join providers     prov on p.provnum  = prov.provnum
    left join clinics       c    on a.clinicnum = c.clinicnum
)

select * from joined
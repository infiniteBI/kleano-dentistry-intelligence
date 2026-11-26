-- One row per treatment appointment. NOT linked to a pre-auth or task:
-- the workbook matches appointments by patient + ADA code + tooth.

select
    a.aptnum                            as appointment_id,
    a.patnum                            as patient_id,
    a.aptdatetime::date                 as appointment_date,
    case a.aptstatus
        when 1 then 'Scheduled'
        when 2 then 'Completed'
        when 4 then 'No-show'
    end                                 as appointment_status,
    pc.abbrdesc                         as ada_code,
    a.toothnum                          as tooth,
    a.procfee                           as fee
from {{ ref('stg_treatment_appointments') }} a
left join {{ ref('stg_procedurecode') }} pc on a.codenum = pc.codenum

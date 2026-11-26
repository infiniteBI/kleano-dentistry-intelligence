-- stg_treatment_appointments.sql
select
    aptnum,
    patnum,
    clinicnum,
    provnum,
    aptdatetime::timestamp      as aptdatetime,
    aptstatus,
    codenum,
    toothnum::text              as toothnum,
    procfee::numeric            as procfee
from {{ source('public', 'treatment_appointment') }}

-- stg_appointments.sql
select
    aptnum,
    patnum,
    clinicnum,
    aptstatus,
    aptdatetime::timestamp      as aptdatetime,
    confirmstatus,
    aptlengthminutes,
    isnewpatient,
    remindersms,
    remindercall,
    leadtimedays,
    usernumentry,
    dateentry::timestamp        as dateentry
from {{ source('public', 'appointment') }}
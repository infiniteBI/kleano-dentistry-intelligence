-- stg_procedurelist.sql
select
    procnum,
    patnum,
    aptnum,
    procdate::date              as procdate,
    procfee::numeric            as procfee,
    procstatus,
    provnum,
    clinicnum,
    codenum,
    dateentry::timestamp        as dateentry
from {{ source('public', 'procedurelist') }}
-- stg_tasks.sql
select
    tasknum,
    preauthnum,
    patnum,
    clinicnum,
    datecreated::date           as datecreated,
    tasktype,
    assignedusernum,
    taskstatus
from {{ source('public', 'task') }}

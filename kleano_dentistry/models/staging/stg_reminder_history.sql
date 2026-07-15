-- stg_reminder_history.sql
select
    remindernum,
    aptnum,
    sentdate::timestamp         as sentdate,
    remindertype,
    delivered
from {{ source('public', 'reminder_history') }}
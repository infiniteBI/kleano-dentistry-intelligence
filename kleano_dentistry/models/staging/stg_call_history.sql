-- stg_call_history.sql
select
    callnum,
    patnum,
    aptnum,
    calldatetime::timestamp     as calldatetime,
    callresult,
    agentid
from {{ source('public', 'call_history') }}
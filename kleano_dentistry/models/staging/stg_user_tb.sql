-- stg_user_tb.sql
select
    usernum,
    username,
    usergroupnum,
    clinicnum
from {{ source('public', 'user_tb') }}
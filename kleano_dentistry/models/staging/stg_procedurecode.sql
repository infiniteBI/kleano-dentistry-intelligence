-- stg_procedurecode.sql
select
    codenum,
    descript,
    abbrdesc
from {{ source('public', 'procedurecode') }}
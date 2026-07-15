-- stg_providers.sql
select
    provnum,
    lname,
    fname,
    specialty,
    birthdate::date             as birthdate,
    takeins,
    status,
    clinicnum
from {{ source('public', 'provider') }}
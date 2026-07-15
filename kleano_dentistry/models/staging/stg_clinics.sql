-- stg_clinics.sql
select
    clinicnum,
    description,
    abbr,
    address,
    address2,
    city,
    state,
    zip,
    phone,
    email
from {{ source('public', 'clinic') }}
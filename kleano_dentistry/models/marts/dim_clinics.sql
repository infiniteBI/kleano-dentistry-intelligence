-- One row per clinic. Clean dimension for joining to fact tables.

select
    clinicnum       as clinic_id,
    description     as clinic_name,
    abbr            as clinic_abbr,
    address,
    city,
    state,
    zip,
    phone,
    email
from {{ ref('stg_clinics') }}
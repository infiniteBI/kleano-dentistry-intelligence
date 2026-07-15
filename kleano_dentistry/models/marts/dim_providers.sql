
-- One row per provider. Clean dimension for joining to fact tables.

select
    provnum         as provider_id,
    lname           as last_name,
    fname           as first_name,
    specialty,
    takeins         as takes_insurance,
    status,
    clinicnum       as clinic_id
from {{ ref('stg_providers') }}
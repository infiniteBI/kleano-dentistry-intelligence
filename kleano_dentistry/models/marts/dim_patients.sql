
-- One row per patient. Used for LTV segmentation in Layer 3.

select
    patnum          as patient_id,
    lname           as last_name,
    fname           as first_name,
    gender,
    birthdate,
    city,
    state,
    zip,
    hasins          as has_insurance,
    guarantor,
    clinicnum       as clinic_id,
    datecreated     as date_created
from {{ ref('stg_patients') }}
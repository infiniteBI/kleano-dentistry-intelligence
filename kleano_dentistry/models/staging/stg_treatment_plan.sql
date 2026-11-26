-- stg_treatment_plan.sql
select
    planitemnum,
    patnum,
    clinicnum,
    provnum,
    examprocnum,
    dateplanned::date           as dateplanned,
    codenum,
    toothnum::text              as toothnum,
    plannedfee::numeric         as plannedfee
from {{ source('public', 'treatment_plan') }}

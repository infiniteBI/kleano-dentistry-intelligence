-- Contact details for patients who have a pre-auth (keeps the workbook small).

select
    p.patnum                            as patient_id,
    p.fname || ' ' || p.lname           as patient_name,
    p.cellphone                         as phone,
    c.description                       as clinic_name
from {{ ref('stg_patients') }} p
left join {{ ref('stg_clinics') }} c on p.clinicnum = c.clinicnum
where p.patnum in (select patnum from {{ ref('stg_preauth_claims') }})

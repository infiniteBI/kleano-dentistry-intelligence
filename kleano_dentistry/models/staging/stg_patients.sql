-- stg_patients.sql
select
    patnum,
    lname,
    fname,
    patstatus,
    gender,
    birthdate::date             as birthdate,
    address,
    address2,
    city,
    state,
    zip,
    hmphone,
    cellphone,
    email,
    guarantor,
    clinicnum,
    hasins,
    datecreated::timestamp      as datecreated
from {{ source('public', 'patient') }}
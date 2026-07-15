-- stg_claims.sql
select
    claimnum,
    patnum,
    procnum,
    clinicnum,
    carriername,
    claimtype,
    datesent::date              as datesent,
    datereceived::date          as datereceived,
    claimstatus,
    billedamount::numeric       as billedamount,
    allowedamount::numeric      as allowedamount,
    paidamount::numeric         as paidamount,
    denialreasoncode
from {{ source('public', 'claim') }}
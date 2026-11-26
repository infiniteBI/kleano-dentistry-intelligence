-- stg_preauth_claims.sql
select
    preauthnum,
    planitemnum,
    patnum,
    clinicnum,
    carriername,
    preauthtype,
    datesent::date              as datesent,
    datereceived::date          as datereceived,
    result,
    billedamount::numeric       as billedamount,
    approvedamount::numeric     as approvedamount,
    denialreason
from {{ source('public', 'preauth_claim') }}

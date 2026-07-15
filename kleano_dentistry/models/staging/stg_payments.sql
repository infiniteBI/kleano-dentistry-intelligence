-- stg_payments.sql
select
    paymentnum,
    patnum,
    procnum,
    clinicnum,
    paymentdate::date           as paymentdate,
    paymentmethod,
    amount::numeric             as amount,
    paymentsource
from {{ source('public', 'payment') }}
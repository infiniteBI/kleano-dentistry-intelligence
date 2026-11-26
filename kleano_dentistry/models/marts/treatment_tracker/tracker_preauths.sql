-- One row per pre-determination / prior authorization sent to a carrier.
-- Excel source: pre-auth lookup for tasks + denial summary.

select
    pa.preauthnum                       as preauth_id,
    pa.planitemnum                      as plan_item_id,
    pa.patnum                           as patient_id,
    c.description                       as clinic_name,
    pa.carriername                      as carrier,
    pa.preauthtype                      as preauth_type,
    pa.datesent                         as date_sent,
    pa.datereceived                     as date_received,
    pa.datereceived - pa.datesent       as days_to_response,
    pa.result,
    pa.billedamount                     as billed_amount,
    pa.approvedamount                   as approved_amount,
    pa.denialreason                     as denial_reason
from {{ ref('stg_preauth_claims') }} pa
left join {{ ref('stg_clinics') }} c on pa.clinicnum = c.clinicnum

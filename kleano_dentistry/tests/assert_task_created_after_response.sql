-- A task is created only after the pre-auth response is received,
-- and never for a pre-auth that is still pending.
-- Returns failing rows; the test passes when it returns none.

select
    t.tasknum,
    t.datecreated,
    pa.datereceived,
    pa.result
from {{ ref('stg_tasks') }} t
join {{ ref('stg_preauth_claims') }} pa on t.preauthnum = pa.preauthnum
where pa.result = 'Pending'
   or pa.datereceived is null
   or t.datecreated < pa.datereceived

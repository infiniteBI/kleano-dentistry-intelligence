-- One row per follow-up task (created once a pre-auth response is received).
-- Excel source: the task list that the tracker workbook evaluates.
-- Deliberately unjoined to pre-auths, plan items and appointments: the
-- workbook links them with XLOOKUP / MAXIFS.

select
    t.tasknum                   as task_id,
    t.preauthnum                as preauth_id,
    t.datecreated               as task_created_date,
    t.tasktype                  as task_type,
    u.username                  as assigned_to,
    t.taskstatus                as task_status
from {{ ref('stg_tasks') }} t
left join {{ ref('stg_user_tb') }} u on t.assignedusernum = u.usernum

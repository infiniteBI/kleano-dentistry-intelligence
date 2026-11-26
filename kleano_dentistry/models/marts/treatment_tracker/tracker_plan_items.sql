-- One row per planned treatment item (procedure + tooth) from a completed exam.

select
    tp.planitemnum                      as plan_item_id,
    tp.patnum                           as patient_id,
    tp.dateplanned                      as date_planned,
    pc.abbrdesc                         as ada_code,
    pc.descript                         as procedure_name,
    tp.toothnum                         as tooth,
    tp.plannedfee                       as planned_fee,
    p.fname || ' ' || p.lname           as provider_name
from {{ ref('stg_treatment_plan') }} tp
left join {{ ref('stg_procedurecode') }} pc on tp.codenum = pc.codenum
left join {{ ref('stg_providers') }}     p  on tp.provnum = p.provnum

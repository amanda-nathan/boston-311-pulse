-- What gets reported to 311 most, per neighborhood, in the NEW system's categories (it carries nearly all
-- cases from July 2026). The two systems name categories differently ("Parking Enforcement" vs
-- "Illegal Parking"), so mixing them would split one kind of request into two rows.
{% set small_min = var('small_min', 100) %}
with r as (
    select * from {{ ref('stg_requests') }}
    where system = 'new' and opened_at >= timestamp '2026-07-01'
)
select
    neighborhood,
    coalesce(nullif(trim(reason), ''), 'Unknown')                    as topic,
    count(*)                                                         as cases_total,
    round(sum(case when is_on_time then 1 else 0 end) * 1.0
          / nullif(count(*), 0), 4)                                  as on_time_rate,
    (count(*) < {{ small_min }})                                     as is_small
from r
group by 1, 2

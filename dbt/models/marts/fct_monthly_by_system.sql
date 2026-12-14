-- 311 volume per month, split by which city system the case came from. Boston moved 311 to a new system
-- during 2026; showing the split makes the switch visible instead of letting it look like a change in
-- how much people reported.
with r as (select * from {{ ref('stg_requests') }})
select
    date_trunc('month', opened_at)                                   as month,
    system,
    count(*)                                                         as cases_opened,
    round(sum(case when is_on_time then 1 else 0 end) * 1.0
          / nullif(count(*), 0), 4)                                  as on_time_rate
from r
group by 1, 2

-- 311 responsiveness by complaint reason, per neighborhood, so the Trends page can be filtered to one.
{% set small_min = var('small_min', 100) %}
with r as (select * from {{ ref('stg_requests') }})
select
    neighborhood,
    coalesce(nullif(trim(reason), ''), 'Unknown')                    as reason,
    count(*)                                                         as cases_total,
    sum(case when is_on_time then 1 else 0 end)                      as on_time_count,
    round(sum(case when is_on_time then 1 else 0 end) * 1.0
          / nullif(count(*), 0), 4)                                  as on_time_rate,
    round(median(days_to_close), 1)                                  as median_days_to_close,
    (count(*) < {{ small_min }})                                     as is_small
from r
group by neighborhood, coalesce(nullif(trim(reason), ''), 'Unknown')

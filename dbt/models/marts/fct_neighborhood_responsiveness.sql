-- One row per neighborhood: how many requests, how many closed, the on-time rate, and the median days to
-- close. `is_small` flags neighborhoods with too few cases to read a rate into, so the dashboard and assistant
-- lead with the count, not a fragile percentage.
{% set small_min = var('small_min', 100) %}
with r as (select * from {{ ref('stg_requests') }})
select
    neighborhood,
    {{ map_area('neighborhood') }}                                    as map_area,
    count(*)                                                          as cases_total,
    sum(case when is_closed then 1 else 0 end)                        as cases_closed,
    sum(case when is_on_time then 1 else 0 end)                       as on_time_count,
    round(sum(case when is_on_time then 1 else 0 end) * 1.0
          / nullif(count(*), 0), 4)                                   as on_time_rate,
    sum(case when not is_closed and not is_on_time then 1 else 0 end) as open_and_overdue,
    round(median(days_to_close), 1)                                   as median_days_to_close,
    (count(*) < {{ small_min }})                                      as is_small
from r
group by neighborhood, {{ map_area('neighborhood') }}

-- 311 responsiveness over time: one row per month, so the dashboard can show whether on-time performance
-- is improving or slipping and whether volume is rising. Months come from when each case opened.
with r as (select * from {{ ref('stg_requests') }})
select
    date_trunc('month', opened_at)                                   as month,
    count(*)                                                         as cases_opened,
    sum(case when is_closed then 1 else 0 end)                       as cases_closed,
    sum(case when is_on_time then 1 else 0 end)                      as on_time_count,
    round(sum(case when is_on_time then 1 else 0 end) * 1.0
          / nullif(count(*), 0), 4)                                  as on_time_rate,
    round(median(days_to_close), 1)                                  as median_days_to_close
from r
where opened_at is not null
group by 1
order by 1

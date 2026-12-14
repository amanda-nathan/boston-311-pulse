-- Bike-related 311 requests in 2026, both systems: abandoned bikes, bike racks and parking, Bluebikes, and
-- the old system's general "Bicycle Issues". Small numbers, so counts lead.
with r as (select * from {{ ref('stg_requests') }})
select
    system,
    request_type,
    count(*)                                                         as cases_total,
    sum(case when is_closed then 1 else 0 end)                       as cases_closed,
    round(sum(case when is_on_time then 1 else 0 end) * 1.0
          / nullif(count(*), 0), 4)                                  as on_time_rate,
    round(median(days_to_close), 1)                                  as median_days_to_close
from r
where regexp_matches(coalesce(request_type, '') || ' ' || coalesce(reason, ''), 'bicycl|\bbikes?\b|bluebike', 'i')
group by 1, 2

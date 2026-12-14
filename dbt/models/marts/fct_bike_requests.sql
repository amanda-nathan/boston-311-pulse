-- Bike-related 311 requests in 2026, both systems: abandoned bikes, bike racks and parking, Bluebikes, and
-- the old system's general "Bicycle Issues". Small numbers, so counts lead. By month, for the time filter.
with r as (select * from {{ ref('stg_requests') }})
select
    system,
    date_trunc('month', opened_at)                                   as month,
    request_type,
    count(*)                                                         as cases_total,
    sum(case when is_closed then 1 else 0 end)                       as cases_closed,
    sum(case when is_on_time then 1 else 0 end)                      as on_time_count
from r
where regexp_matches(coalesce(request_type, '') || ' ' || coalesce(reason, ''), 'bicycl|\bbikes?\b|bluebike', 'i')
group by 1, 2, 3

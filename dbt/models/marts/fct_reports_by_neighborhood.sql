-- What gets reported to 311, per neighborhood and month, so the dashboard can filter to any time range.
-- `topic` is each system's own category: the new system's case topic, or the old system's request type.
-- The two systems name some of the same requests differently ("Parking Enforcement" vs "Illegal Parking"),
-- so a range that spans the July switch can show one kind of request as two rows; the dashboard says so.
{% set small_min = var('small_min', 100) %}
with r as (select * from {{ ref('stg_requests') }})
select
    neighborhood,
    date_trunc('month', opened_at)                                   as month,
    system,
    coalesce(nullif(trim(case when system = 'new' then reason else request_type end), ''), 'Unknown') as topic,
    count(*)                                                         as cases_total,
    sum(case when is_on_time then 1 else 0 end)                      as on_time_count
from r
group by 1, 2, 3, 4

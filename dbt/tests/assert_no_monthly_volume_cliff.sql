-- Volume: no complete month may fall below 60% of the month before. A source that quietly stops (or moves)
-- shows up here as a cliff even when every row that did arrive is valid. The current, partial month is
-- skipped. Expect zero rows.
{{ config(severity=var('freshness_severity', 'error')) }}
with m as (
    select month, sum(cases_opened) as cases
    from {{ ref('fct_monthly_by_system') }}
    where month < date_trunc('month', current_date)
    group by month
),
lagged as (
    select month, cases, lag(cases) over (order by month) as prev_cases from m
)
select month, cases, prev_cases
from lagged
where prev_cases is not null and cases < 0.6 * prev_cases

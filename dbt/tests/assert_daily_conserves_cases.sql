-- Join integrity: aggregating 311 to daily and left-joining weather must not drop or duplicate a case.
-- The sum of cases_opened across the daily+weather mart must equal the number of source requests that have
-- an open date. If the weather join ever fanned out (e.g. duplicate weather dates), this total would jump.
-- Expect zero rows.
with daily_total as (
    select sum(cases_opened) as n from {{ ref('fct_daily_311_weather') }}
),
source_total as (
    select count(*) as n from {{ ref('stg_requests') }} where opened_at is not null
)
select d.n as daily_cases, s.n as source_cases
from daily_total d, source_total s
where d.n <> s.n

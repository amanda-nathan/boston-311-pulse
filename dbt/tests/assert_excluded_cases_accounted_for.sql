-- Every case from both systems is either counted or excluded with a reason; none vanish. Expect zero rows.
with all_cases as (select count(*) as n from {{ ref('stg_requests_all') }}),
     kept as (select count(*) as n from {{ ref('stg_requests') }}),
     excluded as (select coalesce(sum(cases), 0) as n from {{ ref('fct_excluded_cases') }})
select a.n as all_cases, k.n as kept, e.n as excluded
from all_cases a, kept k, excluded e
where a.n <> k.n + e.n

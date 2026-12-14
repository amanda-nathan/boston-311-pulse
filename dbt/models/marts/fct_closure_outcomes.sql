-- "Closed" isn't the same as "fixed". For each neighborhood, how its closed 311 cases were actually closed,
-- read from the city's closure notes: work done, referred elsewhere, nothing found, duplicate, not done or
-- pending, or no detail. Rates are shares of closed cases. The on-time rate counts all of these as handled.
-- By month the case opened, so the dashboard can filter to a time range.
with c as (select * from {{ ref('int_closure_outcomes') }})
select
    neighborhood,
    month,
    count(*)                                                                   as cases_closed,
    sum(case when outcome_group = 'action_taken' then 1 else 0 end)           as action_taken,
    sum(case when outcome_group = 'referred_elsewhere' then 1 else 0 end)     as referred_elsewhere,
    sum(case when outcome_group = 'nothing_found' then 1 else 0 end)          as nothing_found,
    sum(case when outcome_group = 'duplicate' then 1 else 0 end)              as duplicate,
    sum(case when outcome_group = 'not_done_or_pending' then 1 else 0 end)    as not_done_or_pending,
    sum(case when outcome_group = 'no_detail' then 1 else 0 end)              as no_detail,
    round(sum(case when outcome_group = 'action_taken' then 1 else 0 end) * 1.0
          / nullif(count(*), 0), 4)                                            as action_taken_rate,
    round(sum(case when outcome_group = 'no_detail' then 1 else 0 end) * 1.0
          / nullif(count(*), 0), 4)                                            as no_detail_rate
from c
group by neighborhood, month

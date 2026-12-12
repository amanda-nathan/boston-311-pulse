-- THE HEADLINE METRIC, DEFINED ONCE.
-- The citywide 311 on-time rate the dashboard and assistant both read from here, and nowhere else.
--
-- `on_time_rate_weighted` is the honest figure: every case counts once, so busy neighborhoods carry their
-- true weight. `on_time_rate_naive` is the tempting wrong number, a plain average of neighborhood rates,
-- which lets a quiet neighborhood count as much as a busy one. `gap_points` is the difference. Same lesson
-- as a small-sample percentage: lead with the count and the case-weighted rate.
--
-- `flag_mismatches` counts closed cases where the city's ONTIME/OVERDUE flag disagrees with recomputing it
-- from the published open/close/SLA dates. It is a data-trust check, surfaced rather than hidden.
with r as (select * from {{ ref('stg_requests') }}),
     n as (select * from {{ ref('fct_neighborhood_responsiveness') }})
select
    (select count(*) from r)                                             as cases_total,
    (select sum(case when is_closed then 1 else 0 end) from r)           as cases_closed,
    (select sum(case when is_on_time then 1 else 0 end) from r)          as on_time_count,
    round((select sum(case when is_on_time then 1 else 0 end) from r) * 1.0
          / nullif((select count(*) from r), 0), 4)                      as on_time_rate_weighted,
    round((select avg(on_time_rate) from n), 4)                          as on_time_rate_naive,
    round((select avg(on_time_rate) from n)
          - (select sum(case when is_on_time then 1 else 0 end) from r) * 1.0
            / nullif((select count(*) from r), 0), 4)                    as gap_points,
    round((select median(days_to_close) from r), 1)                      as median_days_to_close,
    (select count(*) from r
       where recomputed_on_time is not null
         and recomputed_on_time <> is_on_time)                           as flag_mismatches

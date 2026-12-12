-- Daily 311 activity joined to that day's Boston weather (two independent public sources, joined by date).
-- Lets the dashboard ask whether request volume and on-time performance move with snow and storms.
with r as (select * from {{ ref('stg_requests') }}),
     w as (select * from {{ ref('stg_weather') }}),
     daily as (
        select
            cast(opened_at as date)                                   as day,
            count(*)                                                  as cases_opened,
            sum(case when is_on_time then 1 else 0 end)               as on_time_count,
            round(sum(case when is_on_time then 1 else 0 end) * 1.0
                  / nullif(count(*), 0), 4)                           as on_time_rate,
            round(median(days_to_close), 1)                           as median_days_to_close
        from r
        where opened_at is not null
        group by 1
     )
select
    d.day,
    d.cases_opened,
    d.on_time_count,
    d.on_time_rate,
    d.median_days_to_close,
    w.temp_max_f,
    w.precip_in,
    w.snowfall_in,
    (coalesce(w.snowfall_in, 0) > 0)                                  as is_snow_day
from daily d
left join w on d.day = w.weather_date
order by d.day

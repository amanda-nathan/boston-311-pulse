-- Every 311 case from BOTH systems, one row each, with why a case is left out of the numbers (if it is).
-- Kept as the audit trail: the dashboard's data-health box reads exclusions from here.
--
-- neighborhood: placed by the case's own coordinates in a City of Boston boundary polygon, so both systems
-- are grouped the same way even though they label neighborhoods differently. Falls back to the label
-- crosswalk when a case has no usable coordinates; "Unknown" if neither works.
{{ config(materialized='table') }}
with unioned as (
    select * from {{ ref('stg_requests_old') }}
    union all by name
    select * from {{ ref('stg_requests_new') }}
),
located as (
    select
        u.*,
        coalesce(
            (select n.neighborhood from {{ ref('stg_neighborhoods') }} n
              where u.latitude is not null and u.longitude is not null
                and ST_Contains(n.geom, ST_Point(u.longitude, u.latitude))
              limit 1),
            {{ neighborhood_from_label('u.neighborhood_label') }},
            'Unknown')                                                      as neighborhood
    from unioned u
)
select
    *,
    case
        when exclude_reason is not null then exclude_reason
        when opened_at is null then 'no open date'
        when opened_at < timestamp '2026-01-01' then 'opened before 2026'
    end                                                                     as excluded_because,
    (case_status = 'Closed' and closed_at is not null)                      as is_closed,
    (on_time_flag = 'ONTIME')                                               as is_on_time,
    -- Durations and comparisons use exact instants (*_utc), so a case that opens and closes across a
    -- daylight-saving change isn't measured an hour off, or shown closing before it opened.
    case when case_status = 'Closed' and closed_utc is not null
         then epoch(closed_utc - opened_utc) / 86400.0 end                  as days_to_close,
    case when case_status = 'Closed' and closed_utc is not null and sla_target_utc is not null
         then (closed_utc <= sla_target_utc) end                           as recomputed_on_time
from located

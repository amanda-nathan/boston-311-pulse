-- Boston 311 service requests, typed and with the responsiveness fields derived once.
--   is_closed        the case has been resolved
--   is_on_time       the city's own on-time flag (ONTIME vs OVERDUE)
--   days_to_close    open to close, in days, for closed cases only
--   recomputed_on_time  for closed cases with an SLA target, whether it actually closed by the target.
--                       Kept so the mart can reconcile the city's flag against the dates it published.
with raw as (
    select * from read_csv_auto('{{ var("raw_dir", "../data/raw") }}/service_requests.csv',
                                header=true, all_varchar=true)
),
typed as (
    select
        cast(case_enquiry_id as varchar)        as case_id,
        try_cast(open_dt as timestamp)          as opened_at,
        try_cast(closed_dt as timestamp)        as closed_at,
        try_cast(sla_target_dt as timestamp)    as sla_target_at,
        upper(trim(on_time))                     as on_time_flag,
        case_status,
        reason,
        type                                     as request_type,
        department,
        coalesce(nullif(trim(neighborhood), ''), 'Unknown') as neighborhood,
        city_council_district,
        location_zipcode,
        source
    from raw
    where case_enquiry_id is not null
)
select
    *,
    (case_status = 'Closed' and closed_at is not null)                        as is_closed,
    (on_time_flag = 'ONTIME')                                                 as is_on_time,
    case when case_status = 'Closed' and closed_at is not null
         then epoch(closed_at - opened_at) / 86400.0 end                      as days_to_close,
    case when case_status = 'Closed' and closed_at is not null and sla_target_at is not null
         then (closed_at <= sla_target_at) end                               as recomputed_on_time
from typed

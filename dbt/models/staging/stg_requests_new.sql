-- New 311 system ("BCS-" case numbers), live since 2025 and carrying nearly all cases from July 2026.
-- Times are published in UTC (the city's CSV marks them +00; the API drops the marker), so we read them
-- explicitly as UTC, never in whatever time zone the machine runs in. `*_utc` are exact instants, used for
-- durations and comparisons; `*_at` are Boston local clock times, used to group by day and month alongside
-- the old system and the weather. Street addresses are not ingested.
with raw as (
    select * from read_csv_auto('{{ var("raw_dir", "../data/raw") }}/service_requests_new.csv.gz',
                                header=true, all_varchar=true)
)
select
    'new'                                                                            as system,
    case_id,
    timezone('UTC', try_cast(open_date as timestamp))                               as opened_utc,
    timezone('America/New_York', timezone('UTC', try_cast(open_date as timestamp)))  as opened_at,
    timezone('UTC', try_cast(close_date as timestamp))                              as closed_utc,
    timezone('America/New_York', timezone('UTC', try_cast(close_date as timestamp)))  as closed_at,
    timezone('UTC', try_cast(target_close_date as timestamp))                       as sla_target_utc,
    timezone('America/New_York', timezone('UTC', try_cast(target_close_date as timestamp)))  as sla_target_at,
    upper(trim(on_time))                                                             as on_time_flag,
    case_status,
    case_topic                                                                       as reason,
    service_name                                                                     as request_type,
    assigned_department                                                              as department,
    nullif(trim(neighborhood), '')                                                   as neighborhood_label,
    city_council_district,
    zip_code                                                                         as location_zipcode,
    report_source                                                                    as source,
    -- The new system doesn't say whether a resident or city staff opened a case.
    'Not recorded'                                                                   as opened_by,
    nullif(trim(closure_reason), '')                                                 as closure_outcome,
    nullif(trim(closure_comments), '')                                               as closure_note,
    try_cast(latitude as double)                                                     as latitude,
    try_cast(longitude as double)                                                    as longitude,
    case
        -- Handed off to another case (often in the other system); the other case is the one we count.
        when closure_reason = 'Transitioned' then 'transitioned to another case'
        -- The city's own test records from launching the new system.
        when closure_comments ilike '%test for launch%' or closure_comments ilike '%closing test case%' then 'test record'
    end                                                                              as exclude_reason
from raw
where case_id is not null

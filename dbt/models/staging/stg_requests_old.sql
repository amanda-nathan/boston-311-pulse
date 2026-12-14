-- Old 311 system (12-digit case numbers). Stopped receiving new cases on Nov 10, 2026.
-- The old file packs the closure into one string: "Case Closed. Closed date : <date> <outcome> <note>".
-- We split it into an outcome word (Resolved, Noted, ...) and the free-text note.
with raw as (
    select * from read_csv_auto('{{ var("raw_dir", "../data/raw") }}/service_requests.csv.gz',
                                header=true, all_varchar=true)
),
parsed as (
    select
        *,
        trim(regexp_extract(closure_reason,
             '\d{2}:\d{2}:\d{2}(?:\.\d+)?(?: E[SD]T \d{4})?\s*(.*)$', 1)) as closure_rest
    from raw
)
select
    'old'                                                     as system,
    cast(case_enquiry_id as varchar)                          as case_id,
    -- Published as Boston local clock times. `*_utc` pins each to an exact instant for durations.
    try_cast(open_dt as timestamp)                            as opened_at,
    try_cast(closed_dt as timestamp)                          as closed_at,
    try_cast(sla_target_dt as timestamp)                      as sla_target_at,
    timezone('America/New_York', try_cast(open_dt as timestamp))       as opened_utc,
    timezone('America/New_York', try_cast(closed_dt as timestamp))     as closed_utc,
    timezone('America/New_York', try_cast(sla_target_dt as timestamp)) as sla_target_utc,
    upper(trim(on_time))                                      as on_time_flag,
    case_status,
    reason,
    type                                                      as request_type,
    department,
    nullif(trim(neighborhood), '')                            as neighborhood_label,
    city_council_district,
    location_zipcode,
    source,
    case when source in ('Citizens Connect App', 'Constituent Call', 'Self Service') then 'Resident'
         when source in ('Employee Generated', 'City Worker App') then 'City staff'
         else 'Other' end                                     as opened_by,
    nullif(regexp_extract(closure_rest, '^(?:Case )?(\w+)', 1), '')        as closure_outcome,
    nullif(trim(regexp_replace(closure_rest, '^(?:Case )?\w+\s*', '')), '') as closure_note,
    try_cast(latitude as double)                              as latitude,
    try_cast(longitude as double)                             as longitude,
    -- A case the city re-entered in the new system (its closure note names the new BCS- case) is counted
    -- once, there.
    case when regexp_matches(closure_reason, 'BCS-\d+') then 're-entered in new system' end as exclude_reason
from parsed
where case_enquiry_id is not null

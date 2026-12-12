-- Daily Boston weather (Open-Meteo). One row per calendar day, joined to 311 by date downstream.
with raw as (
    select * from read_csv_auto('{{ var("raw_dir", "../data/raw") }}/weather.csv', header=true, all_varchar=true)
)
select
    try_cast(date as date)          as weather_date,
    try_cast(temp_max_f as double)  as temp_max_f,
    try_cast(precip_in as double)   as precip_in,
    try_cast(snowfall_in as double) as snowfall_in
from raw
where date is not null

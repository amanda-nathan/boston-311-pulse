-- 311 responsiveness aggregated to the City of Boston's neighborhood-boundary names, for the choropleth.
-- The 311 file uses some labels that don't match the boundary polygons (e.g. "Allston" and "Brighton"
-- separately, a long Fenway label, two South Boston variants), so we crosswalk each 311 neighborhood to the
-- matching polygon name and aggregate there. Labels with no polygon (generic "Boston", "Unknown", the
-- edge-of-city "Chestnut Hill") map to null and are dropped. Rates are recomputed at the polygon level so a
-- merged area (e.g. Allston + Brighton) gets one correct, case-weighted number.
with r as (select * from {{ ref('stg_requests') }}),
mapped as (
    select
        case neighborhood
            when 'Allston' then 'Allston/Brighton'
            when 'Brighton' then 'Allston/Brighton'
            when 'Allston / Brighton' then 'Allston/Brighton'
            when 'Downtown / Financial District' then 'Financial District/Downtown'
            when 'Fenway / Kenmore / Audubon Circle / Longwood' then 'Fenway/Kenmore'
            when 'Greater Mattapan' then 'Mattapan'
            when 'South Boston / South Boston Waterfront' then 'South Boston'
            when 'Boston' then null
            when 'Unknown' then null
            when 'Chestnut Hill' then null
            else neighborhood
        end as map_area,
        is_on_time,
        is_closed,
        days_to_close
    from r
)
select
    map_area,
    count(*)                                                     as cases_total,
    sum(case when is_on_time then 1 else 0 end)                  as on_time_count,
    round(sum(case when is_on_time then 1 else 0 end) * 1.0
          / nullif(count(*), 0), 4)                              as on_time_rate,
    round(median(days_to_close), 1)                              as median_days_to_close
from mapped
where map_area is not null
group by map_area

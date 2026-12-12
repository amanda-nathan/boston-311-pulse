{# Crosswalk a 311 neighborhood label to the City of Boston boundary-polygon name used on the map.
   Single source of truth, used by both the neighborhood fact and the map fact so highlighting lines up.
   Labels with no polygon (generic "Boston", "Unknown", edge-of-city "Chestnut Hill") map to null. #}
{% macro map_area(col) %}
case {{ col }}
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
    else {{ col }}
end
{% endmacro %}

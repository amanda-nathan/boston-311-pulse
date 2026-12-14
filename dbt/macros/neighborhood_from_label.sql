{# Crosswalk a 311 neighborhood LABEL (old or new system) to a City of Boston boundary-polygon name.
   Only used when a case has no usable coordinates; otherwise the case is placed by its coordinates.
   The two systems label neighborhoods differently (the old one lumps Allston/Brighton and Downtown areas
   together; the new one splits them), so labels alone can't be compared across the switch.
   Labels with no polygon (generic "Boston", edge-of-city "Chestnut Hill") map to null. #}
{% macro neighborhood_from_label(col) %}
case {{ col }}
    when 'Allston' then 'Allston/Brighton'
    when 'Brighton' then 'Allston/Brighton'
    when 'Allston / Brighton' then 'Allston/Brighton'
    when 'Downtown / Financial District' then 'Financial District/Downtown'
    when 'Downtown' then 'Financial District/Downtown'
    when 'Leather District' then 'Financial District/Downtown'
    when 'Fenway / Kenmore / Audubon Circle / Longwood' then 'Fenway/Kenmore'
    when 'Fenway' then 'Fenway/Kenmore'
    when 'Longwood' then 'Fenway/Kenmore'
    when 'Greater Mattapan' then 'Mattapan'
    when 'South Boston / South Boston Waterfront' then 'South Boston'
    when 'South Boston Waterfront' then 'South Boston'
    when 'Boston' then null
    when 'Chestnut Hill' then null
    else nullif(trim({{ col }}), '')
end
{% endmacro %}

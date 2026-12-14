-- City of Boston neighborhood boundary polygons (the same layer the map draws).
select name as neighborhood, geom
from ST_Read('{{ var("raw_dir", "../data/raw") }}/neighborhoods.geojson')

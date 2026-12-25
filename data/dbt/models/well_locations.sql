{{ config(schema='geospatial') }}
select idpozo, latitud, longitud,
{% if target.name == 'cloud' %}
       st_geogpoint(longitud, latitud)
{% else %}
       concat('POINT(',longitud,' ',latitud,')')
{% endif %} as location
from {{ ref('dim_pozo') }}
where latitud between -56 and -21 and longitud between -74 and -53

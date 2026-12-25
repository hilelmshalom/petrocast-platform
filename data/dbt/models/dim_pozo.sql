{{ config(schema='gold') }}
select idpozo, sigla, formprod, cuenca, profundidad, latitud, longitud, fecha_extraccion from {{ ref('wells') }}
qualify row_number() over (partition by idpozo order by raw_row_number desc) = 1

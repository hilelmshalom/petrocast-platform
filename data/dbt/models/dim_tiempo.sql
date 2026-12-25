{{ config(schema='gold') }}
select distinct fecha_periodo, extract(year from fecha_periodo) as anio,
       extract(month from fecha_periodo) as mes
from {{ ref('production') }}

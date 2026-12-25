{{ config(schema='silver') }}
select {{ number('idpozo','int64') }} as idpozo, sigla, formprod, cuenca,
       {{ number('profundidad') }} as profundidad,
       {{ number('coordenadax') }} as longitud, {{ number('coordenaday') }} as latitud,
       fecha_extraccion, raw_row_number
from {{ source('raw','listado_pozos') }}
where fecha_extraccion = date '{{ var("day") }}'

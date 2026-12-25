{{ config(schema='silver') }}
select {{ number('idpozo','int64') }} as idpozo, {{ month_end() }} as fecha_periodo,
       {{ number('prod_pet') }} as prod_pet, {{ number('prod_gas') }} * 1000 as prod_gas_m3,
       {{ number('prod_agua') }} as prod_agua, {{ number('tef') }} as tef,
       {{ number('profundidad') }} as profundidad,
       {{ number('coordenadax') }} as longitud, {{ number('coordenaday') }} as latitud,
       sigla, tipoestado, formacion, cuenca, provincia, idempresa, empresa,
       idareapermisoconcesion, areapermisoconcesion, fecha_extraccion, raw_row_number
from {{ source('raw','produccion_no_convencional') }}
where fecha_extraccion = date '{{ var("day") }}'

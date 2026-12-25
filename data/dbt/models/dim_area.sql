{{ config(schema='gold') }}
select distinct idareapermisoconcesion, areapermisoconcesion, provincia, cuenca
from {{ ref('production') }}

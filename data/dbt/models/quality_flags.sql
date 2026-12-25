{{ config(schema='audit') }}
select p.idpozo, p.fecha_periodo, w.idpozo is null as missing_inventory,
       p.prod_pet < 0 or p.prod_gas_m3 < 0 or p.prod_agua < 0 as negative_volume,
       p.tef not between 0 and 31 as invalid_tef
from {{ ref('production') }} p left join {{ ref('wells') }} w on p.idpozo = w.idpozo
where w.idpozo is null or p.prod_pet < 0 or p.prod_gas_m3 < 0 or p.prod_agua < 0
   or p.tef not between 0 and 31

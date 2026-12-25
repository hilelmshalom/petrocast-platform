{{ config(schema='features') }}
select p.idpozo, p.fecha_periodo, p.prod_pet, p.prod_gas_m3, p.prod_agua, p.tef,
       case when p.tef > 0 then p.prod_pet / p.tef end as tasa_diaria_pet,
       p.tipoestado,
       case when p.latitud between -56 and -21 and p.longitud between -74 and -53
            then p.latitud else g.latitud end as latitud,
       case when p.latitud between -56 and -21 and p.longitud between -74 and -53
            then p.longitud else g.longitud end as longitud,
       coalesce(p.profundidad, w.profundidad) as profundidad,
       p.formacion, coalesce(p.cuenca, w.cuenca) as cuenca, p.fecha_extraccion
from {{ ref('fct_produccion_pozo_mes') }} p
left join {{ ref('dim_pozo') }} w on p.idpozo = w.idpozo
left join {{ ref('well_locations') }} g on p.idpozo = g.idpozo

{{ config(schema='audit') }}
with wells as (select * from {{ ref('wells') }}),
prod as (select * from {{ ref('production') }}),
checks as (
    select 'well_keys' as check_name, 'error' as severity,
           count(*) - count(distinct idpozo) as failures from wells
    union all
    select 'invalid_month_or_id','error',count(*) from prod
    where idpozo is null or fecha_periodo is null
    union all
    select 'measures','error',count(*) from prod
    where prod_pet is null or prod_gas_m3 is null or prod_agua is null or tef is null
    union all
    select 'duplicate_month','error',count(*) from (
      select idpozo, fecha_periodo from prod group by 1,2 having count(*) > 1
    ) as duplicates
    union all
    select 'missing_inventory','warn',count(*) from prod p
    left join wells w on p.idpozo = w.idpozo where w.idpozo is null
    union all
    select 'negative_volume','warn',count(*) from prod
    where prod_pet < 0 or prod_gas_m3 < 0 or prod_agua < 0
    union all
    select 'tef_range','warn',count(*) from prod where tef not between 0 and 31
    union all
    select 'location','warn',count(*) from wells
    where latitud is null or longitud is null or latitud not between -56 and -21
       or longitud not between -74 and -53
)
select date '{{ var("day") }}' as fecha_extraccion, * from checks

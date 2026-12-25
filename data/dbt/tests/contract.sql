with data as (select * from {{ ref('well_month') }})
select idpozo, fecha_periodo from data
group by 1,2 having count(*) != 1
union all
select idpozo, fecha_periodo from data
where (tef <= 0 and tasa_diaria_pet is not null)
   or (tef > 0 and (tasa_diaria_pet is null or abs(tasa_diaria_pet * tef - prod_pet) > 0.00001))
   or fecha_extraccion != date '{{ var("day") }}'

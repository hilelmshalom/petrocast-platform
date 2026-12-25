{{ config(schema='gold') }}
select * from {{ ref('production') }}
qualify row_number() over (partition by idpozo, fecha_periodo order by raw_row_number desc) = 1

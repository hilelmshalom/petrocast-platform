{{ config(schema='gold') }}
select idempresa, empresa from {{ ref('production') }}
where idempresa is not null
qualify row_number() over (partition by idempresa order by fecha_periodo desc, raw_row_number desc) = 1

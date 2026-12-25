select * from {{ ref('quality_results') }} where severity = 'error' and failures > 0

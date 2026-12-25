{% macro generate_schema_name(custom_schema_name, node) %}
  {{ custom_schema_name or target.schema }}
{% endmacro %}

{% macro generate_alias_name(custom_alias_name=none, node=none) %}
  {{ (custom_alias_name or node.name) ~ ('_' ~ var('run_key') if target.name == 'cloud' else '') }}
{% endmacro %}

{% macro number(col, kind='float64') %}
  {% if target.name == 'cloud' %}
    safe_cast({{ col }} as {{ kind }})
  {% else %}
    try_cast({{ col }} as {{ 'bigint' if kind == 'int64' else 'double' }})
  {% endif %}
{% endmacro %}

{% macro month_end() %}
  {% if target.name == 'cloud' %}
    last_day(safe.parse_date('%Y-%m', concat(anio, '-', mes)))
  {% else %}
    last_day(try_strptime(concat(anio, '-', mes), '%Y-%m'))
  {% endif %}
{% endmacro %}

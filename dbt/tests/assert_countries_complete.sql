-- The decomposition mart must hold exactly the configured countries.
with expected as (
    {%- for c in var("countries") %}
    select '{{ c }}' as country{% if not loop.last %} union all{% endif %}
    {%- endfor %}
),
actual as (select distinct country from {{ ref('mart_country_daily') }})
select coalesce(e.country, a.country) as country,
       case when a.country is null then 'missing' else 'unexpected' end as problem
from expected as e
full outer join actual as a on e.country = a.country
where e.country is null or a.country is null

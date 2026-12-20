-- Every country with sector data must have every focus sector it publishes
-- (config: sectors.not_published lists known gaps, e.g. FR has no Data & Analytics).
{%- set gaps = var("sectors_not_published") %}
{%- set pairs = [] %}
{%- for c in var("sector_countries") %}{% for s in var("focus_sectors") %}
{%- if s not in gaps.get(c, []) %}{% do pairs.append((c, s)) %}{% endif %}
{%- endfor %}{% endfor %}
with expected as (
    {%- for c, s in pairs %}
    select '{{ c }}' as country, '{{ s }}' as sector{% if not loop.last %} union all{% endif %}
    {%- endfor %}
),
actual as (select distinct country, sector from {{ ref('mart_sector_daily') }})
select e.country, e.sector
from expected as e
left join actual as a on e.country = a.country and e.sector = a.sector
where a.country is null

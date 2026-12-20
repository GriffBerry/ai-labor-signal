-- The sectors named in config/analysis.toml, total postings only.
select date, country, sector, index_sa, upstream_sha
from {{ ref('stg_sector_index') }}
where posting_type = '{{ var("sector_variable") }}'
  and sector in (
    {%- for s in var("focus_sectors") %}'{{ s }}'{% if not loop.last %}, {% endif %}{% endfor -%}
  )

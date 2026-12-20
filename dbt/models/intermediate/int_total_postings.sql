-- Total postings only (config: decomposition.total_index_variable).
select date, country, index_sa, index_nsa, upstream_sha
from {{ ref('stg_postings_index') }}
where posting_type = '{{ var("total_variable") }}'

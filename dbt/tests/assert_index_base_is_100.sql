-- Every country's total index must equal 100 on the base date (both SA and NSA).
select country, index_sa, index_nsa
from {{ ref('int_total_postings') }}
where date = cast('{{ var("base_date") }}' as date)
  and (abs(index_sa - 100) > 0.01 or abs(index_nsa - 100) > 0.01)

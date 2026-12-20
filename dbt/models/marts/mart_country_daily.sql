-- AI share joined to the total postings index on (date, country): the decomposition input.
-- Inner join: only days present in both (index data start 2020-02-01).
select
    s.date,
    s.country,
    s.ai_share_pct,
    t.index_nsa as total_index_nsa,
    t.index_sa as total_index_sa,
    s.upstream_sha as ai_share_sha,
    t.upstream_sha as index_sha
from {{ ref('stg_ai_share') }} as s
inner join {{ ref('int_total_postings') }} as t
    on s.date = t.date and s.country = t.country

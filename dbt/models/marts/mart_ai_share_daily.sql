-- Full AI share history (from 2019-01-01), for trend analysis that doesn't need the index.
select date, country, ai_share_pct, upstream_sha as ai_share_sha
from {{ ref('stg_ai_share') }}

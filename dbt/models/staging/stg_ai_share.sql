-- One row per (date, country). Percent, not a fraction.
select
    cast(date as date) as date,
    jobcountry as country,
    AI_share_postings as ai_share_pct,
    upstream_sha
from {{ source('raw', 'ai_share') }}

-- Focus sector indexes beside the AI share, for the sector-context view.
select
    f.date,
    f.country,
    f.sector,
    f.index_sa as sector_index_sa,
    s.ai_share_pct,
    f.upstream_sha as sector_sha
from {{ ref('int_focus_sectors') }} as f
left join {{ ref('stg_ai_share') }} as s
    on f.date = s.date and f.country = s.country

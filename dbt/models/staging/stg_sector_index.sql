-- One row per (date, country, posting_type, sector). Sector indexes are seasonally adjusted only.
select
    cast(date as date) as date,
    jobcountry as country,
    variable as posting_type,
    display_name as sector,
    indeed_job_postings_index as index_sa,
    upstream_sha
from {{ source('raw', 'sector_index') }}

-- One row per (date, country, posting_type). Index = 100 on 2020-02-01.
select
    cast(date as date) as date,
    jobcountry as country,
    variable as posting_type,
    indeed_job_postings_index_SA as index_sa,
    indeed_job_postings_index_NSA as index_nsa,
    upstream_sha
from {{ source('raw', 'postings_index') }}

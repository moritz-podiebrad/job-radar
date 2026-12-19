-- One row per BA job ad: its latest version plus when the ingestion saw it.

with jobs as (
    select * from {{ ref('stg_ba_jobs') }}
),

sightings as (
    select * from {{ ref('stg_ba_sightings') }}
),

seen_per_ad as (
    select
        source,
        source_id,
        min(seen_at) as first_seen,
        max(seen_at) as last_seen
    from sightings
    group by source, source_id
)

select
    jobs.*,
    seen_per_ad.first_seen,
    seen_per_ad.last_seen,
    -- Active: found by the latest completed run. All rows of a run share one
    -- seen_at, so equality works. Ads without sightings count as inactive.
    coalesce(
        seen_per_ad.last_seen = (select max(seen_at) from sightings), false
    ) as is_active
from jobs
left join seen_per_ad using (source, source_id)

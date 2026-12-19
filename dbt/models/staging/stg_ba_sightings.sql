-- One row per BA job ad and ingestion run that found it.

select
    'ba' as source,
    source_id,
    seen_at
from {{ source('ba', 'raw_ba_sightings') }}

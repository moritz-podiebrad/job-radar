-- One row per BA job ad: its latest version, with the JSON unpacked into columns.

with versions as (
    select * from {{ source('ba', 'raw_ba_jobs') }}
),

latest as (
    select *
    from versions
    -- Bronze keeps every version; downstream models only need the current one.
    qualify row_number() over (partition by source_id order by changed_at desc) = 1
)

select
    -- Keys and versions
    'ba' as source,
    source_id,
    changed_at,
    ingested_at,

    -- Content
    details_payload ->> '$.stellenangebotsTitel' as title,
    details_payload ->> '$.firma' as company,
    details_payload ->> '$.hauptberuf' as occupation,
    details_payload ->> '$.stellenangebotsBeschreibung' as description,

    -- Location: the search hit holds one location and its distance;
    -- the details list all locations of the ad.
    search_payload ->> '$.stellenlokationen[0].adresse.ort' as city,
    search_payload ->> '$.stellenlokationen[0].adresse.plz' as postal_code,
    search_payload ->> '$.stellenlokationen[0].adresse.region' as region,
    search_payload ->> '$.stellenlokationen[0].adresse.land' as country,
    (search_payload ->> '$.entfernung')::integer as distance_km,
    details_payload ->> '$.stellenlokationen[*].adresse.ort' as cities,

    -- Working conditions; NULL means the ad says nothing about it.
    (details_payload ->> '$.homeofficemoeglich')::boolean as remote_possible,
    (details_payload ->> '$.arbeitszeitVollzeit')::boolean as is_full_time,
    nullif(details_payload ->> '$.vertragsdauer', 'KEINE_ANGABE') as contract_type,
    (details_payload ->> '$.istArbeitnehmerUeberlassung')::boolean as is_temp_agency,
    (details_payload ->> '$.istPrivateArbeitsvermittlung')::boolean as is_private_agency,

    -- Salary: a range, or a fixed amount stored as min = max.
    coalesce(
        details_payload ->> '$.gehaltsspanneVon', details_payload ->> '$.festgehalt'
    )::double as salary_min,
    coalesce(
        details_payload ->> '$.gehaltsspanneBis', details_payload ->> '$.festgehalt'
    )::double as salary_max,
    nullif(details_payload ->> '$.verguetungsangabe', 'KEINE_ANGABEN') as salary_period,

    -- Dates and link
    (details_payload ->> '$.datumErsteVeroeffentlichung')::date as first_published_on,
    (details_payload ->> '$.eintrittszeitraum.von')::date as start_on,
    details_payload ->> '$.externeURL' as external_url
from latest

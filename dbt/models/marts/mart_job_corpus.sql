-- Active job ads with the text the ranking searches and a hash to detect changes.

with active as (
    select * from {{ ref('int_job_lifecycle') }}
    where is_active
),

with_text as (
    select
        *,
        -- Most telling fields first: embedding models (M5b) only read the start.
        -- Company names often carry the industry, e.g. "... Pharma GmbH".
        concat_ws(chr(10), title, occupation, company, description) as retrieval_text
    from active
)

select
    *,
    -- Fingerprint of the text: embeddings only need recomputing when it changes.
    md5(retrieval_text) as content_hash
from with_text

"""Keyword ranking with BM25 via DuckDB full-text search."""

import duckdb

from job_radar.config import Profile

CORPUS_TABLE = "mart_job_corpus"
MATCHES_TABLE = "job_matches"
# Everything except letters separates words. Umlauts and ß count as letters, so
# "Großhandel" stays one word; the German stemmer normalises them itself.
WORD_SEPARATORS = "[^a-zäöüß]+"

# Scores every ad for one area; $-names are filled in per area.
AREA_RANKING_SQL = f"""
    INSERT INTO {MATCHES_TABLE}
    SELECT
        $area AS area,
        source,
        source_id,
        score,
        row_number() OVER (ORDER BY score DESC, source_id) AS rank
    FROM (
        SELECT *, fts_main_{CORPUS_TABLE}.match_bm25(source_id, $query) AS score
        FROM {CORPUS_TABLE}
    )
    WHERE score IS NOT NULL
        -- Hard filters; a missing value never excludes an ad.
        AND NOT ($exclude_temp_agency AND coalesce(is_temp_agency, false))
        AND (
            len($countries) = 0
            OR country IS NULL
            OR list_contains($countries, country)
        )
"""


def rank_profile(
    connection: duckdb.DuckDBPyConnection, profile: Profile
) -> dict[str, int]:
    """Rank the job ads once per profile area and store every match.

    Rebuilds the full-text index, then replaces the matches table with one row
    per area and matching ad: its BM25 score and its rank within the area. Ads
    that contain none of the area's keywords are left out.

    Args:
        connection: Open DuckDB connection with write access.
        profile: Areas to rank and filters to apply.

    Returns:
        Number of matches per area name.
    """
    create_index(connection)
    connection.execute(
        f"""
        CREATE OR REPLACE TABLE {MATCHES_TABLE} (
            area VARCHAR, source VARCHAR, source_id VARCHAR, score DOUBLE, rank BIGINT
        )
        """
    )
    for area in profile.areas:
        connection.execute(
            AREA_RANKING_SQL,
            {
                "area": area.name,
                "query": " ".join(area.keywords),
                "exclude_temp_agency": profile.filters.exclude_temp_agency,
                "countries": profile.filters.countries,
            },
        )
    counts = dict(
        connection.execute(
            f"SELECT area, count(*) FROM {MATCHES_TABLE} GROUP BY area"
        ).fetchall()
    )
    return {area.name: counts.get(area.name, 0) for area in profile.areas}


def create_index(connection: duckdb.DuckDBPyConnection) -> None:
    """Build the full-text index over the job corpus, replacing an old one.

    dbt replaces the corpus table on every build and the index does not follow
    it, so rebuild the index before each ranking.

    Args:
        connection: Open DuckDB connection with write access.
    """
    # Downloads the extension once, then loads the local copy.
    connection.install_extension("fts")
    connection.load_extension("fts")
    # No stopword list: BM25 already weights frequent words like "und" low.
    connection.execute(
        f"""
        PRAGMA create_fts_index(
            '{CORPUS_TABLE}', 'source_id', 'retrieval_text',
            stemmer = 'german', stopwords = 'none',
            ignore = '{WORD_SEPARATORS}', strip_accents = 0, overwrite = 1
        )
        """
    )

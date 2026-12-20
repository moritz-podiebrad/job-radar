"""Tests for the BM25 keyword ranking."""

from collections.abc import Iterator

import duckdb
import pytest

from job_radar.config import Area, Profile, ProfileFilters
from job_radar.retrieval import bm25


@pytest.fixture
def connection() -> Iterator[duckdb.DuckDBPyConnection]:
    connection = duckdb.connect()
    connection.execute(
        f"""
        CREATE TABLE {bm25.CORPUS_TABLE} (
            source VARCHAR, source_id VARCHAR, retrieval_text VARCHAR,
            is_temp_agency BOOLEAN, country VARCHAR
        )
        """
    )
    yield connection
    connection.close()


def add_ads(connection: duckdb.DuckDBPyConnection, ads: dict[str, str]) -> None:
    for source_id, text in ads.items():
        add_ad(connection, source_id, text)


def add_ad(
    connection: duckdb.DuckDBPyConnection,
    source_id: str,
    text: str,
    is_temp_agency: bool | None = None,
    country: str | None = None,
) -> None:
    connection.execute(
        f"INSERT INTO {bm25.CORPUS_TABLE} VALUES ('ba', ?, ?, ?, ?)",
        [source_id, text, is_temp_agency, country],
    )


def matching_ids(connection: duckdb.DuckDBPyConnection, query: str) -> list[str]:
    rows = connection.execute(
        f"""
        SELECT source_id FROM {bm25.CORPUS_TABLE}
        WHERE fts_main_{bm25.CORPUS_TABLE}.match_bm25(source_id, ?) IS NOT NULL
        ORDER BY source_id
        """,
        [query],
    ).fetchall()
    return [row[0] for row in rows]


def test_index_matches_other_word_forms(
    connection: duckdb.DuckDBPyConnection,
) -> None:
    add_ads(connection, {"A": "Entwicklung von Laborsoftware", "B": "Lagerist"})

    bm25.create_index(connection)

    assert matching_ids(connection, "Entwickler") == ["A"]


def test_index_keeps_words_with_sharp_s_whole(
    connection: duckdb.DuckDBPyConnection,
) -> None:
    # The default pattern would split "Großhandel" into "gro" and "handel".
    add_ads(connection, {"A": "Lagerist im Großhandel", "B": "Handel mit Chemikalien"})

    bm25.create_index(connection)

    assert matching_ids(connection, "Handel") == ["B"]


def test_rebuilt_index_follows_a_replaced_table(
    connection: duckdb.DuckDBPyConnection,
) -> None:
    add_ads(connection, {"A": "Data Engineer"})
    bm25.create_index(connection)
    # dbt replaces the table on every build; the old index would miss "B".
    connection.execute(
        f"CREATE OR REPLACE TABLE {bm25.CORPUS_TABLE} AS SELECT 'B' AS source_id, "
        "'Data Engineer' AS retrieval_text"
    )

    bm25.create_index(connection)

    assert matching_ids(connection, "Data Engineer") == ["B"]


def stored_matches(connection: duckdb.DuckDBPyConnection) -> list[tuple[str, str, int]]:
    return connection.execute(
        f"SELECT area, source_id, rank FROM {bm25.MATCHES_TABLE} ORDER BY area, rank"
    ).fetchall()


def test_rank_profile_ranks_each_area_separately(
    connection: duckdb.DuckDBPyConnection,
) -> None:
    add_ads(connection, {"A": "Python und SQL", "B": "Python", "C": "LIMS im Labor"})
    profile = Profile(
        areas=[
            Area(name="Technisch", keywords=["Python", "SQL"]),
            Area(name="Labor", keywords=["LIMS"]),
        ]
    )

    counts = bm25.rank_profile(connection, profile)

    assert counts == {"Technisch": 2, "Labor": 1}
    assert stored_matches(connection) == [
        ("Labor", "C", 1),
        ("Technisch", "A", 1),
        ("Technisch", "B", 2),
    ]


def test_rank_profile_drops_temp_agency_ads_but_keeps_unknown(
    connection: duckdb.DuckDBPyConnection,
) -> None:
    add_ad(connection, "A", "Python", is_temp_agency=True)
    add_ad(connection, "B", "Python", is_temp_agency=False)
    add_ad(connection, "C", "Python", is_temp_agency=None)
    profile = Profile(
        areas=[Area(name="Technisch", keywords=["Python"])],
        filters=ProfileFilters(exclude_temp_agency=True),
    )

    bm25.rank_profile(connection, profile)

    assert [row[1] for row in stored_matches(connection)] == ["B", "C"]


def test_rank_profile_keeps_listed_countries_and_unknown(
    connection: duckdb.DuckDBPyConnection,
) -> None:
    add_ad(connection, "A", "Python", country="DEUTSCHLAND")
    add_ad(connection, "B", "Python", country="SCHWEIZ")
    add_ad(connection, "C", "Python", country=None)
    profile = Profile(
        areas=[Area(name="Technisch", keywords=["Python"])],
        filters=ProfileFilters(countries=["DEUTSCHLAND"]),
    )

    bm25.rank_profile(connection, profile)

    assert [row[1] for row in stored_matches(connection)] == ["A", "C"]

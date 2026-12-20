"""Tests for the BM25 keyword ranking."""

from collections.abc import Iterator

import duckdb
import pytest

from job_radar.retrieval import bm25


@pytest.fixture
def connection() -> Iterator[duckdb.DuckDBPyConnection]:
    connection = duckdb.connect()
    connection.execute(
        f"CREATE TABLE {bm25.CORPUS_TABLE} (source_id VARCHAR, retrieval_text VARCHAR)"
    )
    yield connection
    connection.close()


def add_ads(connection: duckdb.DuckDBPyConnection, ads: dict[str, str]) -> None:
    connection.executemany(
        f"INSERT INTO {bm25.CORPUS_TABLE} VALUES (?, ?)", list(ads.items())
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

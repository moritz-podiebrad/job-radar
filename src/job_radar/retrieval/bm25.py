"""Keyword ranking with BM25 via DuckDB full-text search."""

import duckdb

CORPUS_TABLE = "mart_job_corpus"
# Everything except letters separates words. Umlauts and ß count as letters, so
# "Großhandel" stays one word; the German stemmer normalises them itself.
WORD_SEPARATORS = "[^a-zäöüß]+"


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

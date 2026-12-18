# job-radar – Projektplan v1

Stand: 16.12.2026 · Status: Planung v1 abgeschlossen, Phase 2 offen

---

## 1. Ziel

- Öffentliches Python-Portfolio-Projekt mit Fokus **Data Engineering** und **RAG-artigem Retrieval**
- Täglich neue Stellen aus öffentlichen Quellen laden, aufbereiten, gegen ein persönliches Profil ranken und die Top-Treffer per E-Mail verschicken
- Lernfokus: Moritz soll Architektur, Pipeline und Retrieval im Interview erklären können

---

## 2. Entscheidungen

| Thema | Entscheidung | Begründung / Notiz |
|---|---|---|
| Sprache | Python | Data-Stack, BS4-Erfahrung, Retrieval-Libs |
| Repo | öffentlich auf GitHub, Name `job-radar` | Portfolio |
| Lizenz | Apache 2.0 | permissiv, mit Patentklausel |
| Stack | Dagster + dbt + DuckDB („Paket B“) | gefragte DE-Konzepte, lokal, kostenlos |
| dbt-Version | v1.x (`dbt-core` + `dbt-duckdb`) | erprobt, stabile Dagster-Integration; Migration auf v2 optional später |
| Orchestrierung | Dagster statt Airflow | bewusst gewählt; Konzepte (DAG, Retries, Backfills) übertragbar |
| Datenhaltung | lokal, DuckDB-Datei, nie im Repo | Datenschutz, Datenbankrecht |
| Laufort | Windows-Desktop | Befehle für PowerShell |
| Scheduling | Dagster-Daemon via `dagster dev`, manuell an/aus | optional Autostart über Windows-Aufgabenplanung |
| CI | GitHub Actions: Lint, Tests, `dbt build` auf Fixtures | kostenlos bei öffentlichem Repo |
| Quellen | Bundesagentur für Arbeit + Adzuna | Adzuna liefert nur gekürzte Beschreibungen → Zweitquelle |
| Suchbegriffe | Template, werden iterativ ausgearbeitet | |
| Profil | YAML | präzise, erlaubt harte Filter |
| Digest | E-Mail | SMTP mit App-Passwort |
| LLM-Begründungen | Phase 2 | v1 ohne API-Kosten |
| Kosten v1 | 0 € | |

---

## 3. Stack

| Schicht | Tool | Aufgabe |
|---|---|---|
| Umgebung | uv | Python-Version, venv, Dependencies |
| Ingestion | httpx, tenacity | API-Calls mit Retries |
| Validierung | pydantic, pydantic-settings | API-Schemas prüfen, Konfiguration aus `.env` |
| Speicher | DuckDB | analytische DB als Datei |
| Transformation | dbt-core + dbt-duckdb | SQL-Modelle Silver/Gold, Tests, Doku |
| Orchestrierung | Dagster + dagster-dbt | Assets, Lineage, Schedules, UI |
| Keyword-Retrieval | DuckDB FTS-Extension | BM25 mit deutschem Stemmer |
| Dense-Retrieval | sentence-transformers | lokale, multilinguale Embeddings |
| Vektorsuche | DuckDB Array-Funktionen | Cosine-Similarity in SQL |
| Digest | smtplib + Jinja2 | HTML-Mail mit Top-Treffern |
| Qualität | pytest, ruff, pre-commit | Tests, Lint/Format, Checks vor Commit |
| CI | GitHub Actions | automatische Prüfung bei jedem Push |

Python-Version: 3.12 (Kompatibilität in M0 prüfen).

---

## 4. Architektur

### 4.1 Datenfluss (Medallion)

```
BA-API          Adzuna-API
   │                │
raw_ba_jobs    raw_adzuna_jobs        ← Bronze (Python)
   │                │
stg_ba_jobs    stg_adzuna_jobs        ← Silver (dbt)
        \          /
      int_jobs_unified
             │
       int_jobs_dedup
             │
      int_job_lifecycle
             │
       mart_job_corpus                ← Gold (dbt)
             │
       job_embeddings                 ← Gold (Python)
             │
         job_matches                  ← Gold (Python)
             │
        email_digest                  ← Output
```

### 4.2 Assets

| Asset | Schicht | Technik | Inhalt |
|---|---|---|---|
| `raw_ba_jobs` | Bronze | Python | BA-Ergebnisse unverändert als JSON + `ingested_at` |
| `raw_ba_sightings` | Bronze | Python | eine Zeile pro Anzeige und Lauf (`source_id`, `seen_at`); Grundlage für Lifecycle und Watermark |
| `raw_adzuna_jobs` | Bronze | Python | Adzuna-Ergebnisse unverändert als JSON + `ingested_at` |
| `stg_ba_jobs` / `stg_adzuna_jobs` | Silver | dbt | Typen, gemeinsames Schema, personenbezogene Felder entfernt |
| `int_jobs_unified` | Silver | dbt | Union beider Quellen |
| `int_jobs_dedup` | Silver | dbt | Duplikate über Quellen (normalisierter Titel + Firma + Ort) |
| `int_job_lifecycle` | Silver | dbt | `first_seen`, `last_seen`, `is_active` aus den Sichtungen |
| `mart_job_corpus` | Gold | dbt | aktive Anzeigen + Retrieval-Text |
| `job_embeddings` | Gold | Python | Embeddings nur für neue/geänderte Anzeigen |
| `job_matches` | Gold | Python | Hybrid-Ranking gegen Profil |
| `email_digest` | Output | Python | Top-N neue Treffer per Mail, Versand protokolliert |

### 4.3 Inkrementelle Logik & Idempotenz

- **Watermark:** Ingestion sucht ab dem letzten abgeschlossenen Lauf (`max(seen_at)`), mindestens aber `min_lookback_days` zurück → keine Lücken, wenn der PC aus war; aktive Anzeigen werden in jedem Lauf gesehen
- **Schlüssel:** `source` + `source_id`; erneutes Laden erzeugt keine Duplikate
- **Content-Hash:** Embeddings werden nur bei neuem oder geändertem Hash berechnet
- **Digest-Log:** bereits gemeldete Treffer werden nicht erneut verschickt
- **DuckDB-Einschränkung:** nur ein schreibender Prozess gleichzeitig → Dagster-Runs seriell ausführen (In-Process-Executor oder Concurrency-Limit)

### 4.4 Datenqualität

- pydantic-Validierung bei der Ingestion
- dbt-Tests: `unique` / `not_null` auf Schlüsseln, `accepted_values`, Source-Freshness
- dbt-Tests erscheinen in Dagster als Asset-Checks
- Volumen-Check: Warnung bei 0 neuen Anzeigen

### 4.5 Retrieval v1

- **Query:** Profil-YAML wird zu Query-Text
- **Keyword:** BM25 über DuckDB FTS, deutscher Stemmer
- **Dense:** multilinguales sentence-transformers-Modell, Cosine-Similarity in DuckDB
- **Fusion:** Reciprocal Rank Fusion aus beiden Rankings
- **Filter:** `must_have`, `no_go` aus dem Profil
- **Hinweis:** Adzuna-Anzeigen haben nur Auszüge → schwächeres Dense-Signal

---

## 5. Repo-Struktur

```
job-radar/
├── pyproject.toml
├── README.md
├── LICENSE                    # Apache 2.0
├── CLAUDE.md
├── .env.example
├── .gitignore
├── .pre-commit-config.yaml
├── .github/workflows/ci.yml
├── src/job_radar/
│   ├── definitions.py         # Dagster-Einstieg
│   ├── resources.py           # DuckDB, API-Clients, SMTP
│   ├── config.py              # pydantic-settings
│   ├── ingestion/
│   │   ├── ba.py
│   │   ├── adzuna.py
│   │   ├── schemas.py         # pydantic-Modelle
│   │   ├── bronze.py          # Bronze-Tabellen in DuckDB
│   │   ├── watermark.py       # Suchfenster für inkrementelle Läufe
│   │   └── pipeline.py        # Ablauf eines Ingestion-Laufs
│   ├── retrieval/
│   │   ├── bm25.py
│   │   ├── embeddings.py
│   │   └── fusion.py
│   └── digest/
│       ├── email.py
│       └── templates/
├── dbt/
│   ├── dbt_project.yml
│   ├── profiles.yml
│   ├── models/staging/
│   ├── models/intermediate/
│   ├── models/marts/
│   └── tests/
├── config/params.yaml         # Tuning-Parameter (Top-N, RRF-k, Modell)
├── config/search.example.yaml # Suchbegriffe-Vorlage
├── profiles/example.yaml      # fiktives Beispielprofil
├── data/                      # ignoriert
├── tests/
│   ├── fixtures/              # Beispiel-API-Antworten
│   ├── unit/
│   └── integration/
└── docs/
    ├── architecture.md
    └── decisions/             # Entscheidungsprotokolle
```

---

## 6. Konfiguration & Secrets

`.env` (nie im Repo, Vorlage in `.env.example`):

```
ADZUNA_APP_ID=
ADZUNA_APP_KEY=
SMTP_HOST=
SMTP_PORT=
SMTP_USER=
SMTP_PASSWORD=
DIGEST_TO=
DUCKDB_PATH=data/job_radar.duckdb
```

`.gitignore` u. a.: `.env`, `data/`, `config/search.yaml`, `profiles/*.yaml` außer `example.yaml`

---

## 7. Templates

**Suchkonfiguration** (`config/search.yaml`):

```yaml
sources: [ba, adzuna]
keywords: [Data Engineer, Data Scientist]
location: Beispielstadt
radius_km: 50
remote: true
```

**Profil** (`profiles/<name>.yaml`):

```yaml
skills: [Python, SQL, Excel, Statistik]
interests: [Datenanalyse, Data Engineering]
must_have: [Festanstellung]
no_go: [Zeitarbeit, Vertrieb]
```

---

## 8. Rechtliches & Compliance

- Nur öffentliche APIs, moderate Request-Rate, keine technischen Sperren umgehen
- Keine gescrapten Daten im Repo
- Personenbezogene Felder (Ansprechpartner, Kontakt-Mails) werden im Silver-Layer verworfen
- Adzuna: Call-Limits pro Key einhalten; Attribution nur bei Veröffentlichung von Daten nötig
- Keine Rechtsberatung

---

## 9. Meilensteine

| # | Meilenstein | Ergebnis |
|---|---|---|
| M0 | Repo-Setup | uv, Struktur, ruff, pytest, pre-commit, CI, LICENSE, CLAUDE.md, README-Gerüst |
| M1 | BA-Ingestion | `raw_ba_jobs`, `raw_ba_sightings` + Tests mit Fixtures |
| M2 | dbt Silver/Gold (BA) | Staging, Lifecycle, Corpus, dbt-Tests |
| M3 | Adzuna + Dedup | `raw_adzuna_jobs`, Union, Dedup über Quellen |
| M4 | Datenqualität | Asset-Checks, Freshness, Volumen-Check |
| M5 | Retrieval | BM25, Embeddings, Fusion, Filter |
| M6 | Digest + Schedule | E-Mail-Versand, Digest-Log, täglicher Schedule |
| M7 | Doku & Release v1 | README mit Architekturdiagramm, Entscheidungsprotokolle |

**Arbeitsweise:** kleine Schritte, jeder Meilenstein wird erklärt, Moritz reviewt die Diffs.

---

## 10. Phase 2 (offen)

- Embedding-Modelle per Eval-Set vergleichen (Precision@k, nDCG)
- Reranker (Cross-Encoder)
- LLM-Begründungen (API / lokal / weglassen)
- Feedback & Labeling der Treffer
- Aufbewahrungsdauer alter Anzeigen
- Optional: Migration auf dbt v2

---

## 11. Vor M0 prüfen

- BA-API: Felder, Datumsfilter, Detail-Endpunkt für Volltexte
- Adzuna: Länge der Beschreibungen, aktuelle Call-Limits
- Mail-Account mit SMTP-Zugang / App-Passwort
- Kompatible Versionen von Dagster, dagster-dbt, dbt-core und dbt-duckdb unter Python 3.12 / Windows

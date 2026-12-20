# job-radar – Projektplan v1

Stand: 20.12.2026 · Status: Planung v1 abgeschlossen, Phase 2 offen

---

## 1. Ziel

- Öffentliches Python-Portfolio-Projekt mit Fokus **Data Engineering** und **RAG-artigem Retrieval**
- Täglich neue Stellen aus öffentlichen Quellen laden, aufbereiten, gegen ein persönliches Profil ranken und die Top-Treffer je Bereich per E-Mail verschicken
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
| Priorität | Nutzen für die eigene Bewerbung vor Portfolio-Wirkung | Schritte, die nur fürs Portfolio zählen, werden verschoben oder gestrichen (19.12.2026) |
| Scheduling | Windows-Aufgabenplanung startet täglich einen Dagster-Lauf | holt verpasste Läufe nach, wenn der PC aus war; kein dauerhaft offenes Terminal (geändert 19.12.2026) |
| CI | GitHub Actions: Lint, Tests; `dbt build` auf Fixtures ab M4 | kostenlos bei öffentlichem Repo |
| Quellen | Bundesagentur für Arbeit; Adzuna nur bei Bedarf | Adzuna nur, wenn nach 1–2 Wochen Nutzung relevante Stellen fehlen; liefert ohnehin nur gekürzte Beschreibungen |
| Suchbegriffe | werden iterativ ausgearbeitet; bundesweite Suche seit M1b | erster bundesweiter Lauf 19./20.12.2026: 1.796 Anzeigen bei 9 Keywords im 30-Tage-Fenster, ~32 min; tägliche Läufe holen nur neue oder geänderte Details |
| Profil | YAML (`profiles/profile.yaml`); Bereiche als selbst definierte Keyword-Gruppen, dazu Filterschalter | Ranking und Gruppierung werden vollständig über die Keywords gesteuert, Überschneidungen zwischen Bereichen sind gewollt (19.12.2026). Harte Filter als ausdrückliche Schalter statt Wortlisten; DACH-Anzeigen bleiben (20.12.2026) |
| Digest | täglich eine E-Mail mit den Top-N aktiven Anzeigen je Bereich | auch wenn sich Treffer über Tage wiederholen; neue Anzeigen werden markiert (19.12.2026). SMTP mit App-Passwort |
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

`int_jobs_unified` und `int_jobs_dedup` entstehen erst mit Adzuna (M3, nur bei Bedarf). Bis dahin baut `int_job_lifecycle` direkt auf `stg_ba_jobs` auf.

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
| `mart_job_corpus` | Gold | dbt | aktive Anzeigen + Retrieval-Text + `content_hash` |
| `job_embeddings` | Gold | Python | Embeddings der aktiven Anzeigen (v1: jeder Lauf komplett, später nur neue/geänderte) |
| `job_matches` | Gold | Python | Ranking je Bereich des Profils: BM25 (M5a), dann hybrid mit Embeddings (M5b). Eine Zeile je Bereich und Treffer (`area`, `source`, `source_id`, `score`, `rank`); die ganze Rangliste, damit M6 Dubletten überspringen kann. Wird bei jedem Lauf komplett neu berechnet |
| `email_digest` | Output | Python | täglich Top-N aktive Anzeigen je Bereich; neue Anzeigen markiert (`first_seen`) |

### 4.3 Inkrementelle Logik & Idempotenz

- **Watermark:** Ingestion sucht ab dem letzten abgeschlossenen Lauf (`max(seen_at)`), mindestens aber `min_lookback_days` zurück → keine Lücken, wenn der PC aus war; aktive Anzeigen werden in jedem Lauf gesehen
- **Schlüssel:** `source` + `source_id`; erneutes Laden erzeugt keine Duplikate
- **Content-Hash:** wird in `mart_job_corpus` berechnet. v1 berechnet die Embeddings bei jedem Lauf komplett neu (bei ~2.000 Anzeigen voraussichtlich wenige Minuten); nur noch neue oder geänderte Hashes, sobald ein voller Lauf zu lange dauert
- **Digest:** zeigt bewusst auch bereits gemeldete Treffer erneut (entschieden 19.12.2026), filtert also nicht nach früheren Mails. Ob der Versand trotzdem protokolliert wird, wird in M6 entschieden
- **DuckDB-Einschränkung:** nur ein schreibender Prozess gleichzeitig → Dagster-Runs seriell ausführen (In-Process-Executor oder Concurrency-Limit)

### 4.4 Datenqualität

- pydantic-Validierung bei der Ingestion
- dbt-Tests: `unique` / `not_null` auf Schlüsseln, `accepted_values`, Source-Freshness
- dbt-Tests erscheinen in Dagster als Asset-Checks
- Volumen-Check: Warnung bei 0 neuen Anzeigen
- Vollständigkeit (M1b): Warnung, wenn eine Suche weniger Anzeigen liefert, als die BA meldet (`maxErgebnisse`); fehlende Anzeigen würden sonst fälschlich als inaktiv gelten

### 4.5 Retrieval v1

- **Query:** Jeder Bereich des Profils wird aus seinen Keywords zu einem eigenen Query-Text; das Ranking läuft je Bereich. Eine Anzeige darf in mehreren Bereichen auftauchen
- **Bereiche vs. Suche:** Die Bereiche steuern nur Ranking und Gruppierung. Welche Anzeigen überhaupt geladen werden, bestimmen weiter die Suchbegriffe in `config/search.yaml`
- **Keyword (M5a):** BM25 über DuckDB FTS, deutscher Stemmer
- **Dense (M5b):** multilinguales sentence-transformers-Modell, Cosine-Similarity in DuckDB
- **Fusion (M5b):** Reciprocal Rank Fusion aus beiden Rankings
- **Filter (seit M5a, 20.12.2026):** ausdrückliche Schalter im Profil, für alle Bereiche gleich: `exclude_temp_agency` und `countries`. Hart nur auf strukturierten Feldern; fehlende Angaben schließen nicht aus. Wortlisten (`must_have`, `no_go`) entfallen in v1; nachrüsten als weiche Abwertung, falls Ergebnisse es zeigen
- **Index:** DuckDB FTS über `retrieval_text` mit deutschem Stemmer, ohne Stoppwörter; Umlaute und ß zählen als Buchstaben. Der Index wird vor jedem Ranking neu gebaut, weil dbt den Corpus ersetzt. Zusammengesetzte Wörter werden nicht zerlegt (Labor findet Laborsoftware nicht)
- **Seniorität:** kein Filter und kein Faktor; die Mail zeigt einen Hinweis „Senior“/„Junior“ (M6, entschieden 20.12.2026)
- **Grenze von BM25:** findet nur Wörter, die in Anzeigen stehen. Rollenbilder wie „Schnittstelle“ brauchen in M5a konkrete Begriffe (z. B. LIMS, GxP); ab M5b helfen Embeddings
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
DUCKDB_PATH=C:/path/to/job-radar/data/job_radar.duckdb
```

`DUCKDB_PATH` ist absolut (seit M2, 19.12.2026): Dagster startet dbt im Ordner `dbt/`, ein relativer Pfad zeigte dann auf `dbt/data/…`.

`.gitignore` u. a.: `.env`, `data/`, `config/search.yaml`, `profiles/*.yaml` außer `example.yaml`

---

## 7. Templates

**Suchkonfiguration** (`config/search.yaml`):

```yaml
sources: [ba, adzuna]
keywords: [Data Engineer, Data Scientist]
# Optional, nur zusammen: Umkreissuche statt bundesweit
# location: Beispielstadt
# radius_km: 50
```

Seit M1b sind `location` und `radius_km` optional, aber nur gemeinsam: Ohne sie sucht die BA bundesweit, `distance_km` bleibt dann leer. `remote` entfällt, weil die bundesweite Suche Remote-Stellen schon enthält. „Bundesweit“ umfasst bei der BA auch Anzeigen aus Österreich und der Schweiz (erster Lauf: 71 bzw. 15 von 1.796).

**Profil** (`profiles/profile.yaml`, Vorlage `profiles/example.yaml`, seit M5a):

```yaml
# yaml-language-server: $schema=profile.schema.json
areas:
  - name: Technisch
    keywords: [Data Engineering, Python, SQL, ETL]
  - name: Schnittstelle
    keywords: [LIMS, Laborinformatik, GxP, Python]
filters:
  exclude_temp_agency: true
  countries: [DEUTSCHLAND, OESTERREICH, SCHWEIZ]
```

Jeder Bereich ist eine selbst definierte Keyword-Gruppe; dasselbe Keyword darf in mehreren Bereichen stehen. `skills` und `interests` entfallen, weil die Bereiche das Ranking vollständig steuern (19.12.2026). VS Code prüft Profile gegen `profiles/profile.schema.json`, das aus dem pydantic-Modell erzeugt wird; ein Test hält beide gleich.

---

## 8. Rechtliches & Compliance

- Nur öffentliche APIs, moderate Request-Rate, keine technischen Sperren umgehen
- Keine gescrapten Daten im Repo
- Personenbezogene Felder (Ansprechpartner, Kontakt-Mails) werden im Silver-Layer verworfen
- Kontaktdaten im Beschreibungstext bleiben bewusst erhalten (entschieden am 19.12.2026): Sie sind der Nutzen beim Bewerben, die Daten bleiben lokal, der Digest geht nur an den Nutzer selbst. Maskieren, sobald Daten das Gerät verlassen (LLM-API in Phase 2, gehostete Demo, Weitergabe der DB)
- Adzuna: Call-Limits pro Key einhalten; Attribution nur bei Veröffentlichung von Daten nötig
- Keine Rechtsberatung

---

## 9. Meilensteine

**Reihenfolge** (zuletzt geändert am 19.12.2026): M0 → M1 → M2 → **M1b → M5a → M6** → M5b → M3 (nur bei Bedarf) → M4 → M7. Zuerst entsteht eine durchgehende Grundversion mit bundesweiten BA-Daten (Ranking und Mail), danach das semantische Ranking. Adzuna kommt nur, wenn nach 1–2 Wochen Nutzung relevante Stellen fehlen. Die Nummern bleiben, damit bestehende Verweise stimmen.

| # | Meilenstein | Ergebnis |
|---|---|---|
| M0 | Repo-Setup | uv, Struktur, ruff, pytest, pre-commit, CI, LICENSE, CLAUDE.md, README-Gerüst |
| M1 | BA-Ingestion | `raw_ba_jobs`, `raw_ba_sightings` + Tests mit Fixtures |
| M2 | dbt Silver/Gold (BA) | Staging, Sichtungen, Lifecycle, Corpus mit `content_hash`, schlanke dbt-Tests, Dagster-Anbindung |
| M1b | Bundesweite BA-Suche | Ort optional (ohne `wo`/`umkreis`), `remote` entfällt; Warnung, wenn weniger Anzeigen ankommen als `maxErgebnisse`; erster bundesweiter Lauf. Zwischenspeichern beim langen ersten Lauf verworfen (20.12.2026): Das Risiko betrifft nur den ersten Lauf und große Keyword-Erweiterungen; bei Abbruch neu starten |
| M5a | Ranking v1 | Profil mit Bereichen laden (`profiles/example.yaml` anpassen), Query-Text je Bereich, BM25 über DuckDB FTS, Filter nach Abschnitt 4.5; entscheiden, ob Anzeigen aus Österreich und der Schweiz bleiben oder über das Feld `land` herausgefiltert werden |
| M6 | Digest + Schedule | HTML-Mail (Jinja2, SMTP): Top-N je Bereich (Wert festlegen, z. B. 5), neue Anzeigen markiert, Link zur BA-Stellenseite; Anzeigen mit gleichem `content_hash` nur einmal zeigen (erster Lauf: 1.704 Texte bei 1.790 Anzeigen, meist dieselbe Stelle für mehrere Standorte); optional Abschnitt „Top-N im Umkreis von [Ort]“ (Koordinaten `breite`/`laenge` aus Bronze in `stg_ba_jobs`, Bezugsort als Koordinaten in YAML, Entfernung per Haversine, bei mehreren Standorten der nächste; nötig, weil `distance_km` bei bundesweiter Suche leer bleibt); Hinweis „Senior“/„Junior“ neben dem Titel; Dagster-Job + Windows-Aufgabenplanung → **erste funktionierende Grundversion** |
| M5b | Ranking v2 | sentence-transformers (torch-Entscheidung), Embeddings (v1 jeder Lauf komplett), Reciprocal Rank Fusion |
| M3 | Adzuna + Dedup (nur bei Bedarf) | `raw_adzuna_jobs`, Union, Dedup über Quellen; Lifecycle und Corpus auf `int_jobs_dedup` umhängen. Befund vom 20.12.2026: Großchemie veröffentlicht kaum bei der BA (BASF 91 Anzeigen in 30 Tagen, davon 6 mit „Data“; Evonik, Wacker 0) – prüfen, ob Adzuna diese Lücke schließt |
| M4 | Datenqualität (schlank) | Volumen-Check, `dbt build` in der CI auf Fixtures (aus M2 verschoben); Freshness optional |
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

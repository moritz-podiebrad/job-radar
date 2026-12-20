# CLAUDE.md – job-radar

Kontext für Claude Code. Der vollständige Projektplan steht in `docs/plan.md` und ist maßgeblich. Weicht eine Aufgabe davon ab: erst nachfragen.

## Projekt

Lokale Data-Engineering-Pipeline: lädt täglich Stellenanzeigen (Bundesagentur für Arbeit, Adzuna), bereitet sie über Bronze/Silver/Gold auf, rankt sie per Hybrid-Retrieval (BM25 + Embeddings) gegen ein YAML-Profil und verschickt die Top-Treffer per E-Mail. Öffentliches Portfolio-Projekt.

## Zusammenarbeit mit Moritz

- Lernprojekt: Moritz muss jede Komponente im Interview erklären können.
- Standardmodus: Tutor. Moritz setzt selbst um, Claude erklärt, gibt Anleitungen und prüft. Dateien nur nach ausdrücklicher Aufforderung ändern.
- Kleine Schritte. Vor jeder Änderung das Warum einer Entscheidung kurz vor dem Wie erläutern.
- Code direkt beim Zeigen erklären, kurz.
- Bei gleichwertigen Alternativen (Architektur, Tools, Umsetzung): Optionen mit Trade-offs zeigen, Moritz entscheidet.
- Pragmatische, einfache Lösungen bevorzugen (eine Funktion vor einer Klassenhierarchie).
- Nur das ändern, worum es in der Aufgabe geht. Keine ungefragten Refactorings oder Zusatzfeatures.
- Unsicherheit offen sagen, nichts erfinden. APIs, Paketversionen und Parameter im Zweifel nachschlagen.
- Kommunikation auf Deutsch, direkt und knapp, gern Tabellen und Bullet Points.
- Programmier- und Tooling-Konzepte gründlich und einfach erklären, mit Analogien; Fachbegriffe beim ersten Auftreten definieren.

## Umgebung

- Windows, PowerShell. Keine Unix-Befehle (`ls`, `grep`, `rm`, `which` …), sondern PowerShell-Äquivalente (`Get-ChildItem`, `Select-String`, `Remove-Item`, `Get-Command` …).
- Python 3.12, verwaltet über **uv**. Nie `pip` direkt aufrufen.
  - Paket hinzufügen: `uv add <paket>` bzw. `uv add --dev <paket>`
  - Ausführen: `uv run <befehl>`
  - Umgebung herstellen: `uv sync`
- `uv.lock` wird committet.
- Pfade: Befehle aus dem Projekt-Root starten. `DUCKDB_PATH` in `.env` ist absolut, weil Dagster dbt im Ordner `dbt/` startet; ein relativer Pfad zeigte dann auf `dbt/data/…`.

## Stack

| Aufgabe | Tool |
|---|---|
| Orchestrierung | Dagster + dagster-dbt |
| Transformation | dbt-core 1.x + dbt-duckdb |
| Speicher | DuckDB (Datei unter `data/`) |
| Ingestion | httpx, tenacity, pydantic |
| Konfiguration | pydantic-settings, `.env` |
| Retrieval | DuckDB FTS (BM25), sentence-transformers, Reciprocal Rank Fusion |
| Digest | Jinja2 + smtplib |
| Qualität | ruff, pytest, pre-commit, GitHub Actions |

## Architektur-Regeln

- Schichten: `raw_*` (Bronze, Python) → `stg_*` / `int_*` (Silver, dbt) → `mart_*` (Gold, dbt) → Embeddings/Matches (Python).
- Bronze speichert API-Antworten unverändert plus `ingested_at`.
- Idempotenz: Schlüssel `source` + `source_id`. `content_hash` wird in `mart_job_corpus` berechnet; Embeddings werden zunächst bei jedem Lauf komplett neu berechnet und erst inkrementell (nur bei geändertem Hash), sobald ein voller Lauf zu lange dauert.
- Ingestion lädt inkrementell ab dem letzten erfolgreichen Lauf.
- DuckDB erlaubt nur einen schreibenden Prozess: Dagster-Runs seriell ausführen.
- Personenbezogene Felder (Ansprechpartner, Kontakt-Mails, Telefonnummern) werden spätestens in `stg_*` verworfen. Kontaktdaten im Beschreibungstext bleiben bewusst erhalten: Sie werden zum Bewerben gebraucht und verlassen den Rechner nicht. Maskieren, sobald Daten das Gerät verlassen (z. B. LLM-API in Phase 2, gehostete Demo).
- Bronze: eine Zeile pro Anzeigen-Version, Schlüssel `(source_id, changed_at)`; Silver wählt die neueste Version je `source` + `source_id`.
- Sichtungen: `raw_ba_sightings` hat eine Zeile pro Anzeige und Lauf (`source_id`, `seen_at`), auch für unveränderte Anzeigen. Sie bestimmen `last_seen`/`is_active` in Silver und das Watermark (`max(seen_at)`); jeder Lauf sucht mindestens `min_lookback_days` zurück.

## Daten & Secrets

- Nie committen: `.env`, `data/`, `config/search.yaml`, echte Profile unter `profiles/` (nur `example.yaml` gehört ins Repo).
- Test-Fixtures sind gekürzte, anonymisierte API-Antworten.
- Tests und CI machen keine echten API-Calls.
- APIs respektvoll nutzen: moderate Rate, Retries mit Backoff, keine technischen Sperren umgehen.

## Konventionen

- Sprache für Code, Kommentare, Commit-Messages und README: Englisch.
- Commit-Messages nach Conventional Commits: `feat:`, `fix:`, `docs:`, `chore:`, `test:`, `refactor:`.
- dbt: Präfixe `stg_`, `int_`, `mart_`. Sources in `sources.yml`, Tests und Doku in `schema.yml`.
- Zeilenenden: `.gitattributes` mit `* text=auto eol=lf`.

## Coding-Stil

- PEP 8, durchgesetzt über ruff (Lint + Format). Type Hints für alle Funktionssignaturen. Google-Style-Docstrings für alle öffentlichen Funktionen (ruff-pydocstyle mit `convention = "google"`).
- Kommentare knapp und präzise: das Warum, nicht das Was.
- Keine Magic Numbers: benannte Konstante im Modul oder Parameter in `config/params.yaml` (z. B. Top-N, RRF-k, Embedding-Modell, Batch-Größen). Secrets gehören in `.env`, nie in `params.yaml`.
- Random Seeds, falls Zufall im Spiel ist (z. B. Eval-Splits in Phase 2), immer aus `config/params.yaml`.
- Wiederverwendbarer Code gehört nach `src/job_radar/`. Notebooks dienen nur der Exploration und setzen ausschließlich Funktionen aus `src/` zusammen.
- Stepdown Rule: höchst aggregierte Funktion zuerst, direkt gefolgt von den aufgerufenen Teilfunktionen.
- Prüfungen: Logik in pytest-Tests, Datenprüfungen als pydantic-Validierung, dbt-Tests oder Dagster-Asset-Checks. Kein `assert` im Produktionscode.

## Befehle

| Zweck | Befehl |
|---|---|
| Umgebung herstellen | `uv sync` |
| Git-Hooks installieren (einmal pro Klon) | `uv run pre-commit install` |
| Alle Hooks manuell ausführen | `uv run pre-commit run --all-files` |
| Tests | `uv run pytest` |
| Lint / Format | `uv run ruff check .` / `uv run ruff format .` |
| Dagster-UI + Daemon (ab M1) | `uv run dagster dev` |
| dbt (ab M2; dbt liest `.env` nicht selbst) | `uv run --env-file .env dbt build --project-dir dbt --profiles-dir dbt` |
| dbt-Manifest neu erzeugen (nach dbt-Änderungen vor `pytest`; `dagster dev` macht das selbst) | `uv run --env-file .env dbt parse --project-dir dbt --profiles-dir dbt` |
| Profil-Schema neu erzeugen (nach Änderungen am Profil-Modell; ein Test prüft den Gleichstand) | `uv run python -c "import json, pathlib; from job_radar.config import Profile; pathlib.Path('profiles/profile.schema.json').write_text(json.dumps(Profile.model_json_schema(), indent=2) + '\n', encoding='utf-8', newline='\n')"` |

## Stand

- Abgeschlossen: **M0 – Repo-Setup** (17.12.2026), **M1 – BA-Ingestion** (18.12.2026), **M2 – dbt Silver/Gold (BA)** (19.12.2026), **M1b – Bundesweite BA-Suche** (20.12.2026), **M5a – Ranking v1** (20.12.2026)
- Aktueller Meilenstein: **M6 – Digest + Schedule** (siehe `docs/plan.md`, Abschnitt 9).
- Reihenfolge danach: M5b → M3 (nur bei Bedarf) → M4 → M7 (Stand 19.12.2026: erst eine durchgehende Grundversion mit bundesweiten BA-Daten und erster Mail, dann semantisches Ranking).
- Nach Abschluss eines Meilensteins diesen Abschnitt und die Roadmap in `README.md` aktualisieren.

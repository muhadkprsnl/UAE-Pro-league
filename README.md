# UAE Football Data Pipeline

An end-to-end pipeline that ingests two UAE Pro League (2025/2026) data
sources — a player roster export (`Players.xlsx`) and a match-event stats
export (`stats.xlsx`) — cleans and integrates them, loads them into a DuckDB
database, and produces a player-category analysis notebook.

## 1. Architecture

```
source_files/                <- the two original files as delivered (Players.xlsx, stats.xlsx)
data/raw/                    <- staged copies of the two source files + ingest manifest
        Players.xlsx, stats.xlsx, ingest_manifest.json
data/processed/               <- cleaned, integrated tables (parquet) + transform log
src/
  config.py                   <- paths, constants, team/position name maps
  ingest.py                   <- Step 1: ingestion
  transform.py                <- Step 2: clean, dedupe, match, integrate
  schema.sql                  <- Step 3: data model DDL
  load.py                     <- Step 4: create DB + load tables
notebooks/
  build_notebook.py           <- generates + executes analysis.ipynb
  analysis.ipynb               <- Step 5: analytical output (already executed)
db/uae_football.duckdb        <- the delivered database file
run_pipeline.py                <- single entrypoint: ingest -> transform -> load
```

The pipeline is a plain sequential script pipeline (no orchestration
framework) — appropriate for the scope of two files and a one-off run.
Each stage writes its own artifact (`data/raw`, `data/processed`, the
DuckDB file) so any stage can be re-run and inspected independently.

## 2. How to run it

```bash
pip install -r requirements.txt

# 0) place the two source files where the pipeline expects them
#    (already done in this delivered copy — source_files/Players.xlsx, source_files/stats.xlsx)
mkdir -p source_files
cp /path/to/Players.xlsx /path/to/stats.xlsx source_files/

# 1) run the full pipeline: ingest -> transform -> load
python run_pipeline.py

# 2) (optional) run tests against the freshly-loaded database
pytest -v

# 3) (re)generate the analysis notebook against the freshly-loaded database
cd notebooks && python build_notebook.py
```

`run_pipeline.py` is idempotent: rerunning it re-stages the source files,
recomputes every transformed table, and drops/recreates all database tables
before reloading — so the whole thing is reproducible from a clean checkout.

**On "programmatic ingestion":** the two files were shared directly for this
assessment rather than exposed behind a stable URL or API. `ingest.py`
treats `source_files/` (configured via `SOURCE_DIR` in `config.py`) as that
source and copies + hashes + logs the files into `data/raw/` rather than
anyone opening/editing them by hand. If the files were instead hosted at a
URL, only `_fetch_one()` in `ingest.py` would need to change (an HTTP
download instead of a local copy) — nothing downstream would need to change.

## 2a. Testing

A small pytest test suite validates the pipeline's ingestion, transformation,
schema, and data quality without modifying the production database or source
files. Tests use read-only mode (`duckdb.connect(path, read_only=True)`) to
ensure the database is never mutated by test code.

**Run all tests:**
```bash
pytest -v
```

**Test coverage:**
- **Ingestion**: source file existence, readability, required columns
- **Transformation**: roster deduplication counts, population reconciliation
- **Database structure**: table/column existence
- **Primary keys**: no duplicate values in key columns (note: `player_id` is
  a generated surrogate key, not the raw source `player_id`)
- **Player-match grain**: one row per `(match_id, player_id)` combination
  in `player_match_stats`
- **Referential integrity**: no orphan foreign keys
- **Matching reconciliation**: stats identities (456), matched (314),
  unmatched (142), match rate (68.9%), derived directly from the database
- **Data quality**: non-negative stat values, required fields not unexpectedly
  NULL (legitimately nullable fields like `team_id` and `match_score` are
  excluded)

**Test design:** Tests assert data invariants (e.g. "no duplicate primary
keys", "matched + unmatched = stats total") and key expected counts rather
than testing implementation details. A full `python run_pipeline.py` re-run
followed by `pytest -v` confirms end-to-end stability.

## 3. Data model

DuckDB, chosen over SQLite for native analytical SQL and simple
pandas/parquet interop, while still shipping as one portable file.

| Table | Grain | Purpose |
|---|---|---|
| `teams` | one row per club | canonical club list, bridging the two sources' different naming |
| `competitions` | one row per competition/season | static single row (see assumptions) |
| `players` | one row per distinct player identity | integrated player master, combining roster attributes (category, height/weight) with match-event attributes (nationality, DOB) where matched |
| `matches` | one row per match | match date + the two participating teams |
| `player_match_stats` | one row per (match, player) | **analysis fact table** — common stat types pivoted into named columns (minutes, goals, assists, passes, tackles, cards, etc.) |
| `player_match_stats_long` | one row per (match, player, stat_type) | raw long/EAV form of every stat, kept for completeness/audit against the original export |

`player_id` is a **generated surrogate key**, not the raw id from either
source — see assumptions below for why.

### ER diagram

Generated directly from the live database's own constraint catalog
(`duckdb_constraints()`), not hand-drawn from memory. `player_match_stats`
shows 8 of its 22 stat columns for readability — the full column list is in
`src/schema.sql`. Note that `competitions` has no foreign-key relationship
to any other table (verified: no FK references it, and it references
nothing) — it is intentionally isolated, not omitted by mistake.

```mermaid
erDiagram
  TEAMS ||--o{ PLAYERS : "team_id (nullable)"
  TEAMS ||--o{ MATCHES : "team_a_id"
  TEAMS ||--o{ MATCHES : "team_b_id"
  PLAYERS ||--o{ PLAYER_MATCH_STATS : "player_id"
  MATCHES ||--o{ PLAYER_MATCH_STATS : "match_id"
  PLAYERS ||--o{ PLAYER_MATCH_STATS_LONG : "player_id"
  MATCHES ||--o{ PLAYER_MATCH_STATS_LONG : "match_id"

  TEAMS {
    int team_id PK
    varchar team_name
    varchar source_stats_team_id
    varchar roster_team_name
  }
  COMPETITIONS {
    int competition_id PK
    varchar competition_name
    varchar season
  }
  PLAYERS {
    int player_id PK
    varchar player_name
    varchar player_category
    double weight
    double height
    varchar position
    varchar season
    int team_id FK
    varchar source_stats_player_id
    varchar nationality
    date date_of_birth
    double match_score
  }
  MATCHES {
    varchar match_id PK
    date match_date
    int team_a_id FK
    int team_b_id FK
  }
  PLAYER_MATCH_STATS {
    varchar match_id PK, FK
    int player_id PK, FK
    int minsPlayed
    int goals
    int goalAssist
    int totalScoringAtt
    int totalPass
    int totalTackle
    int yellowCard
    int redCard
  }
  PLAYER_MATCH_STATS_LONG {
    varchar match_id FK
    int player_id FK
    varchar stats_player_id
    varchar stat_type
    int stat_value
  }
```

**Note on `player_match_stats_long`:** this table has no `PRIMARY KEY`
constraint in `schema.sql` (verified against the live database's
constraint catalog — only `NOT NULL` and the two `FOREIGN KEY`s are
defined). Its intended grain, `(match_id, player_id, stat_type)`, holds
empirically — 42,073 rows, 42,073 distinct triples — but is not
database-enforced. A production version should add an explicit composite
primary key here for integrity, not just convention.

## 4. Data Population & Matching Coverage

The pipeline integrates two source populations that only **partially
overlap**. Several counts below look like they should share a denominator
(they don't) — this section makes each one's definition explicit.

| Population | Count | Definition |
|---|---|---|
| Raw roster rows | 1,011 | Rows received from `Players.xlsx` |
| Deduplicated roster players | 1,010 | Roster records after removing the exact duplicate row |
| Stats player identities | 456 | Distinct player identities in `stats.xlsx` |
| Stats player/team combinations | 474 | Distinct (player, team) pairs in `stats.xlsx` — 18 more than the 456 identity count, i.e. 18 identities appear under more than one team (see Section 5) |
| Matched stats identities | 314 | Stats identities confidently linked to a roster player |
| Unmatched stats identities | 142 | Stats identities that could not be confidently linked |
| Roster-only players | 696 | Roster players with no matched stats identity |
| Final player master (`players` table) | 1,152 | 1,010 roster players + 142 stats-only identities |

**These figures represent different source populations. The 68.9% matching
rate uses the 456 distinct stats identities as its denominator, not the
1,152 records in the final `players` table.**

How the numbers reconcile:
- `314 matched + 696 roster-only = 1,010` (all deduplicated roster players)
- `314 matched + 142 unmatched = 456` (all distinct stats identities)
- `1,010 roster players + 142 stats-only identities = 1,152` (the final union)

The 314 matched players are **not double-counted** in the 1,152 total — a
matched player is a single row in `players`, enriched with fields from both
sources; only the 142 unmatched stats identities are appended as additional
rows, since they have no corresponding roster row to attach to.

**`player_category` is roster-derived**, so its presence/absence follows
the roster boundary, not the final-table boundary: all 1,010 roster-sourced
rows have a `player_category` (Local/Foreign/Resident); the 142 stats-only
rows do not, because they were never part of the roster source in the first
place — not because of a data-quality gap. The 1,152 figure should not be
read as implying that all 1,152 players were expected to appear in the
match-statistics source; roster players who never featured in a recorded
match (the 696) are an entirely normal outcome, not a matching failure.

## 5. Key assumptions & data-quality decisions

- **The two sources do not share a reliable common player identifier.**
  `Players.xlsx.player_id` is a small integer; `stats.xlsx.player_id` is an
  unrelated hashed string — there is no shared key. Player identities from
  `stats.xlsx` are therefore matched to roster records using **normalized
  player names constrained by team**, with fuzzy matching using RapidFuzz
  (`token_set_ratio`) and a **70% threshold** — chosen empirically to
  tolerate roster rows using full legal names against `stats.xlsx`'s
  shorter/media names, while limiting false positives from shared surnames
  within a squad. Matches are also constrained to be **1:1** — if two stats
  identities both matched the same roster row, only the higher-confidence
  one is kept.
- **Of 456 distinct player identities in `stats.xlsx`, 314 (68.9%) were
  confidently matched to roster records.** The remaining 142 stats
  identities are retained as stats-only player records rather than being
  dropped or force-matched — see Section 4 for exactly how these 314/142
  relate to the 1,010 roster players and the 1,152-row final table. Coverage
  is intentionally partial, not forced to 100%: **the pipeline prioritizes
  avoiding false-positive player links over maximizing match coverage.** A
  looser threshold would match more of the 142, but at the cost of
  incorrectly merging different players who share a surname within the same
  squad — a worse outcome for data integrity than leaving a player
  unmatched. The 142 unmatched identities are not necessarily bad data; they
  are simply identities that could not be confidently linked using the
  fields available in the two sources (see "Limitations" for what a
  production fix would look like).
- **Team names differ between sources** (e.g. roster `"Kalba"` vs stats
  `"Al Ittihad Kalba"`; roster `"Sharjah"` vs stats `"Sharjah FC"`). Since
  there are only 14–15 clubs, this was resolved with an explicit, documented
  mapping (`TEAM_NAME_MAP` in `config.py`) rather than fuzzy-matched — safer
  than fuzzy matching for such a small, checkable set. One roster club,
  `"AL Sadd - Qatar"`, has no UAE Pro League match data and is kept as a
  roster-only team.
- **Position labels differ between sources** (`Middle`/`Goal Keeper` vs
  `Midfielder`/`Goalkeeper`) and are standardised to the stats.xlsx labels.
- **Mojibake in `stats.xlsx` text fields.** Names/nationalities were UTF-8
  text that had been decoded as Latin-1 upstream (e.g. `"SaÃºl"` instead of
  `"Saúl"`). Fixed with a latin1→utf-8 round-trip, applied defensively (left
  untouched if the round-trip fails, i.e. the text wasn't actually
  mis-encoded).
- **Nine raw roster `player_id` values are reused across 18 rows in
  `Players.xlsx`, and `player_id` is therefore not a reliable primary key.**
  Two represent different named players sharing the same source ID (a
  source data-quality collision). Seven represent the same named player
  appearing against multiple teams. The latter may reflect transfers or
  repeated export records and are **not assumed to be transfers without
  additional source evidence**. A surrogate `player_key`/`player_id` is
  generated for the final model instead of relying on the raw roster ID, so
  these raw-ID collisions do **not** create duplicate primary keys in the
  final `players` table — each of the 18 rows still resolves to a distinct
  row with its own generated id. Only the "different named players sharing
  an ID" pattern (2 of the 9) is currently logged automatically in
  `data/processed/transform_log.json`; the "same name, multiple teams"
  pattern (7 of the 9) was identified through manual audit and is not yet
  separately counted in that log — see "Limitations."
- **One exact duplicate row** in `Players.xlsx` was dropped.
- **18 distinct stats player identities in `stats.xlsx` appear under more
  than one `team_id`** (474 distinct player/team combinations vs. 456
  distinct player identities — see Section 4). This is consistent with
  possible mid-season team changes in the match-event data, although the
  source does not provide sufficient information to classify these records
  definitively as transfers. This is treated as a normal characteristic of
  the source data, not an error, unless further evidence indicates
  otherwise.
- **No home/away flag** exists in `stats.xlsx` — `matches.team_a_id` /
  `team_b_id` are an unordered pair, not home/away teams.
- **Competition name is an assumption.** Neither source names the
  competition; `competitions` is seeded with one static row
  (`"UAE Pro League"`, season `"2025/2026"`, taken from `Players.xlsx`).
- **36 raw stat types** were pivoted into 23 named columns in
  `player_match_stats` (the commonly-analysed ones); the complete raw set is
  preserved in `player_match_stats_long` so nothing is lost.

Every number above is reproducible from `data/processed/transform_log.json`,
written fresh on each pipeline run.

## 6. Analytical output

`notebooks/analysis.ipynb` (executed, with charts) covers, by **position**
and by **registration category** (Local / Foreign / Resident):
squad composition, per-90-minute output (goals, assists, shots, tackles,
pass accuracy), disciplinary rates, and top scorers — using only the loaded
database, confirming the pipeline and model work end to end.

## 7. Dashboard

A Streamlit dashboard sits on top of the same DuckDB database used by the
notebook — same data model, same numbers, just an interactive view. See
Section 4 for the full population/matching-coverage definitions referenced
below.

**Install:**
```bash
pip install -r requirements.txt
```
(adds `streamlit` and `plotly` to the existing dependencies)

**Run** (from the project root, after `python run_pipeline.py` has created `db/uae_football.duckdb`):
```bash
streamlit run dashboard/app.py
```
This opens the dashboard at `http://localhost:8501`.

**What it shows:**
- KPI cards (players, teams, matches, player-match records, player categories)
- Filters (position, registration category, team, season)
- Player category analysis by **position** and by **registration category**
  (Local / Foreign / Resident) — the two category dimensions that actually
  exist in the data
- Player performance leaderboards (goals, assists, minutes, etc., selectable)
- A data-quality/pipeline summary pulled directly from
  `data/processed/transform_log.json` (dedupe counts, match-rate stats)
- Auto-generated key insights, computed from the filtered query results —
  nothing hard-coded
- A "View SQL" expander on every analytical section, so every number is
  traceable back to the exact query that produced it

**How it connects to the data:** `dashboard/queries.py` holds every SQL
query, run against `db/uae_football.duckdb` via a read-only DuckDB
connection (`dashboard/app.py` only handles layout — no transformation
logic is duplicated in the dashboard). If the database file doesn't exist
yet, the app shows a clear message telling you to run `run_pipeline.py`
first instead of failing silently.

**Known limitation:** 142 match-stat player identities could not be
confidently linked to a roster record and therefore have no roster-derived
`player_category` (see Section 4 for the full population breakdown — this
is the same 142 reflected in the 314/456 ≈ 68.9% match rate, not a fraction
of the 1,152 total player records). The dashboard surfaces this explicitly
rather than hiding it, both as a caption under the category-analysis charts
and in the Data Quality section. **Note:** the live dashboard caption text
itself has not yet been updated to this wording — see the recommendation in
this conversation's audit; only this README has been updated so far.

## 8. Known limitations & potential improvements

- **Name-matching coverage (~69%) is the main limitation.** It's driven by
  genuine ambiguity — e.g. `stats.xlsx` player `"Saood Tariq Obaid"` vs
  roster `"Saood Tariq Mohammad Abdulla Obaid"` — where a looser threshold
  would start incorrectly merging different players who share a surname
  within the same squad. A production version would ideally get a real
  shared key from the data provider instead of matching on name.
- **`competitions` and the team pairing on `matches` are light** — there's
  no venue/round/score information in the source data to model further.
- **A `pytest` test suite validates ingestion, transformation,
  referential integrity, and basic data quality.** See the Testing section
  below for details. The suite is read-only (uses `duckdb` read-only mode)
  and does not modify the production database or any source files.
- **The 70% fuzzy-match threshold is a single global constant.** A more
  robust version could additionally weight by date-of-birth or position
  agreement between candidate matches, not just name similarity.
- **`player_match_stats_long` has no enforced primary key** (see Section 3's
  ER diagram note). The `(match_id, player_id, stat_type)` grain currently
  holds only because the transform logic happens to produce it that way, not
  because the database enforces it — a schema change worth making before
  production use.
- **`transform_log.json` previously under-reported raw roster `player_id`
  reuse; this has since been fixed** (both the 2 "different players, same
  ID" collisions and the 7 "same named player, multiple teams" cases — see
  Section 5 — are now logged automatically in `transform.py`).

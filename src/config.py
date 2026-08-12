"""
Central configuration for the pipeline: paths and shared constants.
Keeping this in one place makes the pipeline easy to point at a different
environment (e.g. a real file share / API) without touching the other scripts.
"""
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]

# --- Source location -------------------------------------------------------
# In this assessment, the two files were shared directly (Players.xlsx, stats.xlsx)
# rather than exposed behind a stable URL / API. SOURCE_DIR therefore stands in
# for "the provided source" so the ingestion step is a script, not a manual
# download+edit. Point this at a URL-backed fetcher instead if the files are
# later hosted somewhere (see ingest.py for where that would plug in).
#
# Place the two original files in <project_root>/source_files/ before running
# the pipeline (this folder is git-ignored / not the same as data/raw, which
# is the *staged* copy ingest.py writes).
SOURCE_DIR = PROJECT_ROOT / "source_files"
SOURCE_FILES = {
    "players": "Players.xlsx",
    "stats": "stats.xlsx",
}

RAW_DIR = PROJECT_ROOT / "data" / "raw"
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"
DB_DIR = PROJECT_ROOT / "db"
DB_PATH = DB_DIR / "uae_football.duckdb"
SCHEMA_PATH = PROJECT_ROOT / "src" / "schema.sql"

SEASON = "2025/2026"
COMPETITION_NAME = "UAE Pro League"  # ASSUMPTION: not explicitly labelled in either source

# Team name canonicalisation: Players.xlsx uses short/roster team names,
# stats.xlsx uses official match-provider team names. Built by manual
# inspection of both team lists (14 stats teams, 15 roster teams incl. one
# player recorded against a non-UAE club).
TEAM_NAME_MAP = {
    "Ajman": "Ajman Club",
    "Al Ain": "Al Ain FC",
    "Al Dhafra": "Al Dhafra FC",
    "Al Jazira": "Al Jazira Club",
    "Al Nasr": "Al Nasr SC",
    "Al Wahda": "Al Wahda FC",
    "Al Wasl": "Al Wasl Club",
    "Al-Bataeh": "Al Bataeh Club",
    "Baniyas": "Bani Yas Club",
    "Dibba": "Dibba FC",
    "Kalba": "Al Ittihad Kalba",
    "KhorFakkan": "Khorfakkan Club",
    "Shabab Al Ahli Dubai": "Shabab Al Ahli Club",
    "Sharjah": "Sharjah FC",
    "AL Sadd - Qatar": None,  # not a UAE Pro League club -> no match in stats.xlsx
}

# Players.xlsx position labels -> stats.xlsx position labels (canonical form used in the model)
POSITION_MAP = {
    "Goal Keeper": "Goalkeeper",
    "Defense": "Defender",
    "Middle": "Midfielder",
    "Attack": "Attacker",
}

# Name-matching threshold (rapidfuzz token_set_ratio, 0-100).
# Chosen empirically: raising past ~70 sharply cuts false positives caused by
# shared surnames within a squad; lowering below ~65 starts pulling in
# different players. See README "Known limitations".
NAME_MATCH_THRESHOLD = 70

# The subset of raw stat_type codes we surface as named columns in the wide
# player-match fact table. Chosen for general analytical relevance; the full
# long-format table is still loaded separately so nothing is lost.
STAT_COLUMNS = [
    "minsPlayed", "gameStarted", "goals", "goalAssist",
    "totalScoringAtt", "ontargetScoringAtt",
    "totalPass", "accuratePass",
    "totalTackle", "wonTackle", "totalClearance",
    "totalThrows", "fouls", "wasFouled",
    "yellowCard", "redCard", "secondYellow",
    "saves", "goalsConceded", "cleanSheet", "penaltySave",
    "totalSubOn", "totalSubOff",
]

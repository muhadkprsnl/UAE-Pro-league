"""
Shared pytest fixtures for UAE Football Pipeline test suite.
Provides access to real source files, database, and transform log.
"""
import json
from pathlib import Path

import duckdb
import pandas as pd
import pytest


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DB_PATH = PROJECT_ROOT / "db" / "uae_football.duckdb"
SOURCE_DIR = PROJECT_ROOT / "source_files"
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"
TRANSFORM_LOG_PATH = PROCESSED_DIR / "transform_log.json"


@pytest.fixture(scope="session")
def db_path():
    """Path to the DuckDB database."""
    if not DB_PATH.exists():
        pytest.skip(f"Database not found at {DB_PATH}. Run the pipeline first.")
    return DB_PATH


@pytest.fixture(scope="session")
def db_con(db_path):
    """Read-only connection to the real DuckDB database."""
    return duckdb.connect(str(db_path), read_only=True)


@pytest.fixture(scope="session")
def transform_log():
    """Loaded transform_log.json from the pipeline."""
    if not TRANSFORM_LOG_PATH.exists():
        pytest.skip(f"Transform log not found at {TRANSFORM_LOG_PATH}. Run the pipeline first.")
    with open(TRANSFORM_LOG_PATH) as f:
        return json.load(f)


@pytest.fixture(scope="session")
def players_xlsx_path():
    """Path to the source Players.xlsx file."""
    path = SOURCE_DIR / "Players.xlsx"
    if not path.exists():
        pytest.skip(f"Players.xlsx not found at {path}")
    return path


@pytest.fixture(scope="session")
def stats_xlsx_path():
    """Path to the source stats.xlsx file."""
    path = SOURCE_DIR / "stats.xlsx"
    if not path.exists():
        pytest.skip(f"stats.xlsx not found at {path}")
    return path


@pytest.fixture(scope="session")
def players_raw_df(players_xlsx_path):
    """Read and cache the raw Players.xlsx dataframe."""
    return pd.read_excel(players_xlsx_path, sheet_name=0)


@pytest.fixture(scope="session")
def stats_raw_df(stats_xlsx_path):
    """Read and cache the raw stats.xlsx dataframe."""
    return pd.read_excel(stats_xlsx_path, sheet_name=0)

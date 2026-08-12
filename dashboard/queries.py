"""
All SQL that backs the dashboard lives here, separated from Streamlit/UI
code in app.py. Every function takes an open DuckDB connection and returns
a pandas DataFrame -- nothing here reads Excel or duplicates transform.py
logic, it only reads the already-loaded database tables.
"""
import json
from pathlib import Path

import duckdb
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DB_PATH = PROJECT_ROOT / "db" / "uae_football.duckdb"
TRANSFORM_LOG_PATH = PROJECT_ROOT / "data" / "processed" / "transform_log.json"


def get_connection() -> duckdb.DuckDBPyConnection:
    if not DB_PATH.exists():
        raise FileNotFoundError(
            f"Database not found at {DB_PATH}. Run the pipeline first: "
            f"`python run_pipeline.py` from the project root."
        )
    return duckdb.connect(str(DB_PATH), read_only=True)


# ---------------------------------------------------------------------------
# Filter option lists
# ---------------------------------------------------------------------------
def get_filter_options(con) -> dict:
    positions = con.execute(
        "SELECT DISTINCT position FROM players WHERE position IS NOT NULL ORDER BY 1"
    ).fetchdf()["position"].tolist()
    categories = con.execute(
        "SELECT DISTINCT player_category FROM players WHERE player_category IS NOT NULL ORDER BY 1"
    ).fetchdf()["player_category"].tolist()
    teams = con.execute(
        "SELECT DISTINCT team_name FROM teams ORDER BY 1"
    ).fetchdf()["team_name"].tolist()
    competitions = con.execute(
        "SELECT DISTINCT competition_name FROM competitions ORDER BY 1"
    ).fetchdf()["competition_name"].tolist()
    seasons = con.execute(
        "SELECT DISTINCT season FROM competitions ORDER BY 1"
    ).fetchdf()["season"].tolist()
    return {
        "position": ["All"] + positions,
        "player_category": ["All"] + categories,
        "team": ["All"] + teams,
        "competition": ["All"] + competitions,
        "season": ["All"] + seasons,
    }


def _filter_clause(filters: dict) -> tuple[str, list]:
    """Builds a WHERE clause + params for the players table based on selected filters."""
    clauses, params = [], []
    if filters.get("position") and filters["position"] != "All":
        clauses.append("p.position = ?")
        params.append(filters["position"])
    if filters.get("player_category") and filters["player_category"] != "All":
        clauses.append("p.player_category = ?")
        params.append(filters["player_category"])
    if filters.get("team") and filters["team"] != "All":
        clauses.append("t.team_name = ?")
        params.append(filters["team"])
    where = " AND ".join(clauses) if clauses else "1=1"
    return where, params


# ---------------------------------------------------------------------------
# KPIs
# ---------------------------------------------------------------------------
KPI_SQL = """
SELECT
    (SELECT COUNT(*) FROM players)                              AS total_players,
    (SELECT COUNT(*) FROM teams)                                 AS total_teams,
    (SELECT COUNT(*) FROM matches)                                AS total_matches,
    (SELECT COUNT(*) FROM player_match_stats)                     AS total_player_match_records,
    (SELECT COUNT(DISTINCT player_category) FROM players
        WHERE player_category IS NOT NULL)                        AS n_player_categories
"""


def get_kpis(con) -> pd.Series:
    return con.execute(KPI_SQL).fetchdf().iloc[0]


# ---------------------------------------------------------------------------
# Player category analysis
# ---------------------------------------------------------------------------
CATEGORY_BY_POSITION_SQL = """
WITH totals AS (
    SELECT
        p.position AS category,
        COUNT(DISTINCT p.player_id)   AS n_players,
        SUM(pms.minsPlayed)            AS mins,
        SUM(pms.goals)                 AS goals,
        SUM(pms.goalAssist)            AS assists,
        SUM(pms.totalScoringAtt)       AS shots,
        SUM(pms.totalTackle)           AS tackles,
        SUM(pms.accuratePass)          AS acc_passes,
        SUM(pms.totalPass)             AS total_passes,
        SUM(pms.yellowCard)            AS yellows,
        SUM(pms.redCard) + SUM(pms.secondYellow) AS reds
    FROM players p
    LEFT JOIN player_match_stats pms ON pms.player_id = p.player_id
    LEFT JOIN teams t ON t.team_id = p.team_id
    WHERE p.position IS NOT NULL AND {where}
    GROUP BY 1
)
SELECT
    category,
    n_players,
    COALESCE(mins, 0) AS total_minutes,
    COALESCE(goals, 0) AS total_goals,
    COALESCE(assists, 0) AS total_assists,
    ROUND(goals   * 90.0 / NULLIF(mins, 0), 3) AS goals_per90,
    ROUND(assists * 90.0 / NULLIF(mins, 0), 3) AS assists_per90,
    ROUND(shots   * 90.0 / NULLIF(mins, 0), 2) AS shots_per90,
    ROUND(tackles * 90.0 / NULLIF(mins, 0), 2) AS tackles_per90,
    ROUND(100.0 * acc_passes / NULLIF(total_passes, 0), 1) AS pass_accuracy_pct,
    ROUND((yellows + reds) * 90.0 / NULLIF(mins, 0), 3) AS cards_per90
FROM totals
ORDER BY category
"""

CATEGORY_BY_ROSTER_CATEGORY_SQL = """
WITH totals AS (
    SELECT
        p.player_category AS category,
        COUNT(DISTINCT p.player_id)   AS n_players,
        SUM(pms.minsPlayed)            AS mins,
        SUM(pms.goals)                 AS goals,
        SUM(pms.goalAssist)            AS assists,
        SUM(pms.totalScoringAtt)       AS shots,
        SUM(pms.totalTackle)           AS tackles,
        SUM(pms.accuratePass)          AS acc_passes,
        SUM(pms.totalPass)             AS total_passes,
        SUM(pms.yellowCard)            AS yellows,
        SUM(pms.redCard) + SUM(pms.secondYellow) AS reds
    FROM players p
    LEFT JOIN player_match_stats pms ON pms.player_id = p.player_id
    LEFT JOIN teams t ON t.team_id = p.team_id
    WHERE p.player_category IS NOT NULL AND {where}
    GROUP BY 1
)
SELECT
    category,
    n_players,
    COALESCE(mins, 0) AS total_minutes,
    COALESCE(goals, 0) AS total_goals,
    COALESCE(assists, 0) AS total_assists,
    ROUND(goals   * 90.0 / NULLIF(mins, 0), 3) AS goals_per90,
    ROUND(assists * 90.0 / NULLIF(mins, 0), 3) AS assists_per90,
    ROUND(shots   * 90.0 / NULLIF(mins, 0), 2) AS shots_per90,
    ROUND(tackles * 90.0 / NULLIF(mins, 0), 2) AS tackles_per90,
    ROUND(100.0 * acc_passes / NULLIF(total_passes, 0), 1) AS pass_accuracy_pct,
    ROUND((yellows + reds) * 90.0 / NULLIF(mins, 0), 3) AS cards_per90
FROM totals
ORDER BY category
"""


def get_category_by_position(con, filters: dict) -> tuple[pd.DataFrame, str]:
    where, params = _filter_clause(filters)
    sql = CATEGORY_BY_POSITION_SQL.format(where=where)
    return con.execute(sql, params).fetchdf(), sql


def get_category_by_roster_category(con, filters: dict) -> tuple[pd.DataFrame, str]:
    where, params = _filter_clause(filters)
    sql = CATEGORY_BY_ROSTER_CATEGORY_SQL.format(where=where)
    return con.execute(sql, params).fetchdf(), sql


AVG_AGE_BY_CATEGORY_SQL = """
SELECT
    player_category AS category,
    ROUND(AVG(date_diff('year', date_of_birth, current_date)), 1) AS avg_age,
    COUNT(*) AS n_players
FROM players p
LEFT JOIN teams t ON t.team_id = p.team_id
WHERE date_of_birth IS NOT NULL
  AND player_category IS NOT NULL
  AND {where}
GROUP BY player_category
ORDER BY player_category
"""


def get_avg_age_by_category(con, filters: dict) -> tuple[pd.DataFrame, str]:
    where, params = _filter_clause(filters)
    sql = AVG_AGE_BY_CATEGORY_SQL.format(where=where)
    return con.execute(sql, params).fetchdf(), sql


# ---------------------------------------------------------------------------
# Squad composition (players by position x category)
# ---------------------------------------------------------------------------
def get_squad_composition(con, filters: dict) -> tuple[pd.DataFrame, str]:
    where, params = _filter_clause(filters)
    sql = f"""
        SELECT p.position, p.player_category, COUNT(*) AS n_players
        FROM players p
        LEFT JOIN teams t ON t.team_id = p.team_id
        WHERE p.position IS NOT NULL AND p.player_category IS NOT NULL AND {where}
        GROUP BY 1, 2
        ORDER BY 1, 2
    """
    return con.execute(sql, params).fetchdf(), sql


# ---------------------------------------------------------------------------
# Player performance leaderboards
# ---------------------------------------------------------------------------
METRIC_LABELS = {
    "goals": "Goals",
    "goalAssist": "Assists",
    "minsPlayed": "Minutes played",
    "totalScoringAtt": "Shots",
    "totalTackle": "Tackles",
    "yellowCard": "Yellow cards",
}


def get_leaderboard(con, filters: dict, metric_col: str, limit: int = 10) -> tuple[pd.DataFrame, str]:
    where, params = _filter_clause(filters)
    sql = f"""
        SELECT
            p.player_name,
            p.position,
            p.player_category,
            t.team_name,
            SUM(pms.{metric_col}) AS metric_total,
            SUM(pms.minsPlayed)   AS total_minutes,
            COUNT(*)              AS matches_played
        FROM player_match_stats pms
        JOIN players p ON p.player_id = pms.player_id
        LEFT JOIN teams t ON t.team_id = p.team_id
        WHERE {where}
        GROUP BY 1, 2, 3, 4
        HAVING SUM(pms.minsPlayed) > 0
        ORDER BY metric_total DESC
        LIMIT {int(limit)}
    """
    return con.execute(sql, params).fetchdf(), sql


# ---------------------------------------------------------------------------
# Data quality / pipeline summary (from the transform log written by transform.py)
# ---------------------------------------------------------------------------
def get_data_quality_summary() -> dict:
    if not TRANSFORM_LOG_PATH.exists():
        return {}
    with open(TRANSFORM_LOG_PATH) as f:
        return json.load(f)

"""
Test basic data quality rules: non-negative values, required field nullability.
"""
import pytest


@pytest.mark.parametrize("column", ["goals", "minsPlayed"])
def test_no_negative_stat_values(db_con, column):
    """Stat columns do not contain negative values."""
    query = f"SELECT COUNT(*) FROM player_match_stats WHERE {column} < 0"
    count = db_con.execute(query).fetchone()[0]
    assert count == 0, f"Found {count} negative values in player_match_stats.{column}"


@pytest.mark.parametrize("table,column", [
    ("players", "player_id"),
    ("players", "player_name"),
    ("matches", "match_id"),
    ("matches", "match_date"),
    ("matches", "team_a_id"),
    ("matches", "team_b_id"),
    ("teams", "team_id"),
    ("teams", "team_name"),
    ("competitions", "competition_id"),
    ("competitions", "competition_name"),
    ("player_match_stats", "match_id"),
    ("player_match_stats", "player_id"),
])
def test_required_fields_not_null(db_con, table, column):
    """Required fields are not unexpectedly NULL.
    Note: players.team_id and players.match_score are legitimately nullable
    (roster-only and unmatched rows, respectively) and are NOT tested here.
    """
    query = f"SELECT COUNT(*) FROM {table} WHERE {column} IS NULL"
    null_count = db_con.execute(query).fetchone()[0]
    assert null_count == 0, f"Found {null_count} NULL values in {table}.{column}"

"""
Test database structure, referential integrity, and grain constraints.
All tests use read-only access to the real DuckDB database.
"""
import pytest


def test_expected_tables_exist(db_con):
    """Required tables exist in the database."""
    result = db_con.execute("SELECT table_name FROM information_schema.tables WHERE table_schema='main'").fetchall()
    table_names = {row[0] for row in result}

    required_tables = {"players", "teams", "competitions", "matches", "player_match_stats", "player_match_stats_long"}
    assert required_tables.issubset(table_names), f"Missing tables: {required_tables - table_names}"


@pytest.mark.parametrize("table,column", [
    ("players", "player_id"),
    ("teams", "team_id"),
    ("competitions", "competition_id"),
    ("matches", "match_id"),
])
def test_primary_keys_have_no_duplicates(db_con, table, column):
    """Primary key columns have no duplicate values.
    Note: players.player_id is a generated surrogate key (player_key from transform.py),
    not the raw source player_id which does have collisions.
    """
    query = f"SELECT {column}, COUNT(*) FROM {table} GROUP BY {column} HAVING COUNT(*) > 1"
    result = db_con.execute(query).fetchall()
    assert len(result) == 0, f"Duplicates found in {table}.{column}: {result}"


def test_player_match_stats_grain(db_con):
    """player_match_stats follows its intended grain: one row per player per match."""
    query = "SELECT match_id, player_id, COUNT(*) FROM player_match_stats GROUP BY match_id, player_id HAVING COUNT(*) > 1"
    result = db_con.execute(query).fetchall()
    assert len(result) == 0, f"Grain violation: multiple rows for same (match_id, player_id) combination"


@pytest.mark.parametrize("parent_table,parent_key,child_table,child_key", [
    ("players", "player_id", "player_match_stats", "player_id"),
    ("matches", "match_id", "player_match_stats", "match_id"),
    ("players", "player_id", "player_match_stats_long", "player_id"),
    ("matches", "match_id", "player_match_stats_long", "match_id"),
    ("teams", "team_id", "matches", "team_a_id"),
    ("teams", "team_id", "matches", "team_b_id"),
    ("teams", "team_id", "players", "team_id"),  # nullable, only check non-null
])
def test_no_orphan_foreign_keys(db_con, parent_table, parent_key, child_table, child_key):
    """No orphan foreign keys: all non-null child values exist in parent."""
    query = f"""
        SELECT COUNT(*)
        FROM {child_table} c
        WHERE c.{child_key} IS NOT NULL
        AND c.{child_key} NOT IN (SELECT {parent_key} FROM {parent_table})
    """
    orphan_count = db_con.execute(query).fetchone()[0]
    assert orphan_count == 0, f"Orphan {child_table}.{child_key} values: {orphan_count}"


def test_matching_reconciliation_from_db(db_con):
    """Verify matching counts and rate derived directly from the database.

    Players are categorized by:
    - Roster-only: source_stats_player_id IS NULL
    - Unmatched stats identity: source_stats_player_id IS NOT NULL, match_score IS NULL
    - Matched: source_stats_player_id IS NOT NULL, match_score IS NOT NULL
    """
    query = """
        SELECT
            source_stats_player_id IS NOT NULL AS has_stats_link,
            match_score IS NOT NULL AS has_score,
            COUNT(*) AS n
        FROM players
        GROUP BY 1, 2
    """
    result = db_con.execute(query).fetchall()

    category_map = {}
    for has_stats, has_score, count in result:
        if not has_stats and not has_score:
            category_map["roster_only"] = count
        elif has_stats and not has_score:
            category_map["unmatched"] = count
        elif has_stats and has_score:
            category_map["matched"] = count

    matched = category_map.get("matched", 0)
    unmatched = category_map.get("unmatched", 0)
    roster_only = category_map.get("roster_only", 0)

    stats_total = matched + unmatched
    assert stats_total == 456, f"Stats identities: expected 456, got {stats_total}"
    assert matched == 314, f"Matched: expected 314, got {matched}"
    assert unmatched == 142, f"Unmatched: expected 142, got {unmatched}"
    assert roster_only == 696, f"Roster-only: expected 696, got {roster_only}"

    match_rate = round(matched / stats_total * 100, 1)
    assert match_rate == 68.9, f"Match rate: expected 68.9%, got {match_rate}%"

    total_players = db_con.execute("SELECT COUNT(*) FROM players").fetchone()[0]
    assert total_players == 1152, f"Total players: expected 1152, got {total_players}"

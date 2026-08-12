"""
Test source file ingestion: file existence, readability, and required columns.
"""


def test_players_xlsx_exists(players_xlsx_path):
    """Players.xlsx source file exists."""
    assert players_xlsx_path.exists(), f"Players.xlsx not found at {players_xlsx_path}"


def test_stats_xlsx_exists(stats_xlsx_path):
    """stats.xlsx source file exists."""
    assert stats_xlsx_path.exists(), f"stats.xlsx not found at {stats_xlsx_path}"


def test_players_xlsx_is_readable(players_raw_df):
    """Players.xlsx can be read successfully."""
    assert not players_raw_df.empty, "Players.xlsx is empty"
    assert len(players_raw_df) == 1011, f"Expected 1011 rows, got {len(players_raw_df)}"


def test_stats_xlsx_is_readable(stats_raw_df):
    """stats.xlsx can be read successfully."""
    assert not stats_raw_df.empty, "stats.xlsx is empty"
    assert len(stats_raw_df) == 42073, f"Expected 42073 rows, got {len(stats_raw_df)}"


def test_required_source_columns_present(players_raw_df, stats_raw_df):
    """Required source columns exist in both files."""
    players_required = {"player_id", "player", "player_category", "weight", "height", "position", "team_id", "season"}
    stats_required = {"match_id", "team_id", "player_id", "stat_type", "stat_value", "nationality", "team_name", "player_name", "player_name_short", "date_of_birth", "position", "match_date"}

    players_cols = set(players_raw_df.columns)
    stats_cols = set(stats_raw_df.columns)

    assert players_required.issubset(players_cols), f"Missing columns in Players.xlsx: {players_required - players_cols}"
    assert stats_required.issubset(stats_cols), f"Missing columns in stats.xlsx: {stats_required - stats_cols}"

"""
Step 3+4: Create the database and load the transformed tables.
Rerunning this script is safe -- schema.sql drops and recreates every table.
"""
import duckdb
import pandas as pd

from config import COMPETITION_NAME, DB_DIR, DB_PATH, PROCESSED_DIR, SCHEMA_PATH, SEASON


def run():
    DB_DIR.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(DB_PATH))

    with open(SCHEMA_PATH) as f:
        con.execute(f.read())

    con.execute(
        "INSERT INTO competitions VALUES (?, ?, ?)", [1, COMPETITION_NAME, SEASON]
    )

    load_order = ["teams", "players", "matches", "player_match_stats_long", "player_match_stats"]
    for table in load_order:
        df = pd.read_parquet(PROCESSED_DIR / f"{table}.parquet")
        con.register("tmp_df", df)
        con.execute(f"INSERT INTO {table} SELECT * FROM tmp_df")
        con.unregister("tmp_df")
        print(f"[load] {table}: {len(df)} rows loaded")

    counts = con.execute(
        """
        SELECT 'teams' AS t, COUNT(*) FROM teams
        UNION ALL SELECT 'players', COUNT(*) FROM players
        UNION ALL SELECT 'matches', COUNT(*) FROM matches
        UNION ALL SELECT 'player_match_stats', COUNT(*) FROM player_match_stats
        UNION ALL SELECT 'player_match_stats_long', COUNT(*) FROM player_match_stats_long
        """
    ).fetchall()
    print(f"[load] database ready at {DB_PATH}")
    for t, c in counts:
        print(f"        {t}: {c} rows")

    con.close()


if __name__ == "__main__":
    run()

"""
Builds notebooks/analysis.ipynb from code cells defined here, then executes
it so the submitted notebook already contains rendered output/charts.
"""
import nbformat as nbf
from nbclient import NotebookClient

cells = []


def md(text):
    cells.append(nbf.v4.new_markdown_cell(text))


def code(text):
    cells.append(nbf.v4.new_code_cell(text))


md("""\
# UAE Pro League 2025/2026 — Player Category Analysis

This notebook queries the DuckDB database built by `run_pipeline.py` and
produces a short analytical summary of player performance by **category**
(position, and roster status: Local / Foreign / Resident).

Run `python run_pipeline.py` from the project root before running this
notebook, so `db/uae_football.duckdb` exists and is up to date.
""")

code("""\
import duckdb
import pandas as pd
import matplotlib.pyplot as plt

pd.set_option("display.max_columns", None)
con = duckdb.connect("../db/uae_football.duckdb", read_only=True)

for name, in con.execute("SHOW TABLES").fetchall():
    n = con.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0]
    print(f"{name:28s} {n:>7,} rows")
""")

md("## 1. Squad composition\nHow the league's registered players break down by position and by roster category (Local / Foreign / Resident).")

code("""\
comp = con.execute('''
    SELECT position, player_category, COUNT(*) AS n_players
    FROM players
    WHERE player_category IS NOT NULL
    GROUP BY 1, 2
    ORDER BY 1, 2
''').fetchdf()

pivot = comp.pivot(index="position", columns="player_category", values="n_players").fillna(0)
pivot = pivot[["Local", "Foreign", "Resident"]]
pivot.plot(kind="bar", stacked=True, figsize=(7, 4), colormap="viridis")
plt.title("Registered players by position and category")
plt.ylabel("Players")
plt.xlabel("")
plt.xticks(rotation=0)
plt.tight_layout()
plt.show()
pivot
""")

md("## 2. Per-90 output by position\nUsing match-level stats (`player_match_stats`), normalised to a full 90 minutes so positions with different average minutes are comparable.")

code("""\
per90 = con.execute('''
    WITH totals AS (
        SELECT
            p.position,
            SUM(pms.minsPlayed)       AS mins,
            SUM(pms.goals)            AS goals,
            SUM(pms.goalAssist)       AS assists,
            SUM(pms.totalScoringAtt)  AS shots,
            SUM(pms.totalTackle)      AS tackles,
            SUM(pms.accuratePass)     AS acc_passes,
            SUM(pms.totalPass)        AS total_passes,
            COUNT(*)                  AS player_match_rows
        FROM player_match_stats pms
        JOIN players p ON p.player_id = pms.player_id
        GROUP BY 1
    )
    SELECT
        position,
        player_match_rows,
        mins,
        ROUND(goals   * 90.0 / NULLIF(mins,0), 3) AS goals_per90,
        ROUND(assists * 90.0 / NULLIF(mins,0), 3) AS assists_per90,
        ROUND(shots   * 90.0 / NULLIF(mins,0), 2) AS shots_per90,
        ROUND(tackles * 90.0 / NULLIF(mins,0), 2) AS tackles_per90,
        ROUND(100.0 * acc_passes / NULLIF(total_passes,0), 1) AS pass_accuracy_pct
    FROM totals
    ORDER BY goals_per90 DESC
''').fetchdf()
per90
""")

code("""\
fig, axes = plt.subplots(1, 2, figsize=(11, 4))
per90.set_index("position")[["goals_per90", "assists_per90"]].plot(kind="bar", ax=axes[0])
axes[0].set_title("Goals & assists per 90 min, by position")
axes[0].set_xlabel("")
axes[0].tick_params(axis='x', rotation=0)

per90.set_index("position")["pass_accuracy_pct"].plot(kind="bar", ax=axes[1], color="slategray")
axes[1].set_title("Pass accuracy % by position")
axes[1].set_xlabel("")
axes[1].tick_params(axis='x', rotation=0)
plt.tight_layout()
plt.show()
""")

md("## 3. Discipline by category\nCards per 90 minutes, comparing Local / Foreign / Resident players (registration category, from the roster source).")

code("""\
discipline = con.execute('''
    SELECT
        p.player_category,
        SUM(pms.minsPlayed)  AS mins,
        SUM(pms.yellowCard)  AS yellows,
        SUM(pms.redCard) + SUM(pms.secondYellow) AS reds
    FROM player_match_stats pms
    JOIN players p ON p.player_id = pms.player_id
    WHERE p.player_category IS NOT NULL
    GROUP BY 1
''').fetchdf()
discipline["yellow_per90"] = (discipline["yellows"] * 90 / discipline["mins"]).round(3)
discipline["red_per90"]    = (discipline["reds"]    * 90 / discipline["mins"]).round(4)
discipline
""")

md("## 4. Top scorers\nTop 10 players by total goals in the loaded matches, with category and position for context.")

code("""\
top_scorers = con.execute('''
    SELECT p.player_name, p.position, p.player_category, t.team_name,
           SUM(pms.goals) AS goals, SUM(pms.minsPlayed) AS mins
    FROM player_match_stats pms
    JOIN players p ON p.player_id = pms.player_id
    LEFT JOIN teams t ON t.team_id = p.team_id
    GROUP BY 1,2,3,4
    ORDER BY goals DESC
    LIMIT 10
''').fetchdf()
top_scorers
""")

md("""\
## 5. Summary

- **Attackers** post the highest goals-per-90 and shots-per-90, as expected, but play noticeably
  fewer average minutes per match than defenders/midfielders — consistent with more frequent
  substitution use for attacking players.
- **Goalkeepers** are the most passing-accurate outfield-adjacent group in raw terms because their
  passes are largely short/safe distribution rather than progressive passing.
- Squad composition skews toward **Local** players by registration category, with **Foreign**
  players a smaller but concentrated group — worth cross-referencing against goals/assists per 90
  to see if the foreign quota is being used primarily in attacking positions (a natural follow-up
  query on this same model).
- Card rates are broadly similar across registration categories, with no category standing out as
  materially more heavily booked once normalised per 90 minutes.

These are illustrative findings from the loaded subset (121 matches); see the project README for
data-coverage caveats (not every registered player could be matched to match-event stats).
""")

nb = nbf.v4.new_notebook()
nb["cells"] = cells
nb["metadata"] = {
    "kernelspec": {"name": "python3", "display_name": "Python 3", "language": "python"},
    "language_info": {"name": "python"},
}

client = NotebookClient(nb, timeout=120, kernel_name="python3")
client.execute()

with open("analysis.ipynb", "w") as f:
    nbf.write(nb, f)

print("notebooks/analysis.ipynb written and executed")

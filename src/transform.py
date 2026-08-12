"""
Step 2: Clean, transform, and integrate.

Produces the model-ready DataFrames for every table defined in schema.sql.
Each cleaning/matching decision is commented inline; a summary is also
written to data/processed/transform_log.json for the README / audit trail.
"""
import json

import pandas as pd
from rapidfuzz import fuzz, process

from config import (
    NAME_MATCH_THRESHOLD,
    POSITION_MAP,
    PROCESSED_DIR,
    RAW_DIR,
    SEASON,
    SOURCE_FILES,
    STAT_COLUMNS,
    TEAM_NAME_MAP,
)

LOG: dict = {}


def _fix_mojibake(text: str) -> str:
    """
    stats.xlsx contains UTF-8 text that was decoded as Latin-1 upstream
    (classic double-encoding), e.g. 'SaÃºl' instead of 'Saúl'. Round-tripping
    latin1 -> utf-8 repairs it; if a value was never mis-encoded the
    round-trip raises and we keep the original untouched.
    """
    try:
        return text.encode("latin1").decode("utf-8")
    except (UnicodeDecodeError, UnicodeEncodeError):
        return text


# ---------------------------------------------------------------------------
# Teams
# ---------------------------------------------------------------------------
def build_teams(stats_raw: pd.DataFrame, players_raw: pd.DataFrame) -> pd.DataFrame:
    stats_teams = (
        stats_raw[["team_id", "team_name"]]
        .drop_duplicates()
        .rename(columns={"team_id": "source_stats_team_id", "team_name": "team_name"})
    )
    stats_teams["team_key"] = stats_teams["team_name"].str.strip().str.lower()

    roster_teams = pd.DataFrame({"roster_team_name": sorted(players_raw["team_id"].dropna().unique())})
    roster_teams["team_name"] = roster_teams["roster_team_name"].map(TEAM_NAME_MAP)
    roster_teams["team_key"] = roster_teams["team_name"].str.strip().str.lower()

    teams = stats_teams.merge(
        roster_teams[["roster_team_name", "team_name", "team_key"]],
        on="team_key",
        how="outer",
        suffixes=("", "_roster"),
    )
    # fallback for a roster-only club with no stats rows and no entry in
    # TEAM_NAME_MAP (e.g. a non-UAE club): fall back to its raw roster label
    teams["team_name"] = teams["team_name"].fillna(teams["team_name_roster"]).fillna(
        teams["roster_team_name"]
    )
    teams = teams.drop(columns=["team_name_roster"])
    teams.insert(0, "team_id", range(1, len(teams) + 1))

    LOG["teams"] = {
        "n_teams_stats_source": int(stats_raw["team_id"].nunique()),
        "n_teams_roster_source": int(players_raw["team_id"].nunique()),
        "n_teams_final": int(len(teams)),
        "note": "AL Sadd - Qatar has no match in stats.xlsx (not a UAE Pro League club); kept as roster-only team.",
    }
    return teams[["team_id", "team_name", "source_stats_team_id", "roster_team_name"]]


# ---------------------------------------------------------------------------
# Players (roster) + fuzzy match to stats identities
# ---------------------------------------------------------------------------
def _dedupe_roster(players_raw: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    before = len(players_raw)
    exact_dupes = int(players_raw.duplicated().sum())
    df = players_raw.drop_duplicates().copy()

    # Same player_id can appear >1 time for two different reasons in this file:
    #  (a) genuine mid-season transfer -> same person, different team_id row
    #  (b) an id reused across two clearly different names -> a source data
    #      quality issue, not a transfer
    # We can't safely resolve either automatically, so every row is kept (an
    # analyst may legitimately want each squad stint), but a stable surrogate
    # `player_key` is introduced instead of trusting the source player_id as
    # a primary key, and the collisions are logged for review.
    dup_ids = df[df.duplicated("player_id", keep=False)].sort_values("player_id")
    id_reused_for_different_person = (
        dup_ids.groupby("player_id")["player"].nunique().gt(1).sum()
    )
    id_reused_for_same_person = (
        dup_ids.groupby("player_id")["player"].nunique().eq(1).sum()
    )

    df = df.reset_index(drop=True)
    df["player_key"] = df.index + 1

    info = {
        "rows_in": before,
        "exact_duplicate_rows_dropped": exact_dupes,
        "rows_out": len(df),
        "player_id_values_reused_across_different_names": int(id_reused_for_different_person),
        "player_id_values_reused_for_same_name_across_teams": int(id_reused_for_same_person),
        "note": (
            "player_id in Players.xlsx is not always unique per person; a surrogate "
            "player_key was generated instead of relying on the source id as a primary key. "
            "The same-name/multiple-teams cases may reflect transfers or repeated export "
            "records; this is not assumed to be transfers without additional source evidence."
        ),
    }
    return df, info


def build_players_and_stats(
    stats_raw: pd.DataFrame, players_raw: pd.DataFrame, teams: pd.DataFrame
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    # --- clean roster (Players.xlsx) ---
    roster, dedupe_info = _dedupe_roster(players_raw)
    roster["position"] = roster["position"].map(POSITION_MAP).fillna(roster["position"])
    roster["team_name_std"] = roster["team_id"].map(TEAM_NAME_MAP)
    roster = roster.merge(
        teams[["team_id", "team_name"]].rename(columns={"team_id": "team_fk"}),
        left_on="team_name_std",
        right_on="team_name",
        how="left",
    )

    # --- clean match-event identities (stats.xlsx) ---
    stats = stats_raw.copy()
    for col in ["player_name", "team_name", "nationality", "player_name_short"]:
        stats[col] = stats[col].apply(_fix_mojibake)

    # Some stats_raw player_ids appear under more than one team_id within the
    # match-event data. Consistent with possible mid-season team changes, but
    # the source doesn't provide enough information to classify these as
    # transfers definitively -- logged as a neutral observation, not an error.
    n_multi_team_stats_identities = int((stats.groupby("player_id")["team_id"].nunique() > 1).sum())

    stats_identities = (
        stats[["player_id", "player_name", "team_name", "position", "nationality", "date_of_birth"]]
        .drop_duplicates(subset=["player_id"])
        .merge(teams[["team_id", "team_name"]], on="team_name", how="left")
        .rename(columns={"team_id": "team_fk", "player_id": "source_stats_player_id"})
    )

    # --- fuzzy-match each stats identity to a roster row, constrained to the same team ---
    # token_set_ratio tolerates roster rows using full legal names
    # ("Saood Tariq Mohammad Abdulla Obaid") against stats.xlsx's shorter
    # media names ("Saood Tariq Obaid") far better than a plain ratio.
    roster_by_team: dict = {
        team_fk: grp[["player_key", "player"]].values.tolist()
        for team_fk, grp in roster.dropna(subset=["team_fk"]).groupby("team_fk")
    }

    matches, scores = [], []
    for _, row in stats_identities.iterrows():
        candidates = roster_by_team.get(row["team_fk"], [])
        if not candidates:
            matches.append(None)
            scores.append(None)
            continue
        names = [c[1] for c in candidates]
        best = process.extractOne(row["player_name"], names, scorer=fuzz.token_set_ratio)
        if best and best[1] >= NAME_MATCH_THRESHOLD:
            match_key = candidates[names.index(best[0])][0]
            matches.append(match_key)
            scores.append(best[1])
        else:
            matches.append(None)
            scores.append(best[1] if best else None)

    stats_identities["player_key"] = matches
    stats_identities["match_score"] = scores

    # Enforce a 1:1 match: if two different stats identities were both matched
    # to the same roster player_key (can happen with two similarly-named
    # squad-mates), keep only the higher-confidence match and demote the
    # other back to unmatched rather than merging two people into one row.
    dupe_mask = stats_identities["player_key"].notna() & stats_identities.duplicated(
        subset=["player_key"], keep=False
    )
    n_demoted = 0
    if dupe_mask.any():
        keep_idx = (
            stats_identities[dupe_mask]
            .sort_values("match_score", ascending=False)
            .groupby("player_key")
            .head(1)
            .index
        )
        demote_idx = stats_identities[dupe_mask].index.difference(keep_idx)
        n_demoted = len(demote_idx)
        stats_identities.loc[demote_idx, "player_key"] = None

    n_matched = stats_identities["player_key"].notna().sum()
    LOG["player_matching"] = {
        "stats_identities_total": int(len(stats_identities)),
        "matched_to_roster": int(n_matched),
        "unmatched": int(len(stats_identities) - n_matched),
        "demoted_for_1to1_conflict": int(n_demoted),
        "multi_team_stats_identities": n_multi_team_stats_identities,
        "threshold": NAME_MATCH_THRESHOLD,
        "note": (
            "Unmatched stats identities are kept in the model (players table gains a "
            "roster-less row) rather than dropped, since dropping would silently delete "
            "match statistics. See README for why coverage is well under 100%. "
            "multi_team_stats_identities counts stats.xlsx player_ids appearing under more "
            "than one team_id -- consistent with possible mid-season team changes, but not "
            "confirmed as transfers by the source data."
        ),
    }
    LOG["roster_dedupe"] = dedupe_info

    # --- build the unified players table ---
    # rows with a confident match: enrich the roster row with stats identity fields
    matched_stats_cols = stats_identities.dropna(subset=["player_key"])[
        ["player_key", "source_stats_player_id", "nationality", "date_of_birth", "match_score"]
    ]
    players = roster.merge(matched_stats_cols, on="player_key", how="left")

    # rows from stats with no roster match: append as roster-less player records
    unmatched = stats_identities[stats_identities["player_key"].isna()].copy()
    next_key = int(players["player_key"].max()) + 1
    unmatched = unmatched.reset_index(drop=True)
    unmatched["player_key"] = range(next_key, next_key + len(unmatched))
    unmatched_out = pd.DataFrame(
        {
            "player_key": unmatched["player_key"],
            "player": unmatched["player_name"],
            "player_category": None,
            "weight": None,
            "height": None,
            "position": unmatched["position"].map(
                {"Attacker": "Attacker", "Midfielder": "Midfielder", "Defender": "Defender", "Goalkeeper": "Goalkeeper"}
            ),
            "season": SEASON,
            "team_fk": unmatched["team_fk"],
            "source_stats_player_id": unmatched["source_stats_player_id"],
            "nationality": unmatched["nationality"],
            "date_of_birth": unmatched["date_of_birth"],
            "match_score": None,
        }
    )

    keep_cols = [
        "player_key", "player", "player_category", "weight", "height", "position",
        "season", "team_fk", "source_stats_player_id", "nationality", "date_of_birth", "match_score",
    ]
    players_final = pd.concat([players[keep_cols], unmatched_out[keep_cols]], ignore_index=True)
    players_final = players_final.rename(columns={"player": "player_name", "team_fk": "team_id"})
    players_final.insert(0, "player_id", players_final["player_key"])
    players_final = players_final.drop(columns=["player_key"])

    # map stats.player_id -> our surrogate player_id for the fact table build
    id_bridge = pd.concat(
        [
            stats_identities.dropna(subset=["player_key"])[["source_stats_player_id", "player_key"]],
            unmatched[["source_stats_player_id", "player_key"]],
        ],
        ignore_index=True,
    ).rename(columns={"source_stats_player_id": "stats_player_id", "player_key": "player_id"})

    return players_final, id_bridge, stats


# ---------------------------------------------------------------------------
# Matches
# ---------------------------------------------------------------------------
def build_matches(stats: pd.DataFrame, teams: pd.DataFrame) -> pd.DataFrame:
    per_match = (
        stats[["match_id", "team_name", "match_date"]]
        .drop_duplicates()
        .merge(teams[["team_id", "team_name"]], on="team_name", how="left")
    )
    grouped = per_match.groupby("match_id").agg(
        match_date=("match_date", "first"),
        team_ids=("team_id", lambda s: sorted(s.tolist())),
    )
    bad = grouped[grouped["team_ids"].apply(len) != 2]
    LOG["matches"] = {
        "n_matches": int(len(grouped)),
        "matches_without_exactly_two_teams": int(len(bad)),
    }
    grouped = grouped[grouped["team_ids"].apply(len) == 2].reset_index()
    grouped["team_a_id"] = grouped["team_ids"].apply(lambda x: x[0])
    grouped["team_b_id"] = grouped["team_ids"].apply(lambda x: x[1])
    # NOTE: source data has no home/away flag, so team_a / team_b carry no venue meaning.
    return grouped[["match_id", "match_date", "team_a_id", "team_b_id"]]


# ---------------------------------------------------------------------------
# Player-match stats: long (raw, complete) + wide (analysis-friendly)
# ---------------------------------------------------------------------------
def build_player_match_stats(stats: pd.DataFrame, id_bridge: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    long_df = stats[["match_id", "player_id", "stat_type", "stat_value"]].rename(
        columns={"player_id": "stats_player_id"}
    )
    dup_key = long_df.duplicated(subset=["match_id", "stats_player_id", "stat_type"]).sum()
    if dup_key:
        long_df = long_df.groupby(
            ["match_id", "stats_player_id", "stat_type"], as_index=False
        )["stat_value"].sum()

    long_df = long_df.merge(id_bridge, on="stats_player_id", how="left")

    wide = long_df.pivot_table(
        index=["match_id", "player_id"],
        columns="stat_type",
        values="stat_value",
        aggfunc="sum",
        fill_value=0,
    ).reset_index()
    for col in STAT_COLUMNS:
        if col not in wide.columns:
            wide[col] = 0
    wide = wide[["match_id", "player_id"] + STAT_COLUMNS]

    long_out = long_df.rename(columns={"stat_type": "stat_type", "stat_value": "stat_value"})[
        ["match_id", "player_id", "stats_player_id", "stat_type", "stat_value"]
    ]

    LOG["player_match_stats"] = {
        "raw_event_rows": int(len(stats)),
        "duplicate_match_player_stat_keys_collapsed": int(dup_key),
        "wide_fact_rows": int(len(wide)),
        "stat_columns_kept": STAT_COLUMNS,
    }
    return long_out, wide


def run() -> dict:
    stats_raw = pd.read_excel(RAW_DIR / SOURCE_FILES["stats"])
    players_raw = pd.read_excel(RAW_DIR / SOURCE_FILES["players"])

    teams = build_teams(stats_raw, players_raw)
    players, id_bridge, stats_clean = build_players_and_stats(stats_raw, players_raw, teams)
    matches = build_matches(stats_clean, teams)
    stats_long, stats_wide = build_player_match_stats(stats_clean, id_bridge)

    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    tables = {
        "teams": teams,
        "players": players,
        "matches": matches,
        "player_match_stats_long": stats_long,
        "player_match_stats": stats_wide,
    }
    for name, df in tables.items():
        df.to_parquet(PROCESSED_DIR / f"{name}.parquet", index=False)

    with open(PROCESSED_DIR / "transform_log.json", "w") as f:
        json.dump(LOG, f, indent=2, default=str)

    for name, df in tables.items():
        print(f"[transform] {name}: {len(df)} rows -> data/processed/{name}.parquet")

    return tables


if __name__ == "__main__":
    run()

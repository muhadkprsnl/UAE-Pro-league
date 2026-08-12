"""
UAE Football Player Analytics -- a single-page Streamlit dashboard on top of
the DuckDB database produced by the project's pipeline (run_pipeline.py).

Run from the project root:
    streamlit run dashboard/app.py

This file only handles layout/UI. All SQL lives in queries.py.
"""
import sys
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent))
import queries as q

st.set_page_config(page_title="UAE Football Player Analytics", layout="wide")

PRIMARY = "#0B5D3B"   # pitch green
ACCENT = "#C9A227"    # gold accent
NEUTRAL = "#4B5563"


# ---------------------------------------------------------------------------
# Connection (cached) + existence check
# ---------------------------------------------------------------------------
@st.cache_resource
def get_conn():
    return q.get_connection()


try:
    con = get_conn()
except FileNotFoundError as e:
    st.error(str(e))
    st.stop()


@st.cache_data(ttl=600)
def load_filter_options():
    return q.get_filter_options(con)


# ---------------------------------------------------------------------------
# Header
# ---------------------------------------------------------------------------
st.markdown(
    f"""
    <div style="border-bottom: 3px solid {PRIMARY}; padding-bottom: 0.5rem; margin-bottom: 1rem;">
        <h1 style="margin-bottom:0;">UAE Football Player Analytics</h1>
        <p style="color:{NEUTRAL}; font-size:1.05rem; margin-top:0;">
            Player performance and category analysis
        </p>
        <p style="color:{NEUTRAL}; font-size:0.85rem;">
            Powered by the project's DuckDB analytical database (<code>db/uae_football.duckdb</code>) --
            every figure on this page is computed live from SQL, not hard-coded.
        </p>
    </div>
    """,
    unsafe_allow_html=True,
)

# ---------------------------------------------------------------------------
# KPI section
# ---------------------------------------------------------------------------
kpis = q.get_kpis(con)
k1, k2, k3, k4, k5 = st.columns(5)
k1.metric("Total Players", f"{int(kpis['total_players']):,}")
k2.metric("Total Teams", f"{int(kpis['total_teams']):,}")
k3.metric("Total Matches", f"{int(kpis['total_matches']):,}")
k4.metric("Player-Match Records", f"{int(kpis['total_player_match_records']):,}")
k5.metric("Player Categories", f"{int(kpis['n_player_categories']):,}")

st.divider()

# ---------------------------------------------------------------------------
# Filters
# ---------------------------------------------------------------------------
opts = load_filter_options()
f1, f2, f3, f4 = st.columns(4)
sel_position = f1.selectbox("Position", opts["position"])
sel_category = f2.selectbox("Player category", opts["player_category"])
sel_team = f3.selectbox("Team", opts["team"])
sel_season = f4.selectbox("Season", opts["season"])

filters = {"position": sel_position, "player_category": sel_category, "team": sel_team}

st.divider()

# ---------------------------------------------------------------------------
# Player category analysis
# ---------------------------------------------------------------------------
st.header("Player Category Analysis")
st.caption(
    "Two player-category dimensions exist in the data: on-field **position** "
    "(Goalkeeper / Defender / Midfielder / Attacker) and roster **registration category** "
    "(Local / Foreign / Resident). Both are shown below."
)

by_position, sql_position = q.get_category_by_position(con, filters)
by_category, sql_category = q.get_category_by_roster_category(con, filters)
composition, sql_composition = q.get_squad_composition(con, filters)

tab1, tab2 = st.tabs(["By position", "By registration category (Local / Foreign / Resident)"])

with tab1:
    if by_position.empty:
        st.info("No data for the current filter selection.")
    else:
        c1, c2 = st.columns(2)
        with c1:
            fig = px.bar(
                by_position, x="category", y="n_players",
                title="Players by position", color_discrete_sequence=[PRIMARY],
            )
            fig.update_layout(xaxis_title="", yaxis_title="Players")
            st.plotly_chart(fig, use_container_width=True)
        with c2:
            fig = px.bar(
                by_position, x="category", y=["goals_per90", "assists_per90"],
                barmode="group", title="Goals & assists per 90 min, by position",
                color_discrete_sequence=[PRIMARY, ACCENT],
            )
            fig.update_layout(xaxis_title="", yaxis_title="Per 90 minutes", legend_title="")
            st.plotly_chart(fig, use_container_width=True)
        st.dataframe(by_position, use_container_width=True, hide_index=True)

with tab2:
    if by_category.empty:
        st.info("No data for the current filter selection.")
    else:
        c1, c2 = st.columns(2)
        with c1:
            fig = px.bar(
                by_category, x="category", y="n_players",
                title="Players by registration category", color_discrete_sequence=[PRIMARY],
            )
            fig.update_layout(xaxis_title="", yaxis_title="Players")
            st.plotly_chart(fig, use_container_width=True)
        with c2:
            fig = px.bar(
                by_category, x="category", y="pass_accuracy_pct",
                title="Pass accuracy % by registration category", color_discrete_sequence=[ACCENT],
            )
            fig.update_layout(xaxis_title="", yaxis_title="Pass accuracy %")
            st.plotly_chart(fig, use_container_width=True)
        st.dataframe(by_category, use_container_width=True, hide_index=True)
        n_null_category = int(kpis["total_players"]) - int(by_category["n_players"].sum())
        if n_null_category > 0:
            st.caption(
                f"{n_null_category} match-stat player identities could not be confidently "
                "linked to a roster record and therefore have no roster-derived player "
                "category (see the Data Quality section below for the full match-rate breakdown)."
            )

avg_age, sql_avg_age = q.get_avg_age_by_category(con, filters)
st.subheader("Average age by registration category")
if avg_age.empty:
    st.info("No data for the current filter selection.")
else:
    cols = st.columns(len(avg_age))
    for col, (_, row) in zip(cols, avg_age.iterrows()):
        col.metric(row["category"], f"{row['avg_age']:.1f} yrs", f"{int(row['n_players'])} players")

st.divider()

# ---------------------------------------------------------------------------
# Player performance
# ---------------------------------------------------------------------------
st.header("Player Performance")
metric_col = st.selectbox(
    "Rank players by", list(q.METRIC_LABELS.keys()), format_func=lambda c: q.METRIC_LABELS[c]
)
leaderboard, sql_leaderboard = q.get_leaderboard(con, filters, metric_col, limit=10)
if leaderboard.empty:
    st.info("No player-match records for the current filter selection.")
else:
    display = leaderboard.rename(
        columns={
            "player_name": "Player", "position": "Position", "player_category": "Category",
            "team_name": "Team", "metric_total": q.METRIC_LABELS[metric_col],
            "total_minutes": "Minutes", "matches_played": "Matches",
        }
    )
    st.dataframe(display, use_container_width=True, hide_index=True)
    st.caption(
        "Ranking includes only players with recorded minutes in the current filter selection; "
        "players present only in the roster with no match data are excluded from this table."
    )

st.divider()

# ---------------------------------------------------------------------------
# Data quality / pipeline summary
# ---------------------------------------------------------------------------
st.header("Data Quality / Pipeline Summary")
dq = q.get_data_quality_summary()
if not dq:
    st.info("Transform log not found -- run the pipeline to generate it.")
else:
    dq1, dq2, dq3 = st.columns(3)
    with dq1:
        st.markdown("**Roster (Players.xlsx)**")
        rd = dq.get("roster_dedupe", {})
        st.write(f"Raw rows: {rd.get('rows_in', '—')}")
        st.write(f"Exact duplicates dropped: {rd.get('exact_duplicate_rows_dropped', '—')}")
        st.write(f"Rows after cleaning: {rd.get('rows_out', '—')}")
    with dq2:
        st.markdown("**Player identity matching**")
        pm = dq.get("player_matching", {})
        total = pm.get("stats_identities_total")
        matched = pm.get("matched_to_roster")
        unmatched = pm.get("unmatched")
        st.write(f"Identities in match-stats source: {total if total is not None else '—'}")
        st.write(f"Matched to roster: {matched if matched is not None else '—'}")
        st.write(f"Unmatched (kept, not dropped): {unmatched if unmatched is not None else '—'}")
        if matched is not None and total:
            rate = matched / total * 100
            st.write(f"**Stats identity → roster match rate: {matched} / {total} ({rate:.1f}%)**")
    with dq3:
        st.markdown("**Match & stats volume**")
        m = dq.get("matches", {})
        pms = dq.get("player_match_stats", {})
        st.write(f"Matches loaded: {m.get('n_matches', '—')}")
        st.write(f"Raw stat-event rows: {pms.get('raw_event_rows', '—')}")
        st.write(f"Player-match fact rows: {pms.get('wide_fact_rows', '—')}")
    st.caption(
        "Unmatched player identities are intentionally kept in the `players` table rather than "
        "silently dropped -- see the project README for the full matching-logic writeup."
    )
    if dq.get("player_matching") and dq.get("roster_dedupe"):
        roster_out = dq["roster_dedupe"].get("rows_out")
        matched = dq["player_matching"].get("matched_to_roster")
        unmatched = dq["player_matching"].get("unmatched")
        total_players = int(kpis["total_players"])
        if roster_out is not None and matched is not None and unmatched is not None:
            roster_only = roster_out - matched
            st.caption(
                f"Reconciliation: {roster_out:,} deduplicated roster players = "
                f"{matched:,} matched to stats + {roster_only:,} roster-only (no stats match). "
                f"{roster_out:,} roster players + {unmatched:,} stats-only unmatched identities "
                f"= {total_players:,} total rows in the final `players` table. "
                f"The 68.9%-style match rate above uses {dq['player_matching'].get('stats_identities_total')} "
                f"as its denominator, **not** the {total_players:,} total player records."
            )

st.divider()

# ---------------------------------------------------------------------------
# Key insights (computed, not hard-coded)
# ---------------------------------------------------------------------------
st.header("Key Insights")
insights = []
if not by_position.empty and by_position["goals_per90"].notna().any():
    top = by_position.sort_values("goals_per90", ascending=False).iloc[0]
    insights.append(f"**{top['category']}** has the highest scoring output at {top['goals_per90']:.3f} goals per 90 minutes.")
if not by_position.empty and by_position["assists_per90"].notna().any():
    top = by_position.sort_values("assists_per90", ascending=False).iloc[0]
    insights.append(f"**{top['category']}** leads in creativity with {top['assists_per90']:.3f} assists per 90 minutes.")
if not by_category.empty:
    top = by_category.sort_values("n_players", ascending=False).iloc[0]
    insights.append(f"**{top['category']}** is the largest registration category, with {int(top['n_players'])} players.")
if not by_category.empty and by_category["goals_per90"].notna().any():
    top = by_category.sort_values("goals_per90", ascending=False).iloc[0]
    insights.append(f"By registration category, **{top['category']}** players post the highest goals per 90 ({top['goals_per90']:.3f}).")
if not leaderboard.empty:
    top = leaderboard.iloc[0]
    insights.append(
        f"**{top['player_name']}** ({top['position'] or 'position n/a'}, {top['team_name'] or 'team n/a'}) "
        f"leads on {q.METRIC_LABELS[metric_col].lower()} within the current filter selection."
    )

if insights:
    for line in insights[:5]:
        st.markdown(f"- {line}")
else:
    st.info("Not enough data in the current filter selection to generate insights.")

st.divider()

# ---------------------------------------------------------------------------
# SQL transparency
# ---------------------------------------------------------------------------
with st.expander("View SQL"):
    st.markdown("**Player category analysis -- by position**")
    st.code(sql_position, language="sql")
    st.markdown("**Player category analysis -- by registration category**")
    st.code(sql_category, language="sql")
    st.markdown("**Average age by registration category**")
    st.code(sql_avg_age, language="sql")
    st.markdown("**Squad composition**")
    st.code(sql_composition, language="sql")
    st.markdown("**Player performance leaderboard**")
    st.code(sql_leaderboard, language="sql")

"""
app.py - Streamlit GUI for the Volleyball Historical Statistics Database (real MySQL schema).

Run:  streamlit run app.py
Set the connection in DB_URL below, or with the environment variable VOLLEY_DB_URL.
Pages: Overview | Team Rankings | Player Performance | Head-to-Head |
       Top Players | Five-Set Matches | Manage Matches (add / edit / delete)
"""
import os
from datetime import datetime, time
from typing import Optional

import altair as alt
import pandas as pd
import streamlit as st
from sqlalchemy import create_engine, text

import match_logic as ml


# --- connection -------------------------------------------------------------
# Replace USER, PASSWORD (and keep your own password private).
def _get_db_url() -> str:
    if "VOLLEY_DB_URL" in os.environ:
        return os.environ["VOLLEY_DB_URL"]
    try:
        return st.secrets["VOLLEY_DB_URL"]
    except Exception:
        return "mysql+pymysql://volley:PASSWORD@localhost/volleyball_db"


DB_URL = _get_db_url()

connect_args = {} if "localhost" in DB_URL else {"ssl": {"check_hostname": False}}
engine = create_engine(DB_URL, pool_pre_ping=True, connect_args=connect_args)


@st.cache_data(show_spinner=False)
def run_query(sql: str, params: Optional[dict] = None) -> pd.DataFrame:
    with engine.connect() as conn:
        return pd.read_sql(text(sql), conn, params=params or {})


# --- read queries (Part I, Q1-Q5) ---------------------------------------------
Q_SEASONS = """
SELECT s.season_id, s.season_name, l.league_name
  FROM Season s JOIN League l ON l.league_id = s.league_id
 ORDER BY l.league_id, s.season_name
"""

# Q1: regular season only (competition_stage = 'Main round'), ties share a rank
Q_RANKING = """
WITH results AS (
  SELECT home_team_id AS team_id,
         CASE WHEN home_sets_won > away_sets_won THEN 1 ELSE 0 END AS win
    FROM `Match` WHERE season_id = :s AND competition_stage = 'Main round'
  UNION ALL
  SELECT away_team_id,
         CASE WHEN away_sets_won > home_sets_won THEN 1 ELSE 0 END
    FROM `Match` WHERE season_id = :s AND competition_stage = 'Main round'
), agg AS (
  SELECT team_id, COUNT(*) AS played, SUM(win) AS wins FROM results GROUP BY team_id
)
SELECT DENSE_RANK() OVER (ORDER BY ROUND(100.0 * a.wins / a.played, 2) DESC, a.wins DESC) AS `rank`,
       st.season_team_name AS team, a.played, a.wins, a.played - a.wins AS losses,
       ROUND(100.0 * a.wins / a.played, 2) AS win_pct
  FROM agg a
  JOIN Season_Team st ON st.team_id = a.team_id AND st.season_id = :s
 ORDER BY `rank`, team
"""

# Q2
Q_PLAYER_SEARCH = """
SELECT player_id, player_name, birthdate FROM Player
 WHERE LOWER(player_name) LIKE :q ORDER BY player_name LIMIT 50
"""
Q_PLAYER_SEASONS = """
SELECT l.league_name, se.season_name, st.season_team_name AS team,
       SUM(s.total_points) AS total_points, SUM(s.attack_points) AS attack_points,
       SUM(s.blocks) AS blocks, SUM(s.aces) AS aces, COUNT(*) AS matches
  FROM Player_Match_Stats s
  JOIN Season se ON se.season_id = s.season_id
  JOIN League l ON l.league_id = se.league_id
  JOIN Season_Team st ON st.season_id = s.season_id AND st.team_id = s.team_id
 WHERE s.player_id = :p
 GROUP BY l.league_id, l.league_name, se.season_id, se.season_name, st.season_team_name
 ORDER BY se.season_name
"""
Q_PLAYER_ROSTER = """
SELECT se.season_name, st.season_team_name AS team, r.shirt_number, r.position
  FROM Player_Team_Season r
  JOIN Season se ON se.season_id = r.season_id
  JOIN Season_Team st ON st.season_id = r.season_id AND st.team_id = r.team_id
 WHERE r.player_id = :p ORDER BY se.season_name
"""

# Q3
Q_LEAGUE_TEAMS = """
SELECT DISTINCT t.team_id, t.team_name
  FROM Team t
  JOIN Season_Team st ON st.team_id = t.team_id
  JOIN Season se ON se.season_id = st.season_id
 WHERE se.league_id = :l
 ORDER BY t.team_name
"""
Q_H2H = """
SELECT m.match_id, m.match_date, se.season_name, m.competition_stage AS stage,
       th.team_name AS home_team, ta.team_name AS away_team,
       m.home_sets_won, m.away_sets_won,
       CASE WHEN m.home_sets_won > m.away_sets_won THEN m.home_team_id ELSE m.away_team_id END AS winner_id
  FROM `Match` m
  JOIN Season se ON se.season_id = m.season_id
  JOIN Team th ON th.team_id = m.home_team_id
  JOIN Team ta ON ta.team_id = m.away_team_id
 WHERE (m.home_team_id = :a AND m.away_team_id = :b)
    OR (m.home_team_id = :b AND m.away_team_id = :a)
 ORDER BY m.match_date
"""
Q_SETS_FOR_MATCHES = """
SELECT match_id, set_number, home_points, away_points FROM Match_Set
 WHERE match_id IN (SELECT match_id FROM `Match` WHERE season_id = :s)
 ORDER BY match_id, set_number
"""
Q_SETS_H2H = """
SELECT ms.match_id, ms.set_number, ms.home_points, ms.away_points
  FROM Match_Set ms JOIN `Match` m ON m.match_id = ms.match_id
 WHERE (m.home_team_id = :a AND m.away_team_id = :b)
    OR (m.home_team_id = :b AND m.away_team_id = :a)
 ORDER BY ms.match_id, ms.set_number
"""

# Q4: top 10 by attack points, with their ranks for attack points, blocks and aces
Q_TOP = """
SELECT * FROM (
  SELECT p.player_name AS player, st.season_team_name AS team,
         SUM(s.attack_points) AS attack_points, SUM(s.blocks) AS blocks, SUM(s.aces) AS aces,
         RANK() OVER (ORDER BY SUM(s.attack_points) DESC) AS attack_rank,
         RANK() OVER (ORDER BY SUM(s.blocks) DESC) AS block_rank,
         RANK() OVER (ORDER BY SUM(s.aces) DESC) AS ace_rank
    FROM Player_Match_Stats s
    JOIN Player p ON p.player_id = s.player_id
    JOIN Season_Team st ON st.season_id = s.season_id AND st.team_id = s.team_id
   WHERE s.season_id = :s
   GROUP BY p.player_id, p.player_name, st.season_team_name
) ranked
 WHERE attack_rank <= 10 ORDER BY attack_rank, player
"""

# Q5
Q_FIVE_BY_SEASON = """
SELECT l.league_name, se.season_name, COUNT(*) AS matches,
       SUM(CASE WHEN m.home_sets_won + m.away_sets_won = 5 THEN 1 ELSE 0 END) AS five_set_matches,
       ROUND(100.0 * SUM(CASE WHEN m.home_sets_won + m.away_sets_won = 5 THEN 1 ELSE 0 END) / COUNT(*), 2) AS five_set_pct
  FROM `Match` m JOIN Season se ON se.season_id = m.season_id JOIN League l ON l.league_id = se.league_id
 GROUP BY l.league_id, l.league_name, se.season_id, se.season_name
 ORDER BY l.league_id, se.season_name
"""
Q_FIVE_LIST = """
SELECT m.match_id, m.match_date, m.competition_stage AS stage,
       th.team_name AS home_team, ta.team_name AS away_team, m.home_sets_won, m.away_sets_won
  FROM `Match` m
  JOIN Team th ON th.team_id = m.home_team_id
  JOIN Team ta ON ta.team_id = m.away_team_id
 WHERE m.season_id = :s AND m.home_sets_won + m.away_sets_won = 5
 ORDER BY m.match_date
"""

# --- queries for the Manage-matches tab ---------------------------------------------
Q_SEASON_TEAMS = """
SELECT team_id, season_team_name FROM Season_Team WHERE season_id = :s ORDER BY season_team_name
"""
Q_STAGES = "SELECT DISTINCT competition_stage FROM `Match` ORDER BY competition_stage"
Q_MATCH_LIST = """
SELECT m.match_id, m.match_date, m.competition_stage AS stage,
       th.team_name AS home_team, ta.team_name AS away_team, m.home_sets_won, m.away_sets_won
  FROM `Match` m
  JOIN Team th ON th.team_id = m.home_team_id
  JOIN Team ta ON ta.team_id = m.away_team_id
 WHERE m.season_id = :s ORDER BY m.match_date, m.match_id
"""
Q_SETS = "SELECT set_number, home_points, away_points FROM Match_Set WHERE match_id = :m ORDER BY set_number"
Q_DELETE_PREVIEW = """
SELECT (SELECT COUNT(*) FROM Match_Set WHERE match_id = :m) AS n_sets,
       (SELECT COUNT(*) FROM Player_Match_Stats WHERE match_id = :m) AS n_stats
"""
TABLES = ["League", "Season", "Team", "Player", "Season_Team", "Player_Team_Season",
          "Match", "Match_Set", "Player_Match_Stats"]


# --- helpers -------------------------------------------------------------
def set_strings(df_sets: pd.DataFrame) -> dict:
    """match_id -> '25-20, 23-25, ...' built from Match_Set rows."""
    out = {}
    for mid, g in df_sets.groupby("match_id"):
        out[int(mid)] = ", ".join(f"{int(h)}-{int(a)}" for h, a in zip(g.home_points, g.away_points))
    return out


def set_inputs(n_sets, key, defaults=None):
    sets = []
    for i in range(1, n_sets + 1):
        d_home, d_away = defaults[i - 1] if defaults and i <= len(defaults) else (25, 20)
        c1, c2 = st.columns(2)
        hp = c1.number_input(f"Set {i} - home points", 0, 60, int(d_home), key=f"{key}_h{i}")
        ap = c2.number_input(f"Set {i} - away points", 0, 60, int(d_away), key=f"{key}_a{i}")
        sets.append((int(hp), int(ap)))
    return sets


def match_label(r) -> str:
    return (f"#{r.match_id}  {str(r.match_date)[:10]}  {r.home_team} vs {r.away_team}  "
            f"({r.home_sets_won}-{r.away_sets_won}, {r.stage})")


def finish(message):
    run_query.clear()
    st.session_state["flash"] = message
    st.rerun()


def show_error(e: Exception):
    st.error(f"The database rejected this change: {e.__class__.__name__}. "
             f"Nothing was saved. Details: {str(e.__cause__ or e)[:300]}")


def highlight_bar_chart(
    df: pd.DataFrame,
    cat_col: str,
    val_col: str,
    val_title: str,
    cat_title: str = "",
    horizontal: bool = False,
    sort_by_val: bool = True,
    height: int = 340,
):
    """Altair bar chart that highlights the highest (green) and lowest (coral) bars,
    with direct value labels so zero-value lows stay clearly visible."""
    data = df[[cat_col, val_col]].copy()
    max_v = data[val_col].max()
    min_v = data[val_col].min()

    def classify(v):
        if v == max_v:
            return "Highest"
        if v == min_v and min_v != max_v:
            return "Lowest"
        return "Standard"

    data["Status"] = data[val_col].apply(classify)
    color_scale = alt.Scale(
        domain=["Highest", "Standard", "Lowest"],
        range=["#10B981", "#64748B", "#EF4444"],
    )
    legend_cfg = alt.Legend(title=None, orient="top", values=["Highest", "Lowest"])

    if horizontal:
        y_enc = alt.Y(
            f"{cat_col}:N",
            sort="-x" if sort_by_val else None,
            title=cat_title,
            axis=alt.Axis(labelLimit=0),
        )
        x_enc = alt.X(f"{val_col}:Q", title=val_title)
        bars = (
            alt.Chart(data)
            .mark_bar(cornerRadiusEnd=6)
            .encode(
                x=x_enc,
                y=y_enc,
                color=alt.Color("Status:N", scale=color_scale, legend=legend_cfg),
                tooltip=[cat_col, alt.Tooltip(val_col, title=val_title), "Status"],
            )
        )
        labels = (
            alt.Chart(data)
            .mark_text(align="left", dx=6, fontWeight="bold")
            .encode(
                x=x_enc,
                y=y_enc,
                text=alt.Text(f"{val_col}:Q"),
                color=alt.Color("Status:N", scale=color_scale, legend=None),
            )
        )
        chart = (bars + labels).properties(height=max(height, len(data) * 32))
    else:
        x_enc = alt.X(
            f"{cat_col}:N",
            sort="-y" if sort_by_val else None,
            title=cat_title,
            axis=alt.Axis(labelAngle=-35, labelLimit=0),
        )
        y_enc = alt.Y(f"{val_col}:Q", title=val_title)
        bars = (
            alt.Chart(data)
            .mark_bar(cornerRadiusTopLeft=6, cornerRadiusTopRight=6)
            .encode(
                x=x_enc,
                y=y_enc,
                color=alt.Color("Status:N", scale=color_scale, legend=legend_cfg),
                tooltip=[cat_col, alt.Tooltip(val_col, title=val_title), "Status"],
            )
        )
        labels = (
            alt.Chart(data)
            .mark_text(align="center", dy=-8, fontWeight="bold")
            .encode(
                x=x_enc,
                y=y_enc,
                text=alt.Text(f"{val_col}:Q"),
                color=alt.Color("Status:N", scale=color_scale, legend=None),
            )
        )
        chart = (bars + labels).properties(height=height)

    st.altair_chart(chart, use_container_width=True)


# --- page config & modern theme-aware styling ---------------------------------
st.set_page_config(
    page_title="Volleyball Historical Statistics",
    layout="wide",
    initial_sidebar_state="auto",
)

PAGES = [
    ("Overview", ":material/dashboard:", "Overview"),
    ("Team Rankings", ":material/emoji_events:", "Team Rankings"),
    ("Player Performance", ":material/trending_up:", "Player Performance"),
    ("Head-to-Head", ":material/compare_arrows:", "Head-to-Head"),
    ("Top Players", ":material/star:", "Top Players"),
    ("Five-Set Matches", ":material/sports_volleyball:", "Five-Set Matches"),
    ("Manage Matches", ":material/edit_calendar:", "Manage Matches"),
]
PAGE_KEYS = [p[0] for p in PAGES]

if "page" not in st.session_state:
    st.session_state["page"] = "Overview"
if "mini_sidebar" not in st.session_state:
    st.session_state["mini_sidebar"] = False

is_mini = st.session_state["mini_sidebar"]
sidebar_width = "82px" if is_mini else "270px"
btn_align = "center" if is_mini else "flex-start"

st.markdown(f"""
<style>
    /* Tighter main page spacing */
    .block-container {{
        padding-top: 1rem;
        padding-bottom: 2rem;
    }}

    /* Remove the empty header box at the top of the sidebar */
    div[data-testid="stSidebarHeader"] {{
        display: none !important;
    }}

    /* Pull sidebar content up to the top */
    div[data-testid="stSidebarUserContent"] {{
        padding-top: 1rem !important;
    }}

    /* DESKTOP ONLY: keep custom collapsible icon-rail sidebar & hide mobile nav */
    @media (min-width: 769px) {{
        section[data-testid="stSidebar"] {{
            min-width: {sidebar_width} !important;
            max-width: {sidebar_width} !important;
            transition: all 0.2s ease-in-out;
        }}
        div[data-testid="stSidebarCollapseButton"],
        button[data-testid="stSidebarCollapseButton"],
        div[data-testid="collapsedControl"],
        section[data-testid="stSidebar"] button[kind="headerNoPadding"] {{
            display: none !important;
        }}
        .st-key-mobile_nav {{
            display: none !important;
        }}
    }}

    /* MOBILE ONLY: hide sidebar, show top dropdown, tighten padding */
    @media (max-width: 768px) {{
        section[data-testid="stSidebar"],
        div[data-testid="collapsedControl"],
        div[data-testid="stSidebarCollapseButton"],
        button[data-testid="stSidebarCollapseButton"] {{
            display: none !important;
        }}
        .block-container {{
            padding-top: 1.25rem !important;
            padding-left: 0.75rem !important;
            padding-right: 0.75rem !important;
        }}
        div[data-testid="stMetricValue"] {{
            font-size: 1.15rem !important;
        }}
    }}

    /* Sidebar nav buttons */
    section[data-testid="stSidebar"] .stButton > button {{
        justify-content: {btn_align};
        padding: 0.65rem 0.85rem;
        border-radius: 10px;
        font-size: 0.95rem;
        transition: all 0.18s ease;
    }}

    /* Inactive nav buttons: clean & flat until hovered */
    section[data-testid="stSidebar"] .stButton > button[kind="secondary"] {{
        border: 1px solid transparent;
        background-color: transparent;
    }}
    section[data-testid="stSidebar"] .stButton > button[kind="secondary"]:hover {{
        background-color: rgba(128, 128, 128, 0.12);
    }}

    /* Active (pressed) nav button */
    section[data-testid="stSidebar"] .stButton > button[kind="primary"] {{
        font-weight: 600;
        box-shadow: inset 0 2px 6px rgba(0, 0, 0, 0.18);
    }}

    /* Softer corners & subtle hover lift on metric cards */
    div[data-testid="stVerticalBlockBorderWrapper"] {{
        border-radius: 14px;
        transition: transform 0.2s ease, box-shadow 0.2s ease;
    }}
    div[data-testid="stVerticalBlockBorderWrapper"]:hover {{
        transform: translateY(-2px);
        box-shadow: 0 6px 18px rgba(0, 0, 0, 0.08);
    }}

    /* Force full text wrapping inside metric cards (no "..." truncation) */
    div[data-testid="stMetricValue"],
    div[data-testid="stMetricValue"] > div,
    div[data-testid="stMetricLabel"],
    div[data-testid="stMetricLabel"] > div,
    div[data-testid="stMetricDelta"],
    div[data-testid="stMetricDelta"] > div {{
        white-space: normal !important;
        overflow: visible !important;
        text-overflow: clip !important;
        word-break: break-word !important;
        line-height: 1.25 !important;
    }}
    div[data-testid="stMetricValue"] {{
        font-size: 1.3rem !important;
    }}

    /* Modern rounded buttons in main area */
    .stButton > button, .stDownloadButton > button {{
        border-radius: 10px;
        font-weight: 500;
    }}
</style>
""", unsafe_allow_html=True)

st.title("Volleyball Historical Statistics")
st.caption("German first-division volleyball, men and women, 2013/14 to 2018/19 "
           "(source: volleystat R package, CC0).")

# Mobile-only top navigation (hidden on desktop via CSS)
with st.container(key="mobile_nav"):
    mobile_page = st.selectbox(
        "Navigate",
        PAGE_KEYS,
        index=PAGE_KEYS.index(st.session_state["page"]),
        key="mobile_nav_select",
        label_visibility="collapsed",
    )
    if mobile_page != st.session_state["page"]:
        st.session_state["page"] = mobile_page
        st.rerun()

try:
    seasons = run_query(Q_SEASONS)
except Exception as e:  # connection problem
    st.error("Cannot connect to the database. Check DB_URL in app.py and that MySQL is running.")
    st.exception(e)
    st.stop()

season_label = {int(r.season_id): f"{r.league_name} {r.season_name}" for r in seasons.itertuples()}
season_ids = list(season_label)

with st.sidebar:
    # Top-right << / >> toggle button (replaces Streamlit's default collapse arrow)
    if is_mini:
        if st.button(
            ":material/keyboard_double_arrow_right:",
            key="toggle_sidebar",
            use_container_width=True,
            type="secondary",
            help="Expand sidebar",
        ):
            st.session_state["mini_sidebar"] = False
            st.rerun()
    else:
        _, col_toggle = st.columns([4, 1])
        with col_toggle:
            if st.button(
                ":material/keyboard_double_arrow_left:",
                key="toggle_sidebar",
                use_container_width=True,
                type="secondary",
                help="Collapse sidebar",
            ):
                st.session_state["mini_sidebar"] = True
                st.rerun()

        st.markdown(
            """
            <div style="text-align: center; padding: 0.2rem 0 0.25rem 0;">
                <div style="font-size: 1.5rem; font-weight: 700; letter-spacing: -0.02em; line-height: 1.2;">
                    Volleyball Stats DB
                </div>
                <div style="font-size: 0.8rem; opacity: 0.7; margin-top: 0.3rem;">
                    German Bundesliga · 2013/14–2018/19
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    st.divider()

    for key, icon, title in PAGES:
        is_active = st.session_state["page"] == key
        label = icon if is_mini else f"{icon}  {title}"
        if st.button(
            label,
            key=f"nav_{key}",
            use_container_width=True,
            type="primary" if is_active else "secondary",
            help=title if is_mini else None,
        ):
            st.session_state["page"] = key
            st.rerun()

    if not is_mini:
        st.divider()
        st.caption(f"**Seasons loaded:** {len(season_ids)}")
        st.caption("**Source:** volleystat (CC0)")

page = st.session_state["page"]


# ---------------- Overview ----------------
if page == "Overview":
    st.subheader("Database overview")
    st.caption("Live record counts across all 9 normalized tables in MySQL")
    counts = {t: int(run_query(f"SELECT COUNT(*) AS n FROM `{t}`").n[0]) for t in TABLES}
    cols = st.columns(3)
    for i, (t, n) in enumerate(counts.items()):
        with cols[i % 3]:
            with st.container(border=True):
                st.metric(t.replace("_", " "), f"{n:,}")

    st.divider()
    st.markdown("#### Matches recorded per season")
    by_season = run_query(Q_FIVE_BY_SEASON)
    if not by_season.empty:
        by_season["label"] = (
            by_season.league_name.str.replace("Volleyball Bundesliga ", "", regex=False)
            + " "
            + by_season.season_name
        )
        highlight_bar_chart(
            by_season,
            cat_col="label",
            val_col="matches",
            val_title="Matches Played",
            horizontal=False,
            sort_by_val=False,
        )

# ---------------- Q1: Team Rankings ----------------
elif page == "Team Rankings":
    st.subheader("Team rankings by regular-season win percentage")
    st.caption("Compares every team's win-loss record in regular-season matches")
    s = st.selectbox("League and season", season_ids, format_func=season_label.get, index=len(season_ids) - 1)
    df = run_query(Q_RANKING, {"s": int(s)})
    if df.empty:
        st.info("No regular-season matches found for this season.")
    else:
        best = df.iloc[0]
        worst = df.iloc[-1]
        c1, c2, c3 = st.columns(3)
        c1.container(border=True).metric(
            "Best Team (Rank #1)",
            best["team"],
            f"{best['win_pct']:.1f}% ({int(best['wins'])}W - {int(best['losses'])}L)",
        )
        c2.container(border=True).metric(
            "Lowest Ranked Team",
            worst["team"],
            f"{worst['win_pct']:.1f}% ({int(worst['wins'])}W - {int(worst['losses'])}L)",
            delta_color="inverse",
        )
        c3.container(border=True).metric(
            "Teams Competing",
            f"{len(df)}",
            f"Avg Win %: {df['win_pct'].mean():.1f}%",
            delta_color="off",
        )

        st.dataframe(
            df,
            hide_index=True,
            use_container_width=True,
            column_config={
                "rank": st.column_config.NumberColumn("Rank", format="#%d"),
                "team": st.column_config.TextColumn("Team", width="large"),
                "played": "Played",
                "wins": "Wins",
                "losses": "Losses",
                "win_pct": st.column_config.ProgressColumn(
                    "Win %", format="%.1f%%", min_value=0, max_value=100
                ),
            },
        )
        st.markdown("#### Win percentage by team")
        highlight_bar_chart(
            df,
            cat_col="team",
            val_col="win_pct",
            val_title="Win Percentage (%)",
            horizontal=True,
            sort_by_val=True,
        )
        st.download_button("Download CSV", df.to_csv(index=False), "team_rankings.csv", "text/csv")
        st.caption("Regular-season matches only, ranked by win percentage and then wins; ties share a rank. "
                   "This is not the official Bundesliga points table.")

# ---------------- Q2: Player Performance ----------------
elif page == "Player Performance":
    st.subheader("Player performance across seasons")
    st.caption("Tracks a player's scoring output and team/roster history across all recorded seasons.")
    q = st.text_input("Search player name", "Kromm")
    if q.strip():
        found = run_query(Q_PLAYER_SEARCH, {"q": f"%{q.strip().lower()}%"})
        if found.empty:
            st.info("No player found.")
        else:
            labels = {int(r.player_id): f"{r.player_name} (born {r.birthdate})" for r in found.itertuples()}
            pid = st.selectbox("Player", list(labels), format_func=labels.get)
            perf = run_query(Q_PLAYER_SEASONS, {"p": int(pid)})

            tab1, tab2 = st.tabs(["Season Totals & Trend", "Roster History"])
            with tab1:
                if perf.empty:
                    st.info("No match statistics recorded for this player.")
                else:
                    season_agg = perf.groupby("season_name", as_index=False)[
                        ["total_points", "attack_points", "blocks", "aces", "matches"]
                    ].sum()
                    best_s = season_agg.loc[season_agg["total_points"].idxmax()]
                    worst_s = season_agg.loc[season_agg["total_points"].idxmin()]

                    c1, c2, c3 = st.columns(3)
                    c1.container(border=True).metric(
                        "Career Total Points",
                        f"{int(season_agg['total_points'].sum()):,}",
                        f"{int(season_agg['matches'].sum())} matches played",
                        delta_color="off",
                    )
                    c2.container(border=True).metric(
                        "Best Season",
                        best_s["season_name"],
                        f"{int(best_s['total_points'])} pts",
                    )
                    c3.container(border=True).metric(
                        "Lowest Season",
                        worst_s["season_name"],
                        f"{int(worst_s['total_points'])} pts",
                        delta_color="inverse" if len(season_agg) > 1 else "off",
                    )

                    st.dataframe(
                        perf,
                        hide_index=True,
                        use_container_width=True,
                        column_config={
                            "league_name": "League",
                            "season_name": "Season",
                            "team": st.column_config.TextColumn("Team", width="large"),
                            "total_points": "Total Points",
                            "attack_points": "Attack Points",
                            "blocks": "Blocks",
                            "aces": "Aces",
                            "matches": "Matches",
                        },
                    )
                    if len(season_agg) > 1:
                        st.markdown("#### Total points by season (best vs. lowest highlighted)")
                        highlight_bar_chart(
                            season_agg,
                            cat_col="season_name",
                            val_col="total_points",
                            val_title="Total Points",
                            horizontal=False,
                            sort_by_val=False,
                            height=280,
                        )
                        st.markdown("#### Scoring breakdown trend across seasons")
                        chart_df = season_agg.set_index("season_name")[
                            ["total_points", "attack_points", "blocks", "aces"]
                        ]
                        st.line_chart(chart_df)
            with tab2:
                st.dataframe(
                    run_query(Q_PLAYER_ROSTER, {"p": int(pid)}),
                    hide_index=True,
                    use_container_width=True,
                    column_config={
                        "season_name": "Season",
                        "team": st.column_config.TextColumn("Team", width="large"),
                        "shirt_number": "Shirt #",
                        "position": "Position",
                    },
                )
            st.caption("Absence of a season does not mean zero points: some statistics records are incomplete.")

# ---------------- Q3: Head-to-Head ----------------
elif page == "Head-to-Head":
    st.subheader("Head-to-head history")
    st.caption("Shows every historical matchup between two teams across regular season and playoffs.")
    leagues = run_query("SELECT league_id, league_name FROM League ORDER BY league_id")
    lname = dict(zip(leagues.league_id, leagues.league_name))
    lg = st.selectbox("League", list(lname), format_func=lname.get)
    teams = run_query(Q_LEAGUE_TEAMS, {"l": int(lg)})
    tname = dict(zip(teams.team_id, teams.team_name))
    c1, c2 = st.columns(2)
    a = c1.selectbox("Team A", list(tname), format_func=tname.get, key="h2h_a")
    b = c2.selectbox("Team B", list(tname), index=min(1, len(tname) - 1), format_func=tname.get, key="h2h_b")
    if a == b:
        st.warning("Pick two different teams.")
    else:
        df = run_query(Q_H2H, {"a": int(a), "b": int(b)})
        if df.empty:
            st.error("These two teams have NO recorded matches against each other.")
        else:
            sets_df = run_query(Q_SETS_H2H, {"a": int(a), "b": int(b)})
            df["set_scores"] = df.match_id.map(set_strings(sets_df))
            wins_a = int((df.winner_id == a).sum())
            wins_b = len(df) - wins_a

            if wins_a > wins_b:
                st.success(f"**Series Leader:** {tname[a]} leads {wins_a}–{wins_b} ({100.0 * wins_a / len(df):.1f}% win rate).")
            elif wins_b > wins_a:
                st.success(f"**Series Leader:** {tname[b]} leads {wins_b}–{wins_a} ({100.0 * wins_b / len(df):.1f}% win rate).")
            else:
                st.info(f"**Series Tied:** Both teams have {wins_a} wins each.")

            m1, m2, m3 = st.columns(3)
            m1.container(border=True).metric("Total Matches", len(df))
            m2.container(border=True).metric(f"{tname[a]} Wins", wins_a, f"{100.0 * wins_a / len(df):.1f}%", delta_color="off")
            m3.container(border=True).metric(f"{tname[b]} Wins", wins_b, f"{100.0 * wins_b / len(df):.1f}%", delta_color="off")

            st.markdown("#### Match outcome breakdown (set margins)")
            margins_df = (
                df.apply(lambda r: f"3-{min(int(r.home_sets_won), int(r.away_sets_won))}", axis=1)
                .value_counts()
                .reindex(["3-0", "3-1", "3-2"], fill_value=0)
                .reset_index()
            )
            margins_df.columns = ["Margin", "Matches"]
            highlight_bar_chart(
                margins_df,
                cat_col="Margin",
                val_col="Matches",
                val_title="Matches",
                horizontal=False,
                sort_by_val=False,
                height=260,
            )

            st.dataframe(
                df.drop(columns=["match_id", "winner_id"]),
                hide_index=True,
                use_container_width=True,
                column_config={
                    "match_date": st.column_config.DatetimeColumn("Date", format="YYYY-MM-DD"),
                    "season_name": "Season",
                    "stage": "Stage",
                    "home_team": st.column_config.TextColumn("Home Team", width="medium"),
                    "away_team": st.column_config.TextColumn("Away Team", width="medium"),
                    "home_sets_won": "Home Sets",
                    "away_sets_won": "Away Sets",
                    "set_scores": "Set Scores",
                },
            )

# ---------------- Q4: Top Players ----------------
elif page == "Top Players":
    st.subheader("Top 10 players by attack points")
    st.caption("Highlights the season's top 10 attackers alongside their league-wide ranks in blocks and aces.")
    s = st.selectbox("League and season", season_ids, format_func=season_label.get, index=len(season_ids) - 1)
    df = run_query(Q_TOP, {"s": int(s)})
    if df.empty:
        st.info("No player statistics found for this season.")
    else:
        top_atk = df.iloc[0]
        top_blk = df.loc[df["blocks"].idxmax()]
        top_ace = df.loc[df["aces"].idxmax()]

        c1, c2, c3 = st.columns(3)
        c1.container(border=True).metric(
            "#1 Attacker",
            top_atk["player"],
            f"{int(top_atk['attack_points'])} attack pts",
        )
        c2.container(border=True).metric(
            "Top Blocker (in Top 10)",
            top_blk["player"],
            f"{int(top_blk['blocks'])} blocks (Rank #{int(top_blk['block_rank'])})",
        )
        c3.container(border=True).metric(
            "Top Server (in Top 10)",
            top_ace["player"],
            f"{int(top_ace['aces'])} aces (Rank #{int(top_ace['ace_rank'])})",
        )

        st.dataframe(
            df,
            hide_index=True,
            use_container_width=True,
            column_config={
                "player": st.column_config.TextColumn("Player", width="medium"),
                "team": st.column_config.TextColumn("Team", width="large"),
                "attack_points": "Attack Points",
                "blocks": "Blocks",
                "aces": "Aces",
                "attack_rank": st.column_config.NumberColumn("Attack Rank", format="#%d"),
                "block_rank": st.column_config.NumberColumn("Block Rank", format="#%d"),
                "ace_rank": st.column_config.NumberColumn("Ace Rank", format="#%d"),
            },
        )
        st.markdown("#### Attack points comparison (Top 10)")
        highlight_bar_chart(
            df,
            cat_col="player",
            val_col="attack_points",
            val_title="Attack Points",
            horizontal=True,
            sort_by_val=True,
        )
        st.download_button("Download CSV", df.to_csv(index=False), "top_players.csv", "text/csv")

# ---------------- Q5: Five-Set Matches ----------------
elif page == "Five-Set Matches":
    st.subheader("Five-set matches")
    st.caption("Identifies the closest matches that went to a deciding 5th set and compares rates across seasons.")
    by = run_query(Q_FIVE_BY_SEASON)
    by["label"] = by.league_name.str.replace("Volleyball Bundesliga ", "", regex=False) + " " + by.season_name
    total_five = int(by.five_set_matches.sum())
    total_matches = int(by.matches.sum())
    pct_overall = (100.0 * total_five / total_matches) if total_matches else 0.0

    m1, m2, m3, m4 = st.columns(4)
    m1.container(border=True).metric("Five-Set Matches Overall", f"{total_five:,} of {total_matches:,}")
    m2.container(border=True).metric("Overall Share", f"{pct_overall:.1f}%")
    if not by.empty:
        highest = by.loc[by["five_set_pct"].idxmax()]
        lowest = by.loc[by["five_set_pct"].idxmin()]
        m3.container(border=True).metric(
            "Highest 5-Set Rate",
            highest["label"],
            f"{highest['five_set_pct']:.1f}% ({int(highest['five_set_matches'])} matches)",
        )
        m4.container(border=True).metric(
            "Lowest 5-Set Rate",
            lowest["label"],
            f"{lowest['five_set_pct']:.1f}% ({int(lowest['five_set_matches'])} matches)",
            delta_color="inverse",
        )

    tab1, tab2 = st.tabs(["Season Breakdown", "Match List"])
    with tab1:
        st.markdown("#### Five-set match percentage by season")
        highlight_bar_chart(
            by,
            cat_col="label",
            val_col="five_set_pct",
            val_title="Five-Set Share (%)",
            horizontal=False,
            sort_by_val=False,
        )
        st.dataframe(
            by.drop(columns=["label"]),
            hide_index=True,
            use_container_width=True,
            column_config={
                "league_name": "League",
                "season_name": "Season",
                "matches": "Total Matches",
                "five_set_matches": "Five-Set Matches",
                "five_set_pct": st.column_config.ProgressColumn(
                    "Five-Set %", format="%.1f%%", min_value=0, max_value=100
                ),
            },
        )
    with tab2:
        s = st.selectbox("Show the matches of", season_ids, format_func=season_label.get, index=len(season_ids) - 1)
        lst = run_query(Q_FIVE_LIST, {"s": int(s)})
        lst["set_scores"] = lst.match_id.map(set_strings(run_query(Q_SETS_FOR_MATCHES, {"s": int(s)})))
        st.dataframe(
            lst.drop(columns=["match_id"]),
            hide_index=True,
            use_container_width=True,
            column_config={
                "match_date": st.column_config.DatetimeColumn("Date", format="YYYY-MM-DD"),
                "stage": "Stage",
                "home_team": st.column_config.TextColumn("Home Team", width="medium"),
                "away_team": st.column_config.TextColumn("Away Team", width="medium"),
                "home_sets_won": "Home Sets",
                "away_sets_won": "Away Sets",
                "set_scores": "Set Scores",
            },
        )

# ---------------- Manage Matches (CRUD) ----------------
else:
    st.subheader("Manage matches")
    st.caption("Add, edit, or delete matches and their set scores using validated atomic transactions.")
    if "flash" in st.session_state:
        st.success(st.session_state.pop("flash"))
    action = st.radio("Action", ["Add a match", "Edit a match", "Delete a match"], horizontal=True)
    season = st.selectbox("League and season", season_ids, format_func=season_label.get,
                          index=len(season_ids) - 1, key="mg_season")

    if action == "Add a match":
        teams = run_query(Q_SEASON_TEAMS, {"s": int(season)})
        tname = dict(zip(teams.team_id, teams.season_team_name))
        stages = run_query(Q_STAGES).competition_stage.tolist()
        c1, c2 = st.columns(2)
        home = c1.selectbox("Home team", list(tname), format_func=tname.get, key="add_home")
        away = c2.selectbox("Away team", list(tname), index=min(1, len(tname) - 1),
                            format_func=tname.get, key="add_away")
        c3, c4, c5 = st.columns(3)
        day = c3.date_input("Match date", key="add_day")
        clock = c4.time_input("Start time", time(18, 0), key="add_time")
        stage = c5.selectbox("Competition stage", stages, key="add_stage")
        n_sets = st.radio("Number of sets played", [3, 4, 5], horizontal=True, key="add_n")
        sets = set_inputs(n_sets, "add")
        hw, aw, errors = ml.summarize_sets(sets)
        if home == away:
            errors.append("Home and away team must be different.")
        st.write(f"Result: **{hw} - {aw}** (home - away), calculated from the set scores.")
        for e in errors:
            st.error(e)
        if st.button("Save match", disabled=bool(errors)):
            try:
                with engine.begin() as conn:       # one transaction: all rows or none
                    mid = int(conn.execute(text(ml.SQL_NEXT_MATCH_ID)).scalar())
                    src = int(conn.execute(text(ml.SQL_NEXT_SOURCE_ID), {"season_id": int(season)}).scalar())
                    conn.execute(text(ml.SQL_INSERT_MATCH), {
                        "match_id": mid, "season_id": int(season), "source_match_id": src,
                        "home": int(home), "away": int(away), "stage": stage, "hw": hw, "aw": aw,
                        "match_date": datetime.combine(day, clock).strftime("%Y-%m-%d %H:%M:%S")})
                    for k, (hp, ap) in enumerate(sets, start=1):
                        conn.execute(text(ml.SQL_INSERT_SET),
                                     {"match_id": mid, "set_number": k, "hp": hp, "ap": ap})
            except Exception as e:
                show_error(e)
            else:
                finish(f"Match #{mid} saved.")
    else:
        matches = run_query(Q_MATCH_LIST, {"s": int(season)})
        if matches.empty:
            st.info("No matches in this season.")
            st.stop()
        labels = {int(r.match_id): match_label(r) for r in matches.itertuples()}
        match_id = st.selectbox("Match", list(labels), format_func=labels.get, key="mg_match")
        row = matches[matches.match_id == match_id].iloc[0]

        if action == "Edit a match":
            old = run_query(Q_SETS, {"m": int(match_id)})
            stages = run_query(Q_STAGES).competition_stage.tolist()
            ts = pd.to_datetime(row.match_date)
            c1, c2, c3 = st.columns(3)
            day = c1.date_input("Match date", ts.date(), key=f"ed_day{match_id}")
            clock = c2.time_input("Start time", ts.time(), key=f"ed_time{match_id}")
            stage = c3.selectbox("Competition stage", stages, index=stages.index(row.stage),
                                 key=f"ed_stage{match_id}")
            st.caption("Teams and the number of sets stay the same; change the date, stage or scores.")
            sets = set_inputs(len(old), f"edit{match_id}", list(zip(old.home_points, old.away_points)))
            hw, aw, errors = ml.summarize_sets(sets)
            st.write(f"New result: **{hw} - {aw}**")
            for e in errors:
                st.error(e)
            if st.button("Save changes", disabled=bool(errors)):
                try:
                    with engine.begin() as conn:
                        conn.execute(text(ml.SQL_UPDATE_MATCH), {
                            "match_id": int(match_id), "stage": stage, "hw": hw, "aw": aw,
                            "match_date": datetime.combine(day, clock).strftime("%Y-%m-%d %H:%M:%S")})
                        for k, (hp, ap) in enumerate(sets, start=1):
                            conn.execute(text(ml.SQL_UPDATE_SET), {
                                "match_id": int(match_id), "set_number": k, "hp": hp, "ap": ap})
                except Exception as e:
                    show_error(e)
                else:
                    finish(f"Match #{match_id} updated.")
        else:
            prev = run_query(Q_DELETE_PREVIEW, {"m": int(match_id)}).iloc[0]
            st.warning(f"Deleting match #{match_id} also deletes its {int(prev.n_sets)} set scores "
                       f"and {int(prev.n_stats)} player statistic rows.")
            sure = st.checkbox("Yes, delete this match permanently", key=f"del_ok{match_id}")
            if st.button("Delete match", disabled=not sure):
                try:
                    with engine.begin() as conn:    # children first, then the match
                        for sql in (ml.SQL_DELETE_STATS, ml.SQL_DELETE_SETS, ml.SQL_DELETE_MATCH):
                            conn.execute(text(sql), {"match_id": int(match_id)})
                except Exception as e:
                    show_error(e)
                else:
                    finish(f"Match #{match_id} deleted.")

from pathlib import Path

import duckdb
import pandas as pd
import streamlit as st

DB_PATH = Path(__file__).resolve().parent / "chelsea.duckdb"

st.set_page_config(page_title="Chelsea Analytics", layout="wide")


# Human-readable display labels. Internal database and calculation names stay unchanged.
LABELS = {
    "gf": "Goals For",
    "ga": "Goals Against",
    "team_xg": "Team xG",
    "xg": "xG",
    "xa": "xA",
    "xgi": "xGI",
    "goals_minus_xg": "Goals - xG",
    "ga_per90": "Goals + Assists / 90",
    "xgi_per90": "xGI / 90",
    "cbi": "Clearances, Blocks & Interceptions",
    "tackles_p90": "Tackles / 90",
    "recoveries_p90": "Recoveries / 90",
    "cbi_p90": "Clearances, Blocks & Interceptions / 90",
    "def_contrib": "Defensive Contributions",
    "def_contrib_p90": "Defensive Contributions / 90",
    "opp": "Opponent",
    "apps": "Appearances",
    "avg_rating": "Average Rating",
    "xg_conceded": "xG Conceded",
    "cum_saves": "Cumulative Saves",
    "cum_clean_sheets": "Cumulative Clean Sheets",
    "cum_goals_conceded": "Cumulative Goals Conceded",
    "cum_xg_conceded": "Cumulative xG Conceded",
    "cum_goals": "Cumulative Goals",
    "cum_xg": "Cumulative xG",
    "cum_assists": "Cumulative Assists",
    "cum_xa": "Cumulative xA",
    "last3_avg": "3-Match Rolling Average",
    "label": "Player (Opponent)",
}
CHART_BLUES = ["#60A5FA", "#A5D8FF", "#3879E8"]


def display_label(name):
    if name is None:
        return None
    return LABELS.get(name, str(name).replace("_", " ").title())


def display_data(data):
    if isinstance(data, pd.Series):
        data = data.to_frame()
    return data.rename(columns=display_label).rename_axis(display_label(data.index.name))


def display_table(data, **kwargs):
    st.dataframe(display_data(data), **kwargs)


def display_line_chart(data):
    frame = display_data(data)
    colors = CHART_BLUES[:len(frame.columns)]
    st.line_chart(frame, color=colors if len(colors) > 1 else colors[0])


def display_bar_chart(data):
    frame = display_data(data)
    colors = CHART_BLUES[:len(frame.columns)]
    st.bar_chart(frame, color=colors if len(colors) > 1 else colors[0])


@st.cache_data(ttl=60)
def run(sql, params=None):
    # Short-lived read-only connection, so ingest.py / rating.py can still write
    con = duckdb.connect(str(DB_PATH), read_only=True)
    try:
        return con.execute(sql, params or []).df()
    finally:
        con.close()


def table_exists(name):
    out = run(
        "SELECT COUNT(*) AS n FROM information_schema.tables WHERE table_name = ?",
        [name],
    )
    return int(out["n"][0]) > 0


if not DB_PATH.exists():
    st.error("chelsea.duckdb was not found next to app.py. Run ingest.py first.")
    st.stop()

if not table_exists("player_matches"):
    st.error("The database has no match data yet. Run ingest.py first.")
    st.stop()

st.title("Chelsea Analytics")
tab_overview, tab_team, tab_players, tab_ratings, tab_form = st.tabs(
    ["Overview", "Team xG", "Players", "Ratings", "Player Form"]
)

# ---------------------------------------------------------------- Overview
with tab_overview:
    results = run("""
        WITH c AS (SELECT team_id FROM teams WHERE name = 'Chelsea')
        SELECT f.gameweek, t.short_name AS opponent,
               CASE WHEN f.home_team_id = c.team_id THEN 'Home' ELSE 'Away' END AS venue,
               CASE WHEN f.home_team_id = c.team_id THEN f.home_score ELSE f.away_score END AS gf,
               CASE WHEN f.home_team_id = c.team_id THEN f.away_score ELSE f.home_score END AS ga
        FROM fixtures f
        CROSS JOIN c
        JOIN teams t ON t.team_id = CASE WHEN f.home_team_id = c.team_id
                                         THEN f.away_team_id ELSE f.home_team_id END
        WHERE (f.finished OR f.home_score IS NOT NULL) AND (f.home_team_id = c.team_id OR f.away_team_id = c.team_id)
        ORDER BY f.gameweek
    """)
    if results.empty:
        st.info("No finished Chelsea matches yet.")
    else:
        results["result"] = results.apply(
            lambda r: "W" if r["gf"] > r["ga"] else ("D" if r["gf"] == r["ga"] else "L"),
            axis=1,
        )
        won = int((results["result"] == "W").sum())
        drawn = int((results["result"] == "D").sum())
        lost = int((results["result"] == "L").sum())

        c1, c2, c3, c4, c5 = st.columns(5)
        c1.metric("Played", len(results))
        c2.metric("W-D-L", f"{won}-{drawn}-{lost}")
        c3.metric("Points", 3 * won + drawn)
        c4.metric("Goals For", int(results["gf"].sum()))
        c5.metric("Goals Against", int(results["ga"].sum()))
        st.write("Last 5: " + " ".join(results["result"].tail(5)))

        st.subheader("Home vs Away")
        split = (
            results.groupby("venue")
            .agg(
                played=("result", "size"),
                won=("result", lambda s: int((s == "W").sum())),
                drawn=("result", lambda s: int((s == "D").sum())),
                lost=("result", lambda s: int((s == "L").sum())),
                gf=("gf", "sum"),
                ga=("ga", "sum"),
            )
            .reset_index()
        )
        display_table(split, hide_index=True)

        st.subheader("Results")
        results["score"] = (
            results["gf"].astype(int).astype(str) + "-" + results["ga"].astype(int).astype(str)
        )
        display_table(
            results[["gameweek", "opponent", "venue", "score", "result"]],
            hide_index=True,
        )

# ---------------------------------------------------------------- Team xG
with tab_team:
    team = run("""
        SELECT gameweek, ROUND(SUM(xg), 2) AS team_xg, SUM(goals) AS goals
        FROM player_matches
        GROUP BY gameweek ORDER BY gameweek
    """)
    st.subheader("Team xG vs Goals by Gameweek")
    display_line_chart(team.set_index("gameweek")[["team_xg", "goals"]])
    display_table(team, hide_index=True)

# ---------------------------------------------------------------- Players
with tab_players:
    gx = run("""
        SELECT p.web_name AS player, p.position, SUM(m.minutes) AS minutes,
               SUM(m.goals) AS goals, ROUND(SUM(m.xg), 2) AS xg,
               ROUND(SUM(m.goals) - SUM(m.xg), 2) AS goals_minus_xg,
               SUM(m.assists) AS assists, ROUND(SUM(m.xa), 2) AS xa
        FROM player_matches m JOIN players p USING (player_id)
        GROUP BY p.web_name, p.position
        HAVING SUM(m.minutes) > 0
        ORDER BY goals_minus_xg DESC
    """)
    st.subheader("Goals vs xG (Positive = Scoring Above Expectation)")
    display_bar_chart(gx.set_index("player")["goals_minus_xg"])
    display_table(gx, hide_index=True)

    st.subheader("Output Per 90")
    min_mins = st.slider("Minimum Minutes Played", 0, 3000, 270, step=30)
    per90 = run("""
        SELECT p.web_name AS player, p.position, SUM(m.minutes) AS minutes,
               ROUND(SUM(m.goals + m.assists) * 90.0 / SUM(m.minutes), 2) AS ga_per90,
               ROUND(SUM(m.xgi) * 90.0 / SUM(m.minutes), 2) AS xgi_per90
        FROM player_matches m JOIN players p USING (player_id)
        GROUP BY p.web_name, p.position
        HAVING SUM(m.minutes) >= ? AND SUM(m.minutes) > 0
        ORDER BY xgi_per90 DESC
    """, [min_mins])
    display_table(per90, hide_index=True)

    if table_exists("player_defensive"):
        st.subheader("Defensive Actions Per 90")
        dfn = run("""
            SELECT p.web_name AS player, p.position, SUM(d.minutes) AS minutes,
                   SUM(d.tackles) AS tackles, SUM(d.recoveries) AS recoveries,
                   SUM(d.clearances_blocks_interceptions) AS cbi,
                   ROUND(SUM(d.tackles) * 90.0 / SUM(d.minutes), 2) AS tackles_p90,
                   ROUND(SUM(d.recoveries) * 90.0 / SUM(d.minutes), 2) AS recoveries_p90,
                   ROUND(SUM(d.clearances_blocks_interceptions) * 90.0 / SUM(d.minutes), 2) AS cbi_p90,
                   ROUND(SUM(d.defensive_contribution) * 90.0 / SUM(d.minutes), 2) AS def_contrib_p90
            FROM player_defensive d JOIN players p USING (player_id)
            GROUP BY p.web_name, p.position
            HAVING SUM(d.minutes) >= ? AND SUM(d.minutes) > 0
            ORDER BY def_contrib_p90 DESC
        """, [min_mins])
        display_table(dfn, hide_index=True)

# ---------------------------------------------------------------- Ratings
with tab_ratings:
    if not table_exists("player_ratings"):
        st.info("No ratings yet. Run rating.py once to create them.")
    else:
        weeks = run(
            "SELECT DISTINCT gameweek FROM player_ratings ORDER BY gameweek"
        )["gameweek"].tolist()
        if not weeks:
            st.info("The ratings table is empty. Run rating.py after ingest.py.")
        else:
            gw = int(st.selectbox("Gameweek", weeks, index=len(weeks) - 1))

            fx = run("""
                SELECT h.short_name AS home, f.home_score AS hs,
                       f.away_score AS aws, a.short_name AS away
                FROM fixtures f
                JOIN teams h ON h.team_id = f.home_team_id
                JOIN teams a ON a.team_id = f.away_team_id
                WHERE f.gameweek = ?
            """, [gw])
            for _, r in fx.iterrows():
                if pd.notna(r["hs"]):
                    st.markdown(
                        f"**{r['home']} {int(r['hs'])}-{int(r['aws'])} {r['away']}**"
                    )

            rt = run("""
                SELECT web_name AS player, position, opp,
                       CASE WHEN was_home THEN 'H' ELSE 'A' END AS venue,
                       minutes, rating
                FROM player_ratings WHERE gameweek = ?
                ORDER BY rating DESC
            """, [gw])
            rt["label"] = rt["player"] + " (" + rt["opp"] + ")"
            display_bar_chart(rt.set_index("label")["rating"])
            display_table(rt.drop(columns="label"), hide_index=True)

            st.subheader("Season Average Rating (180+ Minutes)")
            avg = run("""
                SELECT web_name AS player, position, COUNT(*) AS apps,
                       SUM(minutes) AS minutes,
                       ROUND(SUM(rating * minutes) / SUM(minutes), 2) AS avg_rating
                FROM player_ratings
                GROUP BY web_name, position
                HAVING SUM(minutes) >= 180
                ORDER BY avg_rating DESC
            """)
            display_table(avg, hide_index=True)

# ---------------------------------------------------------------- Player form
with tab_form:
    names = run("""
        SELECT DISTINCT p.web_name FROM players p
        JOIN player_matches m USING (player_id)
        WHERE m.minutes > 0
        ORDER BY p.web_name
    """)["web_name"].tolist()
    if not names:
        st.info("No player data yet.")
    else:
        name = st.selectbox("Player", names)

        pos_df = run(
            "SELECT position FROM players WHERE web_name = ? LIMIT 1", [name]
        )
        position = pos_df["position"][0] if not pos_df.empty else None
        is_gk = position == "GK"
        is_def = position == "DEF"

        if is_gk:
            # ------------------------------------------------ Goalkeeper view
            gk = run("""
                SELECT m.gameweek, t.short_name AS opponent,
                       CASE WHEN m.was_home THEN 'H' ELSE 'A' END AS venue,
                       SUM(m.minutes) AS minutes, SUM(m.saves) AS saves,
                       SUM(m.clean_sheet) AS clean_sheets,
                       SUM(m.goals_conceded) AS goals_conceded,
                       ROUND(SUM(m.xg_conceded), 2) AS xg_conceded,
                       SUM(m.bonus) AS bonus
                FROM player_matches m
                JOIN players p USING (player_id)
                JOIN teams t ON t.team_id = m.opponent_team_id
                WHERE p.web_name = ? AND m.minutes > 0
                GROUP BY m.gameweek, t.short_name, m.was_home
                ORDER BY m.gameweek
            """, [name])

            if gk.empty:
                st.info("No appearances for this goalkeeper yet.")
            else:
                mins = int(gk["minutes"].sum())
                saves = int(gk["saves"].sum())
                cs = int(gk["clean_sheets"].sum())
                gc = int(gk["goals_conceded"].sum())
                xgc = float(gk["xg_conceded"].sum())
                n90 = mins / 90 if mins else 0
                shots_faced = saves + gc

                c1, c2, c3, c4 = st.columns(4)
                c1.metric("Appearances", len(gk))
                c2.metric("Minutes", mins)
                c3.metric("Clean Sheets", cs)
                c4.metric("Saves", saves)

                c5, c6, c7, c8 = st.columns(4)
                c5.metric("Goals Conceded", gc)
                c6.metric("Goals Conceded / 90", f"{gc / n90:.2f}" if n90 else "-")
                c7.metric("Saves / 90", f"{saves / n90:.2f}" if n90 else "-")
                c8.metric(
                    "Save %",
                    f"{100 * saves / shots_faced:.0f}%" if shots_faced else "-",
                )

                c9, c10, c11, c12 = st.columns(4)
                c9.metric("Clean Sheet Rate", f"{100 * cs / len(gk):.0f}%")
                c10.metric("xG Conceded", f"{xgc:.2f}")
                c11.metric("Goals Prevented*", f"{xgc - gc:+.2f}")
                c12.metric("xG Conceded / 90", f"{xgc / n90:.2f}" if n90 else "-")

                st.caption(
                    "*Goals prevented = xG conceded minus goals conceded while he was on "
                    "the pitch. It's a team-level number, so it reflects the defence in "
                    "front of him as well as his shot-stopping. Save % is saves divided "
                    "by saves plus goals conceded (own goals and penalties included)."
                )

                gk["cum_saves"] = gk["saves"].cumsum()
                gk["cum_clean_sheets"] = gk["clean_sheets"].cumsum()
                gk["cum_goals_conceded"] = gk["goals_conceded"].cumsum()
                gk["cum_xg_conceded"] = gk["xg_conceded"].cumsum().round(2)

                left, right = st.columns(2)
                with left:
                    st.subheader("Cumulative Saves")
                    display_line_chart(gk.set_index("gameweek")[["cum_saves"]])
                with right:
                    st.subheader("Cumulative Clean Sheets")
                    display_line_chart(gk.set_index("gameweek")[["cum_clean_sheets"]])

                st.subheader("Goals Conceded vs xG Conceded")
                display_line_chart(
                    gk.set_index("gameweek")[["cum_goals_conceded", "cum_xg_conceded"]]
                )

                if table_exists("player_ratings"):
                    rr = run("""
                        SELECT gameweek, rating FROM player_ratings
                        WHERE web_name = ? ORDER BY gameweek
                    """, [name])
                    if not rr.empty:
                        rr["last3_avg"] = (
                            rr["rating"].rolling(3, min_periods=1).mean().round(2)
                        )
                        st.subheader("Match Ratings")
                        display_line_chart(rr.set_index("gameweek")[["rating", "last3_avg"]])

                st.subheader("Match by Match")
                display_table(
                    gk[["gameweek", "opponent", "venue", "minutes", "saves",
                        "clean_sheets", "goals_conceded", "xg_conceded", "bonus"]],
                    hide_index=True,
                )
        else:
            # ----------------------------------------------- Outfield player view
            pm = run("""
                SELECT m.gameweek, SUM(m.goals) AS goals, SUM(m.assists) AS assists,
                       SUM(m.xg) AS xg, SUM(m.xa) AS xa, SUM(m.minutes) AS minutes,
                       SUM(m.clean_sheet) AS clean_sheets,
                       SUM(m.goals_conceded) AS goals_conceded,
                       ROUND(SUM(m.xg_conceded), 2) AS xg_conceded
                FROM player_matches m JOIN players p USING (player_id)
                WHERE p.web_name = ?
                GROUP BY m.gameweek ORDER BY m.gameweek
            """, [name])
            pm["cum_goals"] = pm["goals"].cumsum()
            pm["cum_xg"] = pm["xg"].cumsum().round(2)
            pm["cum_assists"] = pm["assists"].cumsum()
            pm["cum_xa"] = pm["xa"].cumsum().round(2)

            left, right = st.columns(2)
            with left:
                st.subheader("Cumulative Goals vs xG")
                display_line_chart(pm.set_index("gameweek")[["cum_goals", "cum_xg"]])
            with right:
                st.subheader("Cumulative Assists vs xA")
                display_line_chart(pm.set_index("gameweek")[["cum_assists", "cum_xa"]])

            if is_def:
                st.subheader("Defensive Record")
                played = pm[pm["minutes"] > 0]
                mins = int(played["minutes"].sum())
                n90 = mins / 90 if mins else 0
                cs = int(played["clean_sheets"].sum())
                gc = int(played["goals_conceded"].sum())
                xgc = float(played["xg_conceded"].sum())

                d1, d2, d3, d4 = st.columns(4)
                d1.metric("Clean Sheets", cs)
                d2.metric(
                    "Clean Sheet Rate",
                    f"{100 * cs / len(played):.0f}%" if len(played) else "-",
                )
                d3.metric("Goals Conceded / 90", f"{gc / n90:.2f}" if n90 else "-")
                d4.metric("xG Conceded / 90", f"{xgc / n90:.2f}" if n90 else "-")

                pm["cum_clean_sheets"] = pm["clean_sheets"].cumsum()
                pm["cum_goals_conceded"] = pm["goals_conceded"].cumsum()
                pm["cum_xg_conceded"] = pm["xg_conceded"].cumsum().round(2)

                dl, dr = st.columns(2)
                with dl:
                    st.subheader("Cumulative Clean Sheets")
                    display_line_chart(pm.set_index("gameweek")[["cum_clean_sheets"]])
                with dr:
                    st.subheader("Goals Conceded vs xG Conceded")
                    display_line_chart(
                        pm.set_index("gameweek")[["cum_goals_conceded", "cum_xg_conceded"]]
                    )

            if table_exists("player_ratings"):
                rr = run("""
                    SELECT gameweek, rating FROM player_ratings
                    WHERE web_name = ? ORDER BY gameweek
                """, [name])
                if not rr.empty:
                    rr["last3_avg"] = rr["rating"].rolling(3, min_periods=1).mean().round(2)
                    st.subheader("Match Ratings")
                    display_line_chart(rr.set_index("gameweek")[["rating", "last3_avg"]])

            if table_exists("player_defensive"):
                dfm = run("""
                    SELECT d.gameweek, SUM(d.tackles) AS tackles,
                           SUM(d.recoveries) AS recoveries,
                           SUM(d.clearances_blocks_interceptions) AS cbi,
                           SUM(d.defensive_contribution) AS def_contrib
                    FROM player_defensive d JOIN players p USING (player_id)
                    WHERE p.web_name = ?
                    GROUP BY d.gameweek ORDER BY d.gameweek
                """, [name])
                if not dfm.empty:
                    st.subheader("Defensive Actions by Gameweek")
                    display_bar_chart(dfm.set_index("gameweek")[["tackles", "recoveries", "cbi"]])
                    display_table(dfm, hide_index=True)

            st.subheader("Match by Match")
            cols = ["gameweek", "minutes", "goals", "assists", "xg", "xa"]
            if is_def:
                cols += ["clean_sheets", "goals_conceded", "xg_conceded"]
            display_table(pm[cols], hide_index=True)

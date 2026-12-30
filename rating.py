from pathlib import Path
import sys
import duckdb

con = duckdb.connect(str(Path(__file__).resolve().parent / "chelsea.duckdb"))

# ---- Tunable weights: edit these to change how ratings are scored ----
BASE = 6.0          # a neutral, uneventful full match
MIN_MINUTES = 15    # no rating below this many minutes
W = {
    "goal": 0.7, "assist": 0.5, "xg": 1.2, "xa": 1.0,
    "influence": 0.012, "influence_par": 20,   # par = expected influence for 90 min
    "yellow": 0.3, "red": 1.5,
    "conceded": 0.3, "xg_conceded": 0.2, "save": 0.15,
}
ATTACK_MULT = {"GK": 1.3, "DEF": 1.3, "MID": 1.0, "FWD": 1.0}
CLEAN_SHEET = {"GK": 0.6, "DEF": 0.6, "MID": 0.15, "FWD": 0.0}

df = con.execute("""
SELECT m.player_id, p.web_name, p.position, m.gameweek, m.fixture_id,
       t.short_name AS opp, m.was_home, m.minutes, m.goals, m.assists,
       m.xg, m.xa, m.xg_conceded, m.clean_sheet, m.goals_conceded, m.saves,
       m.yellow_cards, m.red_cards, m.influence
FROM player_matches m
JOIN players p USING (player_id)
JOIN teams t ON t.team_id = m.opponent_team_id
WHERE m.minutes >= ?
""", [MIN_MINUTES]).df()

if df.empty:
    print("No player-match data yet. Run ingest.py first.")
    sys.exit()

pos = df["position"]
mf = df["minutes"].clip(upper=90) / 90          # share of a full match played
is_def = pos.isin(["GK", "DEF"])

attack = pos.map(ATTACK_MULT).fillna(1.0) * (
    W["goal"] * df["goals"] + W["assist"] * df["assists"]
    + W["xg"] * df["xg"] + W["xa"] * df["xa"]
)
clean_sheet = pos.map(CLEAN_SHEET).fillna(0.0) * (
    (df["clean_sheet"] > 0) & (df["minutes"] >= 60)
)
defence = is_def * (
    -W["conceded"] * df["goals_conceded"] - W["xg_conceded"] * df["xg_conceded"]
)
saves = (pos == "GK") * W["save"] * df["saves"]
influence = W["influence"] * (df["influence"] - W["influence_par"] * mf)
discipline = -W["yellow"] * df["yellow_cards"] - W["red"] * df["red_cards"]

raw = BASE + attack + clean_sheet + defence + saves + influence + discipline
# Short cameos move the rating less than full matches do
df["rating"] = (BASE + (raw - BASE) * (0.5 + 0.5 * mf)).clip(3.0, 10.0).round(1)

out = df[["player_id", "web_name", "position", "gameweek", "fixture_id",
          "opp", "was_home", "minutes", "rating"]]
con.register("ratings_df", out)
con.execute("CREATE OR REPLACE TABLE player_ratings AS SELECT * FROM ratings_df")


def show(title, sql, params=None):
    print("\n=== " + title + " ===")
    print(con.execute(sql, params or []).df().to_string(index=False))


latest = con.execute("SELECT MAX(gameweek) FROM player_ratings").fetchone()[0]

show(f"Gameweek {latest} ratings", """
SELECT web_name, position, opp,
       CASE WHEN was_home THEN 'H' ELSE 'A' END AS venue, minutes, rating
FROM player_ratings WHERE gameweek = ?
ORDER BY rating DESC
""", [latest])

show("Season average rating (180+ minutes, weighted by minutes)", """
SELECT web_name, position, COUNT(*) AS apps, SUM(minutes) AS mins,
       ROUND(SUM(rating * minutes) / SUM(minutes), 2) AS avg_rating
FROM player_ratings
GROUP BY web_name, position
HAVING SUM(minutes) >= 180
ORDER BY avg_rating DESC
LIMIT 15
""")

if len(sys.argv) > 1:
    name = sys.argv[1]
    show(f"Match by match: {name}", """
    SELECT web_name, gameweek, opp,
           CASE WHEN was_home THEN 'H' ELSE 'A' END AS venue, minutes, rating,
           ROUND(AVG(rating) OVER (PARTITION BY player_id ORDER BY gameweek
                 ROWS BETWEEN 2 PRECEDING AND CURRENT ROW), 2) AS last3_avg
    FROM player_ratings
    WHERE web_name ILIKE ?
    ORDER BY web_name, gameweek
    """, [f"%{name}%"])

from pathlib import Path
import sys
import duckdb

con = duckdb.connect(str(Path(__file__).resolve().parent / "chelsea.duckdb"))

# One row per player per gameweek (handles double gameweeks)
con.execute("""
CREATE OR REPLACE VIEW player_gw AS
SELECT player_id, gameweek,
       SUM(minutes) AS minutes, SUM(goals) AS goals, SUM(assists) AS assists,
       SUM(xg) AS xg, SUM(xa) AS xa, SUM(xgi) AS xgi
FROM player_matches
GROUP BY player_id, gameweek
""")

# Running totals after each gameweek, plus a 3-gameweek rolling average
con.execute("""
CREATE OR REPLACE VIEW player_cumulative AS
SELECT p.web_name, p.position, g.player_id, g.gameweek,
       g.minutes, g.goals, g.assists, ROUND(g.xgi, 2) AS gw_xgi,
       SUM(g.minutes) OVER w AS cum_minutes,
       SUM(g.goals) OVER w AS cum_goals,
       ROUND(SUM(g.xg) OVER w, 2) AS cum_xg,
       SUM(g.assists) OVER w AS cum_assists,
       ROUND(SUM(g.xa) OVER w, 2) AS cum_xa,
       ROUND(SUM(g.xgi) OVER w, 2) AS cum_xgi,
       ROUND(AVG(g.xgi) OVER (
           PARTITION BY g.player_id ORDER BY g.gameweek
           ROWS BETWEEN 2 PRECEDING AND CURRENT ROW), 2) AS xgi_last3
FROM player_gw g JOIN players p USING (player_id)
WINDOW w AS (PARTITION BY g.player_id ORDER BY g.gameweek
             ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW)
""")

def show(sql, params=None):
    print(con.execute(sql, params or []).df().to_string(index=False))

# 1) Season leaders as of each player's latest gameweek
print("\n=== Cumulative leaders (xG + xA) ===")
show("""
SELECT web_name, position, gameweek AS latest_gw, cum_minutes,
       cum_goals, cum_xg, cum_assists, cum_xa, cum_xgi
FROM player_cumulative
QUALIFY ROW_NUMBER() OVER (PARTITION BY player_id ORDER BY gameweek DESC) = 1
ORDER BY cum_xgi DESC
LIMIT 10
""")

# 2) Week-by-week progression for one player (name from command line,
#    or the current cumulative xGI leader by default)
name = sys.argv[1] if len(sys.argv) > 1 else None
if name is None:
    top = con.execute("""
        SELECT web_name FROM player_cumulative
        QUALIFY ROW_NUMBER() OVER (PARTITION BY player_id ORDER BY gameweek DESC) = 1
        ORDER BY cum_xgi DESC LIMIT 1
    """).fetchone()
    name = top[0] if top else None

if name:
    print(f"\n=== Week by week: {name} ===")
    show("""
    SELECT web_name, gameweek, minutes, goals, assists, gw_xgi,
           cum_goals, cum_xg, cum_assists, cum_xa, cum_xgi, xgi_last3
    FROM player_cumulative
    WHERE web_name ILIKE ?
    ORDER BY web_name, gameweek
    """, [f"%{name}%"])

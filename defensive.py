from pathlib import Path
import sys

import duckdb

con = duckdb.connect(str(Path(__file__).resolve().parent / "chelsea.duckdb"), read_only=True)
MIN_MINS = 270  # minimum minutes for the season tables
POSITIONS = {"GK", "DEF", "MID", "FWD"}

has_table = con.execute(
    "SELECT COUNT(*) FROM information_schema.tables WHERE table_name = 'player_defensive'"
).fetchone()[0]
if not has_table:
    print("No defensive data yet. Run ingest_defensive.py first.")
    sys.exit(0)

arg = sys.argv[1] if len(sys.argv) > 1 else None
pos = arg.upper() if arg and arg.upper() in POSITIONS else None
name = arg if arg and pos is None else None
where = "WHERE p.position = ?" if pos else ""
params = ([pos] if pos else []) + [MIN_MINS]
label = f" ({pos})" if pos else ""


def show(title, sql, params=None):
    print("\n=== " + title + " ===")
    print(con.execute(sql, params or []).df().to_string(index=False))


show(f"Defensive actions, season totals{label}", f"""
SELECT p.web_name AS player, p.position AS pos, SUM(d.minutes) AS mins,
       SUM(d.tackles) AS tackles, SUM(d.recoveries) AS recoveries,
       SUM(d.clearances_blocks_interceptions) AS cbi,
       SUM(d.defensive_contribution) AS def_contrib
FROM player_defensive d JOIN players p USING (player_id)
{where}
GROUP BY p.web_name, p.position
HAVING SUM(d.minutes) >= ?
ORDER BY def_contrib DESC
""", params)

show(f"Per 90 ({MIN_MINS}+ minutes){label}", f"""
SELECT p.web_name AS player, p.position AS pos, SUM(d.minutes) AS mins,
       ROUND(SUM(d.tackles) * 90.0 / SUM(d.minutes), 2) AS tackles_p90,
       ROUND(SUM(d.recoveries) * 90.0 / SUM(d.minutes), 2) AS recov_p90,
       ROUND(SUM(d.clearances_blocks_interceptions) * 90.0 / SUM(d.minutes), 2) AS cbi_p90,
       ROUND(SUM(d.defensive_contribution) * 90.0 / SUM(d.minutes), 2) AS def_contrib_p90
FROM player_defensive d JOIN players p USING (player_id)
{where}
GROUP BY p.web_name, p.position
HAVING SUM(d.minutes) >= ?
ORDER BY def_contrib_p90 DESC
""", params)

if name:
    show(f"Match by match: {name}", """
    SELECT d.gameweek AS gw, t.short_name AS opp,
           CASE WHEN m.was_home THEN 'H' ELSE 'A' END AS venue,
           d.minutes AS mins, d.tackles, d.recoveries,
           d.clearances_blocks_interceptions AS cbi,
           d.defensive_contribution AS def_contrib
    FROM player_defensive d
    JOIN players p USING (player_id)
    JOIN player_matches m ON m.player_id = d.player_id AND m.fixture_id = d.fixture_id
    JOIN teams t ON t.team_id = m.opponent_team_id
    WHERE p.web_name ILIKE ?
    ORDER BY p.web_name, d.gameweek
    """, [f"%{name}%"])

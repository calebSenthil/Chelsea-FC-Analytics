from pathlib import Path
import sys
import duckdb

con = duckdb.connect(str(Path(__file__).resolve().parent / "chelsea.duckdb"))

try:
    weeks = [r[0] for r in con.execute(
        "SELECT DISTINCT gameweek FROM player_ratings ORDER BY gameweek"
    ).fetchall()]
except duckdb.Error:
    print("No ratings found. Run rating.py first.")
    sys.exit()

if len(sys.argv) < 2:
    print("Gameweeks available:", ", ".join(str(w) for w in weeks))
    print("Usage: python3 -W ignore matchweek.py <gameweek>")
    sys.exit()

try:
    gw = int(sys.argv[1])
except ValueError:
    print("Please give a gameweek number, for example: matchweek.py 5")
    sys.exit()

if gw not in weeks:
    print(f"No ratings for gameweek {gw}. Available:", ", ".join(str(w) for w in weeks))
    sys.exit()

print(f"\n=== Gameweek {gw} result ===")
print(con.execute("""
SELECT h.short_name AS home, f.home_score AS hs, f.away_score AS as_,
       a.short_name AS away
FROM fixtures f
JOIN teams h ON h.team_id = f.home_team_id
JOIN teams a ON a.team_id = f.away_team_id
WHERE f.gameweek = ?
  AND (h.name = 'Chelsea' OR a.name = 'Chelsea')
""", [gw]).df().to_string(index=False))

print(f"\n=== Gameweek {gw} player ratings ===")
print(con.execute("""
SELECT web_name, position, opp,
       CASE WHEN was_home THEN 'H' ELSE 'A' END AS venue, minutes, rating
FROM player_ratings WHERE gameweek = ?
ORDER BY rating DESC
""", [gw]).df().to_string(index=False))

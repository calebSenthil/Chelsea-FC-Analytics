from pathlib import Path
import sys
from concurrent.futures import ThreadPoolExecutor

import duckdb
import requests

DB_PATH = str(Path(__file__).resolve().parent / "chelsea.duckdb")
URL = "https://fantasy.premierleague.com/api/element-summary/{}/"
FIELDS = [
    "tackles", "recoveries", "clearances_blocks_interceptions",
    "defensive_contribution", "starts", "own_goals",
    "penalties_missed", "penalties_saved",
]

session = requests.Session()


def fetch(pid):
    try:
        resp = session.get(URL.format(pid), timeout=30)
        resp.raise_for_status()
        return pid, resp.json()["history"]
    except Exception as exc:  # network hiccup: skip this player, keep going
        print(f"  skipped player {pid}: {exc}")
        return pid, []


# Read the player list first and close the database, so the dashboard is
# never locked out while the downloads run.
try:
    con = duckdb.connect(DB_PATH, read_only=True)
    ids = [r[0] for r in con.execute(
        "SELECT DISTINCT player_id FROM player_matches WHERE minutes > 0"
    ).fetchall()]
    con.close()
except duckdb.Error:
    print("No match data yet. Run ingest.py first.")
    sys.exit(0)

print(f"Fetching defensive stats for {len(ids)} players...")
with ThreadPoolExecutor(max_workers=4) as pool:
    results = list(pool.map(fetch, ids))

rows = []
for pid, history in results:
    for h in history:
        rows.append(
            [pid, h["fixture"], h["round"], h["minutes"]]
            + [int(h.get(f) or 0) for f in FIELDS]
        )

if not rows:
    print("No defensive data came back, so nothing was saved.")
    sys.exit(0)

con = duckdb.connect(DB_PATH)
con.execute("""
CREATE TABLE IF NOT EXISTS player_defensive (
    player_id INTEGER, fixture_id INTEGER, gameweek INTEGER, minutes INTEGER,
    tackles INTEGER, recoveries INTEGER, clearances_blocks_interceptions INTEGER,
    defensive_contribution INTEGER, starts INTEGER, own_goals INTEGER,
    penalties_missed INTEGER, penalties_saved INTEGER,
    PRIMARY KEY (player_id, fixture_id)
)
""")
con.executemany(
    "INSERT OR REPLACE INTO player_defensive VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
    rows,
)
print(f"Done. {len(rows)} player-match rows saved to player_defensive.")
con.close()

"""Fetch Chelsea fixtures and player statistics from the Fantasy Premier
League API into a local DuckDB database. Match records are upserted, so
the script can be rerun after each matchweek.

See README.md for setup, update commands and data limitations.
"""

from pathlib import Path

from concurrent.futures import ThreadPoolExecutor

import duckdb
import requests

BASE = "https://fantasy.premierleague.com/api"
DB_PATH = str(Path(__file__).resolve().parent / "chelsea.duckdb")
TEAM_NAME = "Chelsea"

SCHEMA = """
CREATE TABLE IF NOT EXISTS teams (
    team_id INTEGER PRIMARY KEY,
    name VARCHAR,
    short_name VARCHAR
);

CREATE TABLE IF NOT EXISTS players (
    player_id INTEGER PRIMARY KEY,
    name VARCHAR,
    web_name VARCHAR,
    position VARCHAR,
    team_id INTEGER
);

CREATE TABLE IF NOT EXISTS fixtures (
    fixture_id INTEGER PRIMARY KEY,
    gameweek INTEGER,
    kickoff TIMESTAMP,
    home_team_id INTEGER,
    away_team_id INTEGER,
    home_score INTEGER,
    away_score INTEGER,
    finished BOOLEAN
);

CREATE TABLE IF NOT EXISTS player_matches (
    player_id INTEGER,
    fixture_id INTEGER,
    gameweek INTEGER,
    opponent_team_id INTEGER,
    was_home BOOLEAN,
    minutes INTEGER,
    goals INTEGER,
    assists INTEGER,
    xg DOUBLE,
    xa DOUBLE,
    xgi DOUBLE,
    xg_conceded DOUBLE,
    clean_sheet INTEGER,
    goals_conceded INTEGER,
    saves INTEGER,
    yellow_cards INTEGER,
    red_cards INTEGER,
    bonus INTEGER,
    bps INTEGER,
    influence DOUBLE,
    creativity DOUBLE,
    threat DOUBLE,
    ict_index DOUBLE,
    fpl_points INTEGER,
    PRIMARY KEY (player_id, fixture_id)
);
"""

POSITIONS = {1: "GK", 2: "DEF", 3: "MID", 4: "FWD"}


session = requests.Session()  # keeps one connection open instead of reconnecting every call


def get_json(path):
    resp = session.get(f"{BASE}/{path}", timeout=30)
    resp.raise_for_status()
    return resp.json()

def load_static(con):
    """Load teams and Chelsea's squad. Returns Chelsea's team_id and player ids."""
    data = get_json("bootstrap-static/")

    for t in data["teams"]:
        con.execute(
            "INSERT OR REPLACE INTO teams VALUES (?, ?, ?)",
            [t["id"], t["name"], t["short_name"]],
        )

    chelsea_id = next(t["id"] for t in data["teams"] if t["name"] == TEAM_NAME)

    squad = [p for p in data["elements"] if p["team"] == chelsea_id]
    for p in squad:
        con.execute(
            "INSERT OR REPLACE INTO players VALUES (?, ?, ?, ?, ?)",
            [
                p["id"],
                f'{p["first_name"]} {p["second_name"]}',
                p["web_name"],
                POSITIONS.get(p["element_type"]),
                p["team"],
            ],
        )
    return chelsea_id, [p["id"] for p in squad if p["minutes"] > 0]

def load_fixtures(con, chelsea_id):
    """Load every Chelsea fixture (played and upcoming)."""
    for f in get_json("fixtures/"):
        if chelsea_id not in (f["team_h"], f["team_a"]):
            continue
        con.execute(
            "INSERT OR REPLACE INTO fixtures VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [
                f["id"],
                f["event"],  # gameweek, None if not yet scheduled
                f["kickoff_time"],
                f["team_h"],
                f["team_a"],
                f["team_h_score"],
                f["team_a_score"],
                f["finished"],
            ],
        )


def fetch_history(pid):
    return pid, get_json(f"element-summary/{pid}/")["history"]


def load_player_matches(con, player_ids):
    """Load per-match history for each Chelsea player."""
    with ThreadPoolExecutor(max_workers=4) as pool:  # 4 downloads at a time
        results = list(pool.map(fetch_history, player_ids))
    for pid, history in results:
        for h in history:
            con.execute(
                "INSERT OR REPLACE INTO player_matches VALUES "
                "(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    pid,
                    h["fixture"],
                    h["round"],
                    h["opponent_team"],
                    h["was_home"],
                    h["minutes"],
                    h["goals_scored"],
                    h["assists"],
                    float(h.get("expected_goals", 0) or 0),
                    float(h.get("expected_assists", 0) or 0),
                    float(h.get("expected_goal_involvements", 0) or 0),
                    float(h.get("expected_goals_conceded", 0) or 0),
                    h["clean_sheets"],
                    h["goals_conceded"],
                    h["saves"],
                    h["yellow_cards"],
                    h["red_cards"],
                    h["bonus"],
                    h["bps"],
                    float(h["influence"]),
                    float(h["creativity"]),
                    float(h["threat"]),
                    float(h["ict_index"]),
                    h["total_points"],
                ],
            )
        


def main():
    con = duckdb.connect(DB_PATH)
    con.execute(SCHEMA)

    chelsea_id, player_ids = load_static(con)
    load_fixtures(con, chelsea_id)
    load_player_matches(con, player_ids)

    n = con.execute("SELECT COUNT(*) FROM player_matches").fetchone()[0]
    print(f"Done. {len(player_ids)} players, {n} player-match rows in {DB_PATH}")

    # Quick sanity check: top Chelsea xGI so far
    print(
        con.execute(
            """
            SELECT p.web_name, SUM(m.minutes) AS mins,
                   SUM(m.goals) AS goals, ROUND(SUM(m.xg), 2) AS xg,
                   SUM(m.assists) AS assists, ROUND(SUM(m.xa), 2) AS xa
            FROM player_matches m JOIN players p USING (player_id)
            GROUP BY p.web_name
            HAVING SUM(m.minutes) > 0
            ORDER BY SUM(m.xgi) DESC
            LIMIT 10
            """
        ).df()
    )


if __name__ == "__main__":
    main()

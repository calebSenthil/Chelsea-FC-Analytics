from pathlib import Path
import duckdb

con = duckdb.connect(str(Path(__file__).resolve().parent / "chelsea.duckdb"))

def q(title, sql):
    print("\n=== " + title + " ===")
    print(con.execute(sql).df().to_string())

q("Goals vs xG (over/underperformers)", """
SELECT p.web_name, SUM(m.minutes) AS mins, SUM(m.goals) AS goals,
       ROUND(SUM(m.xg), 2) AS xg,
       ROUND(SUM(m.goals) - SUM(m.xg), 2) AS goals_minus_xg
FROM player_matches m JOIN players p USING (player_id)
GROUP BY p.web_name
HAVING SUM(m.minutes) > 0
ORDER BY goals_minus_xg DESC
""")

q("Home vs away record", """
WITH c AS (SELECT team_id FROM teams WHERE name = 'Chelsea'),
r AS (
  SELECT CASE WHEN f.home_team_id = c.team_id THEN 'Home' ELSE 'Away' END AS venue,
         CASE WHEN f.home_team_id = c.team_id THEN f.home_score ELSE f.away_score END AS gf,
         CASE WHEN f.home_team_id = c.team_id THEN f.away_score ELSE f.home_score END AS ga
  FROM fixtures f, c WHERE f.finished
    AND (f.home_team_id = c.team_id OR f.away_team_id = c.team_id)
)
SELECT venue, COUNT(*) AS played,
       SUM(CASE WHEN gf > ga THEN 1 ELSE 0 END) AS w,
       SUM(CASE WHEN gf = ga THEN 1 ELSE 0 END) AS d,
       SUM(CASE WHEN gf < ga THEN 1 ELSE 0 END) AS l,
       SUM(gf) AS gf, SUM(ga) AS ga
FROM r GROUP BY venue
""")

q("Team xG vs goals by matchweek", """
SELECT gameweek, ROUND(SUM(xg), 2) AS team_xg, SUM(goals) AS goals
FROM player_matches
GROUP BY gameweek ORDER BY gameweek
""")

q("Attacking output per 90 (270+ minutes)", """
SELECT p.web_name, p.position, SUM(m.minutes) AS mins,
       ROUND(SUM(m.goals + m.assists) * 90.0 / SUM(m.minutes), 2) AS ga_per90,
       ROUND(SUM(m.xgi) * 90.0 / SUM(m.minutes), 2) AS xgi_per90
FROM player_matches m JOIN players p USING (player_id)
GROUP BY p.web_name, p.position
HAVING SUM(m.minutes) >= 270
ORDER BY xgi_per90 DESC
""")

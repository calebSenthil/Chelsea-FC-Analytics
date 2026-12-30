# Chelsea Analytics

An independent football analytics project tracking Chelsea FC's Premier League season through match results, player statistics, defensive contributions, and a custom quantitative player rating model.

Built with **Python, SQL, DuckDB, pandas, and Streamlit**.

## Features

| Dashboard view | Analysis |
| --- | --- |
| Overview | Match results, points, form, and home/away records |
| Team xG | Actual goals compared with expected goals by gameweek |
| Players | Goal and assist output, xG and xA, and defensive actions normalized per 90 minutes |
| Ratings | Custom match ratings and minutes-weighted season averages |
| Player form | Position-specific statistics, cumulative performance, and rolling three-match averages |

## Data workflow

```mermaid
flowchart LR
  A[FPL API] --> B[Python ingestion scripts]
  B --> C[(Local DuckDB)]
  C --> D[SQL analysis and custom ratings]
  D --> E[Streamlit dashboard]
  C --> E
```

The project retrieves fixtures, team and squad metadata, and player match histories from the unofficial Fantasy Premier League (FPL) API. The ingestion scripts upsert records into a relational DuckDB database using player and fixture IDs as keys, so rerunning them avoids duplicate records. The database is created locally and is not distributed in this repository.

## Quick start

Use Python 3.11 or newer. From a terminal in the cloned repository:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

On Windows, activate the environment with `.venv\Scripts\activate` instead.

Populate the database and calculate the ratings:

```bash
python ingest.py
python ingest_defensive.py
python rating.py
```

Launch the dashboard:

```bash
python -m streamlit run app.py
```

The terminal displays a local URL; open it in your browser. Run the launch command from the project directory so Streamlit loads the dark navy and blue theme in `.streamlit/config.toml`. The scripts resolve the database relative to their own location, not the terminal's working directory. Internet access to the FPL API is required for ingestion; no API key is required by these scripts.

### Updating the data

After each matchweek, once the source statistics have finalized, rerun:

```bash
python ingest.py && python ingest_defensive.py && python rating.py
```

Refresh the dashboard afterward. If the API changes or a network request fails, inspect the terminal output before relying on the updated data. The database is local and intended for single-user analysis.

## Rating methodology

The model gives each eligible player-match a neutral starting rating of 6.0 and adjusts it using manually selected weights. Only appearances of at least 15 minutes are rated.

- **Attacking contribution:** goals, assists, expected goals (xG), and expected assists (xA); attacking output is weighted more heavily for defenders and goalkeepers.
- **Defensive contribution:** position-dependent clean-sheet bonuses for appearances of at least 60 minutes, and penalties for goals and expected goals conceded for defenders and goalkeepers.
- **Goalkeeping:** additional points for saves.
- **Influence and discipline:** influence relative to a playing-time-adjusted baseline, with deductions for cards.
- **Playing time:** deviations from the neutral rating are dampened for shorter appearances.

Let `m = min(minutes, 90) / 90`. The final rating is:

```text
raw = 6.0 + attack + clean_sheet + defence + saves + influence + discipline
rating = round(clip(6.0 + (raw - 6.0) × (0.5 + 0.5 × m), 3, 10), 1)
```

The exact weights and positional multipliers are defined in `rating.py`. Season ratings are weighted by minutes played, with a minimum of 180 minutes for the season leaderboard. The dashboard also displays rolling three-appearance ratings.

The rating is a **heuristic**, not a trained or validated predictive model. Its weights are interpretable and adjustable, but they have not been calibrated against independent performance assessments.

## Project files

| File | Purpose |
| --- | --- |
| `app.py` | Interactive Streamlit dashboard |
| `ingest.py` | Team, fixture, and player-history ingestion |
| `ingest_defensive.py` | Defensive-statistics ingestion |
| `rating.py` | Custom player rating model and season ratings |
| `explore.py` | Team and player performance summaries |
| `snapshot.py` | Cumulative statistics and rolling gameweek trends |
| `matchweek.py` | Results and player ratings for a selected gameweek |
| `defensive.py` | Defensive statistics and per-90 comparisons |

Optional terminal analysis commands:

```bash
python explore.py
python snapshot.py
python rating.py
python matchweek.py 5
python defensive.py DEF
```

A player name can be passed to `snapshot.py`, `rating.py`, or `defensive.py` for individual analysis. Use a gameweek present in your local database.

## Limitations and future work

- The FPL API is unofficial and undocumented; its availability, schema, and permissible usage may change.
- Match histories are retrieved for the current Chelsea squad; transferred players' histories may include appearances for other clubs. This can affect aggregated Chelsea statistics. The underlying data should be checked before using the results for research.
- FPL does not provide detailed event, passing, or shot-location data through the endpoints used here.
- Team xG is aggregated from individual xG; the player goal total excludes own goals.
- The default rating weights are hand-selected and can double-count correlated indicators. Team defensive statistics also reflect teammates' performances.
- Future improvements could include transfer-aware filtering, historical-season storage, sensitivity analysis, independent rating benchmarks, and model validation.

## Disclaimer

This is an independent educational project and is not affiliated with Chelsea FC, the Premier League, or Fantasy Premier League. Source data is not included; users should review the data provider's terms before retrieving, sharing, or redistributing it.

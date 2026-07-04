# 2026 World Cup Elo Forecast

An automated pipeline that pulls live data from **eloratings.net** and builds an
Excel workbook forecasting the 2026 FIFA World Cup — group-stage match
probabilities, a full Monte Carlo of the tournament, a home-advantage scenario
for the USA/Mexico/Canada hosts, expected goals, and recent form.

The forecast is driven purely by **Elo ratings** — it never reads the actual
2026 tournament results/standings.

## Quick start

```bash
./run.sh                 # fetch fresh data + build a full (1,000,000-sim) forecast
./run.sh --sims 50000    # quicker run
./run.sh --since 2014    # build the model from 2014-onward data (default: lifetime)
```

`run.sh` creates a local virtualenv (`.venv`) on first use, installs
dependencies, pulls the latest data, then writes a **timestamped** workbook:

```
WorldCup2026_Forecast_YYYYMMDD-HHMMSS.xlsx
```

Each run produces a new file, so re-running after matches are played gives you a
fresh sheet without overwriting earlier ones.

## Files

| File | Purpose |
|------|---------|
| `fetch_elo_data.py` | Downloads current ratings **and** full match history into `./data` |
| `wc2026_forecast.py` | Reads `./data`, runs the simulation, writes the workbook |
| `wc_common.py` | Shared config: the 48-team draw, hosts, data loaders |
| `run.sh` | Orchestrates fetch → forecast in one command |
| `requirements.txt` | Python deps (`openpyxl`, `numpy`) |
| `data/` | Downloaded eloratings data + `manifest.json` (created by fetch) |

## What gets pulled (`./data`)

- `World.tsv` — current world ratings for every nation
- `en.teams.tsv`, `teams.tsv` — team-code → name maps
- `<Country>.tsv` — **full all-time match history** for each of the 48 teams
  (date, score, competition, venue, resulting Elo)
- `<year>.tsv` — optional end-of-year ranking snapshots (`--years 2014-`)
- `manifest.json` — what was fetched, when, and byte sizes

Data is cached in `./data`; re-running `fetch_elo_data.py` overwrites it with the
latest from the site. Delete `data/` to start clean.

## Workbook tabs

1. **Teams & Elo** — the 48 teams by group with live ratings
2. **Group Match Probs** — win/draw/loss + xG for all 72 group matches
3. **Group Forecast** — avg points, win-group %, advance % (simulated)
4. **Title Odds (Monte Carlo)** — odds to reach each round / win it all
5. **Head-to-Head Matrix** — 48×48 knockout win probabilities
6. **Host Advantage Impact** — hosts' odds, neutral vs +100 Elo
7. **Expected Goals** — all-time + simulated goals per country
8. **Recent Form** — last 15 matches per team (2026 WC games excluded)
9. **Methodology** — model + assumptions

## Running the pieces manually

```bash
python fetch_elo_data.py                  # just refresh ./data
python fetch_elo_data.py --years 2014-    # also grab yearly snapshots
python wc2026_forecast.py --sims 100000   # build from existing ./data
python wc2026_forecast.py --since 2014    # use only 2014-onward match data
```

### Time window: lifetime vs `--since YEAR`

By default the model uses **lifetime** data: each team's current Elo rating plus
its all-time goal aggregates. The downloaded match history goes back to a team's
very first international (e.g. Brazil 1914), so "lifetime" really is the full
record.

Pass `--since YEAR` (or `make run SINCE=YEAR`) to build the model from a **time
window** instead — matches in `[YEAR, now]` only. In that mode each team's
rating becomes the **average Elo** it held across that window, and goal rates are
computed over the same window. 2026 World Cup games are excluded so the forecast
still ignores the actual tournament results. The output filename and the
workbook's column headers / Methodology tab reflect the basis used
(`..._lifetime_...` vs `..._since2014_...`).

## Scheduling (full automation)

To regenerate automatically (e.g. daily during the tournament):

**cron** (`crontab -e`) — every day at 6am:
```cron
0 6 * * *  /full/path/to/empty_folder/run.sh >> /full/path/to/empty_folder/run.log 2>&1
```

**macOS launchd** — create `~/Library/LaunchAgents/com.wc2026.forecast.plist`
pointing `ProgramArguments` at `run.sh`, with a `StartCalendarInterval`, then
`launchctl load` it.

Each scheduled run pulls fresh data and drops a new timestamped `.xlsx` in this
folder.

## Method (summary)

- Win expectancy `W_e = 1 / (1 + 10^(-(ΔElo)/400))`, with `+100` added to a host
  team's Elo when it plays at home (eloratings convention).
- Match goals: independent Poisson with supremacy `s = ΔElo / 200` and mean total
  2.6 goals.
- Group: round-robin 3/1/0; top 2 + 8 best third-placed teams advance.
- Knockout: R32 → Final; draws resolved by Elo-weighted penalties.
- Title odds from a 1,000,000-run Monte Carlo (per scenario).

See the **Methodology** tab in the workbook for the full write-up, and note the
one simplification: the bracket pairs Round-of-32 matches sequentially and
approximates FIFA's third-place combination table by seeding the best thirds
first.

#!/usr/bin/env bash
# One command: refresh eloratings data, then build a new timestamped forecast.
# Re-run any time the site updates (e.g. after matches are played).
#
#   ./run.sh                 # fetch + full 1,000,000-sim forecast
#   ./run.sh --sims 50000    # faster run (args pass through to the forecast)
#   ./run.sh --years 2014-   # also pull yearly ranking snapshots, then forecast
#
set -euo pipefail
cd "$(dirname "$0")"

VENV=".venv"
PY="$VENV/bin/python"

# 1) Ensure an isolated environment with the deps.
if [ ! -x "$PY" ]; then
  echo "Creating virtualenv in $VENV ..."
  python3 -m venv "$VENV"
  "$PY" -m pip install --quiet --upgrade pip
  "$PY" -m pip install --quiet -r requirements.txt
fi

# Separate fetch-only flags from forecast flags.
FETCH_ARGS=()
FORECAST_ARGS=()
while [ $# -gt 0 ]; do
  case "$1" in
    --years) FETCH_ARGS+=("$1" "$2"); shift 2 ;;
    *) FORECAST_ARGS+=("$1"); shift ;;
  esac
done

# 2) Pull fresh data from eloratings.net.
echo "==> Fetching latest eloratings data"
"$PY" fetch_elo_data.py "${FETCH_ARGS[@]}"

# 3) Build a new timestamped workbook.
echo "==> Building forecast workbook"
"$PY" wc2026_forecast.py "${FORECAST_ARGS[@]}"

echo "==> Done."

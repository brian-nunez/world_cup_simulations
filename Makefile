# 2026 World Cup forecast pipeline.
#
#   make pull-data           pull latest ratings + match history from eloratings.net
#   make run                 build a new timestamped Excel from the cached data
#   make run-and-pull-data   pull fresh data, then build the workbook
#
# Optional overrides:
#   make run SIMS=50000          fewer Monte Carlo runs (default 1,000,000)
#   make run SINCE=2014          build model from 2014-onward data (default: lifetime)
#   make pull-data YEARS=2014-   also fetch yearly ranking snapshots

PY   := .venv/bin/python
SIMS ?= 1000000

.PHONY: help run pull-data run-and-pull-data venv clean clean-output

help:
	@echo "Targets:"
	@echo "  make pull-data           pull latest data from eloratings.net"
	@echo "  make run                 build a new timestamped Excel (SIMS=$(SIMS))"
	@echo "  make run-and-pull-data   pull fresh data, then build the workbook"
	@echo ""
	@echo "Overrides:  make run SIMS=50000   make run SINCE=2014   make pull-data YEARS=2014-"

# Create the virtualenv + install deps on first use.
venv: $(PY)
$(PY):
	python3 -m venv .venv
	$(PY) -m pip install --quiet --upgrade pip
	$(PY) -m pip install --quiet -r requirements.txt

pull-data: venv
	$(PY) fetch_elo_data.py $(if $(YEARS),--years $(YEARS),)

run: venv
	$(PY) wc2026_forecast.py --sims $(SIMS) $(if $(SINCE),--since $(SINCE),)

run-and-pull-data: pull-data run

# Remove the venv and caches (keeps ./data and generated spreadsheets).
clean:
	rm -rf .venv __pycache__

# Also remove downloaded data and generated spreadsheets.
clean-output: clean
	rm -rf data WorldCup2026_Forecast_*.xlsx

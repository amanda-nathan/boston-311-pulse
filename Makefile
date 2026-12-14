.PHONY: setup ingest build eval test dashboard all clean
VENV := .venv
PY := $(VENV)/bin/python
RAW := $(CURDIR)/data/raw

setup:
	python3 -m venv $(VENV)
	$(PY) -m pip install -q --upgrade pip
	$(PY) -m pip install -q -r requirements.txt

ingest:
	$(PY) ingest/fetch.py --year 2026
	$(PY) ingest/fetch_weather.py --year 2026

build:
	cd dbt && BOSTON_311_DB=$(CURDIR)/boston_311.duckdb DBT_PROFILES_DIR=$(CURDIR)/dbt \
	  $(CURDIR)/$(VENV)/bin/dbt build --vars "{raw_dir: $(RAW)}"

eval:
	$(PY) eval/build_questions.py
	$(PY) eval/run_eval.py
	$(PY) eval/run_closure_eval.py

test:
	$(PY) -m pytest tests/ -q

dashboard:
	$(VENV)/bin/streamlit run dashboard/app.py

all: ingest build eval test

clean:
	rm -f boston_311.duckdb
	rm -rf dbt/target dbt/logs

# Boston 311 Pulse

**Live demo:** https://boston-311-pulse-xtsqjj6zsdw2wr3ega9whv.streamlit.app/

**When you report a problem to Boston 311, does it get handled on time, and is every neighborhood served the same?**

Boston 311 Pulse takes the City of Boston's live 311 service-request data, joins it to daily weather,
defines one trustworthy responsiveness metric in tested SQL, shows it across three views (all neighborhoods,
one neighborhood, trends and types), and puts a assistant on top that answers only for the chosen neighborhood
plus citywide totals, proven by a known-answer eval and a neighborhood-isolation test in CI.

The assistant understands questions with a free local model on a laptop, or Claude in the cloud, and falls back
to keyword matching; either way every number comes from the tested data, so it phrases but never computes a
figure. It handles on-time rate, volume, speed, citywide, and weather questions, and declines the rest.

It is built in the same shape as a modern analytics role: take a raw platform and turn it into dashboards
people use every week and an AI tool they can trust. The data refreshes daily, so the pipeline runs itself
on a nightly schedule.

## The finding (regenerates every run from live data)

Running the current year:

```
citywide on-time rate (case-weighted): 61%   of 191,730 requests
plain average of neighborhood rates:   60%   (do not quote: a quiet neighborhood counts as much as a busy one)
on-time rate ranges from about 50% (Downtown, Charlestown) to 76% (Mattapan)
```

> The case-weighted rate is the honest citywide number. The spread between neighborhoods is the equity
> question worth asking: who gets served on time, and who waits.

A data-trust check runs too: the city's own ONTIME/OVERDUE flag is reconciled against recomputing it from
the published open, close, and SLA dates. Mismatches are counted and surfaced, not hidden.

## Why these numbers are built to be trusted

- **The metric is defined once** (`dbt/models/marts/mrt_citywide_responsiveness.sql`) and everything reads
  from there: the dashboard, the assistant, the eval.
- **Thin samples are flagged, not hidden.** A neighborhood with few requests leads with its count, never a
  confident percentage; a dbt test keeps rates in the valid 0 to 1 range, and another rejects any case that
  closed before it opened.
- **Neighborhood isolation is enforced in one place** (`assistant/scope.py`). The assistant for one neighborhood
  cannot read another's row; ask it about a neighbor and it declines. `tests/test_isolation.py` proves it.

## The data (public, free, daily)

Two independent public sources, joined by date:

- **City of Boston 311 service requests**, via the open-data CKAN datastore API (no key). One record per
  request: when it opened and closed, its SLA target, the city's on-time flag, and the neighborhood.
  Refreshed daily, which is why the nightly CI schedule earns its keep.
- **Boston daily weather**, via Open-Meteo's free historical archive (no key). Joined to 311 by date to ask
  whether request volume and on-time performance move with the weather. (On the current data, snow days
  average noticeably more requests than clear days.)

## Live and self-refreshing

The dashboard builds its own warehouse on first run and rebuilds when the data is more than 12 hours old, so
a hosted copy stays current without anyone running anything. There is also a **Refresh data now** button.
To put it online for free, see [docs/DEPLOY.md](docs/DEPLOY.md) (Streamlit Community Cloud).

## How it maps to a modern data stack

Built to run **free and locally**, each layer standing in for a managed tool:

| Layer | This repo (free) | Managed equivalent |
|---|---|---|
| Ingest | `ingest/fetch.py` (CKAN datastore API) | Fivetran |
| Warehouse | DuckDB (`boston_311.duckdb`) | Snowflake |
| Transform + tests | **dbt Core** (`dbt/`) | dbt Cloud / Snowflake |
| BI / dashboards | Streamlit (`dashboard/app.py`) | Omni |
| AI assistant | `assistant/` (deterministic; optional Claude phrasing) | Claude |
| Eval + isolation + schedule | GitHub Actions (`.github/workflows/ci.yml`) | — |

## Run it

```bash
make setup      # venv + dependencies
make ingest     # pull fresh Boston 311 data
make build      # dbt build: models + tests
make eval       # known-answer eval of the assistant
make test       # neighborhood isolation tests
make dashboard  # open the Streamlit dashboard
```

`make all` runs ingest to build to eval to test. Nothing here needs an API key or a paid account. An
optional Claude phrasing layer uses `ANTHROPIC_API_KEY` if set, but the eval and tests never require it.

## What it demonstrates

A reproducible ingest to model to serve pipeline on live civic data; a metric defined once and tested;
dashboards for two audiences with explicit access rules; and an AI feature tested before anyone sees it,
with a known-answer eval and a neighborhood-isolation check wired into CI that also runs nightly.

### Honest limits

- Current year only by default (change `--year` in `ingest/fetch.py`); neighborhoods are the city's own
  labels, with blanks grouped as "Unknown".
- On-time reflects the city's SLA definition; "median days to close" covers closed cases only.
- Independent project, not affiliated with the City of Boston.

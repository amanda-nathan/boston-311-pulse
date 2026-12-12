# Boston 311 Pulse

**Is Boston's 311 handling requests on time, and is every neighborhood served the same?**

A small, end-to-end analytics app on live city data: raw API → warehouse → one tested metric → dashboards →
an AI assistant you can trust → CI. Built free and local, mapped onto managed cloud tools.

**▶ Live app:** https://boston-311-pulse-xtsqjj6zsdw2wr3ega9whv.streamlit.app/

---

## The finding

Citywide on-time rate is **~55–61%**, but it ranges from about **50%** (Downtown, Charlestown) to **76%**
(Mattapan). The honest citywide number is **case-weighted** (every request counts once); a plain average of
neighborhood rates runs a few points higher and is shown only for contrast. Snow days see noticeably more
requests than clear days (shown as a correlation, not a cause).

## What it does

- **Map** — neighborhoods shaded by on-time rate (City of Boston boundaries); click one to drill in.
- **Ranked bars + scatter** — switch the metric (on-time %, requests, median days, …); scatter shows volume
  vs. performance.
- **Per-neighborhood + trends** — one neighborhood's numbers and its month-by-month / complaint-type trends.
- **AI assistant** — answers 311 questions for a neighborhood or citywide, **only from the tested data**
  (it phrases, never computes), declines other neighborhoods and off-topic questions. Bring any provider
  (Claude, OpenAI, Grok, Groq, OpenRouter, a local model) or use the free keyword mode.

A click on the map flows through every view and both the bar and table highlight it.

## How it's built to be trusted

- **One metric, defined once and tested:** [`mrt_citywide_responsiveness`](dbt/models/marts/mrt_citywide_responsiveness.sql).
  Everything reads from the [dbt marts](dbt/models/marts); keys are unique/not-null and a
  [join-integrity test](dbt/tests/assert_daily_conserves_cases.sql) proves no rows are lost or duplicated.
- **Row-level isolation:** the assistant for one neighborhood can't read another's row —
  [`assistant/scope.py`](assistant/scope.py), proven by [`tests/test_isolation.py`](tests/test_isolation.py).
- **The AI is tested before anyone sees it:** a known-answer eval ([`eval/run_eval.py`](eval/run_eval.py))
  grades the assistant's answers; it runs (free, model-free) in [CI](.github/workflows/ci.yml) on every push
  and nightly.

## Data (public, free)

| Source | Use |
|---|---|
| [City of Boston 311](https://data.boston.gov/dataset/311-service-requests) (CKAN, no key) | service requests |
| [Open-Meteo](https://open-meteo.com/) (no key) | daily weather, joined by date |
| [City of Boston neighborhood boundaries](https://gis.boston.gov/) (ArcGIS GeoJSON) | the map polygons |

## Stack (free locally → managed equivalent)

| Layer | This repo | Managed |
|---|---|---|
| Ingest | [`ingest/`](ingest) (Python over public APIs) | Fivetran |
| Warehouse | DuckDB | Snowflake |
| Transform + tests | **dbt Core** ([`dbt/`](dbt)) | dbt Cloud |
| Dashboard | Streamlit ([`dashboard/app.py`](dashboard/app.py)) | Omni |
| AI assistant | [`assistant/`](assistant) (deterministic core + any model) | Claude / OpenAI |
| Eval + isolation + schedule | [GitHub Actions](.github/workflows/ci.yml) | — |

## Run it

```bash
make setup      # venv + deps
make all        # ingest → dbt build → eval → tests
make dashboard  # open the Streamlit app
```

No API key or paid account needed. A committed data snapshot makes cold starts fast; **Refresh data now**
(in the app) or `make ingest` pulls live. To host it yourself, see [docs/DEPLOY.md](docs/DEPLOY.md). How AI
was used and kept honest: [docs/AI_USAGE_LOG.md](docs/AI_USAGE_LOG.md).

## Honest limits

City of Boston only (surrounding towns aren't in this 311 system). On-time follows the city's SLA; median
days covers closed cases and reflects each neighborhood's request mix. Independent project, not affiliated
with the City of Boston.

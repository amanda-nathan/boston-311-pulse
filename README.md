# Boston 311 Pulse

**Is Boston's 311 handling requests on time, and is every neighborhood served the same?**

A small, end-to-end analytics app on live city data: raw API → warehouse → one tested metric → dashboards →
an AI assistant you can trust → CI. Built free and local, mapped onto managed cloud tools.

**▶ Live app:** https://boston-311-pulse-xtsqjj6zsdw2wr3ega9whv.streamlit.app/

---

## The finding

Citywide, **about 66%** of 2026's 311 requests were handled on time, but it ranges from about **49%**
(Chinatown) and **52%** (Downtown) to **73%** (Beacon Hill). The honest citywide number is **case-weighted**
(every request counts once); a plain average of neighborhood rates differs by a few points and is shown only
for contrast.

**"Closed" isn't "fixed."** Reading the note the city writes when it closes a case: about **36%** of closed
cases say work was done or a ticket issued, **10%** say someone checked and found nothing, **5%** were referred
elsewhere, and **44%** don't say what happened. The on-time rate counts all of them as handled.

## When the source moved (and how I caught it)

Boston moved 311 to a new system in 2026. The old system's file stopped getting new cases on **Nov 10**, but
its "last modified" date still updates every day, its name still says 2026, and it still has 190,000 rows.
This app first read only that file, and every check passed. I found it by checking the **newest case in the
data**, not the file's date. Now the pipeline reads both systems, counts each case once (cases re-entered in
the new system, and the city's own test records, are excluded and listed), and places every case in its
neighborhood by its coordinates, since the two systems label neighborhoods differently. Two new dbt tests,
[newest case is recent](dbt/tests/assert_newest_case_is_recent.sql) and
[no month falls off a cliff](dbt/tests/assert_no_monthly_volume_cliff.sql), fail the nightly run if this ever
happens again. Rebuilt on the old file alone, both fail.

## What it does

- **Map** — neighborhoods shaded by on-time rate (City of Boston boundaries); click one to drill in.
- **Ranked bars + scatter** — switch the metric (on-time %, requests, median days, …); scatter shows volume
  vs. performance.
- **Per-neighborhood + trends** — one neighborhood's numbers and its month-by-month / complaint-type trends,
  with volume split by city system so the switch can't pass for a change in demand.
- **What gets reported** — the most-reported requests citywide or per neighborhood, how closed cases were
  really closed (from the closure notes), and bike requests (abandoned bikes, racks, Bluebikes).
- **Data health box** — newest case, dbt test results, the assistant's eval score, the closure classifier's
  held-out score, and what's excluded and why, rechecked on every rebuild.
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
- **The text classifier is graded on notes it never saw:** closure notes are sorted by ordered rules
  ([`classify_closure`](dbt/macros/classify_closure.sql)). On the 80 notes the rules were written from they
  score 100%; on a **held-out** sample of 60 labeled afterward, **80%**, and CI gates on the held-out score
  ([`eval/run_closure_eval.py`](eval/run_closure_eval.py)). The misses are listed there. Label files hold case
  ids only; note text (which can include addresses and staff names) is never shown or committed.

## Data (public, free)

| Source | Use |
|---|---|
| [City of Boston 311](https://data.boston.gov/dataset/311-service-requests) (CKAN, no key) | service requests: the 2026 file (old system) and the "NEW SYSTEM" file, combined |
| [Open-Meteo](https://open-meteo.com/) (no key) | daily weather, joined by date |
| [City of Boston neighborhood boundaries](https://gis.boston.gov/) (ArcGIS GeoJSON) | the map polygons, and placing each case in a neighborhood |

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
days covers closed cases and reflects each neighborhood's request mix. The two city systems record slightly
different things (only the old one publishes cases staff opened themselves, and they set different target
dates), so compare volume and on-time within a system. The closure classifier is rules, not a model; its
misses lean toward "no detail." Independent project, not affiliated with the City of Boston.

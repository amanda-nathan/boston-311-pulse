"""Boston 311 Pulse dashboard: a citywide staff view and a single-neighborhood view over the same models.

Run:  streamlit run dashboard/app.py

Staff see every neighborhood, with thin-sample ones flagged. The neighborhood view shows one neighborhood's
own numbers plus citywide totals only, never naming another neighborhood, mirroring the assistant's isolation.
Numbers lead with counts, and the citywide rate is case-weighted, not a plain average.
"""
from __future__ import annotations
import sys
from pathlib import Path
import altair as alt
import duckdb
import pandas as pd
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import datetime as dt  # noqa: E402
import json  # noqa: E402
import os  # noqa: E402
import re  # noqa: E402
import subprocess  # noqa: E402
import urllib.request  # noqa: E402
import pydeck as pdk  # noqa: E402
from assistant import Scope, answer, answer_smart  # noqa: E402
from assistant.db import DB_PATH  # noqa: E402
from pulse_pipeline.refresh import REPO, build_warehouse, raw_present  # noqa: E402

# ColorBrewer "Blues" (sequential, colorblind-safe): light = lower on-time, dark = higher.
_BLUES = [(222, 235, 247), (198, 219, 239), (158, 202, 225), (107, 174, 214),
          (66, 146, 198), (33, 113, 181), (8, 81, 156), (8, 48, 107)]
_BOSTON_NEIGHBORHOODS_GEOJSON = ("https://gis.boston.gov/arcgis/rest/services/Basemaps/basemap_IPS/"
                                 "MapServer/17/query?where=1%3D1&outFields=*&f=geojson")


def _blue(rate: float, lo: float, hi: float) -> list:
    t = 0.0 if hi <= lo else (rate - lo) / (hi - lo)
    r, g, b = _BLUES[min(len(_BLUES) - 1, int(t * (len(_BLUES) - 1) + 0.5))]
    return [r, g, b, 190]


@st.cache_data(ttl=86400)
def boston_geojson():
    with urllib.request.urlopen(_BOSTON_NEIGHBORHOODS_GEOJSON, timeout=60) as r:
        return json.load(r)


@st.cache_data(ttl=300)
def assistant_provider() -> str:
    """Pick how the assistant understands questions: a free local model if Ollama is reachable, else Claude if a
    key is set, else keyword matching. The numbers always come from the tested data regardless."""
    try:
        urllib.request.urlopen("http://localhost:11434/api/tags", timeout=1.5)
        return "ollama"
    except Exception:
        pass
    return "anthropic" if os.environ.get("ANTHROPIC_API_KEY") else "none"

st.set_page_config(page_title="Boston 311 Pulse", layout="wide")
BLUE, AMBER, GRAY = "#2563eb", "#d97706", "#6b7280"


@st.cache_data
def load():
    con = duckdb.connect(str(DB_PATH), read_only=True)
    hoods = con.execute(
        """select neighborhood, map_area, cases_total, cases_closed, on_time_count, on_time_rate,
                  open_and_overdue, median_days_to_close, is_small
           from fct_neighborhood_responsiveness order by on_time_rate desc"""
    ).df()
    metric = con.execute("select * from mrt_citywide_responsiveness").df().iloc[0]
    trend = con.execute("select * from fct_monthly_trend order by month").df()
    types = con.execute("select * from fct_complaint_type order by cases_total desc").df()
    daily = con.execute(
        "select * from fct_daily_311_weather where temp_max_f is not null order by day").df()
    mapdata = con.execute("select * from fct_map_neighborhood").df()
    trend_nb = con.execute("select * from fct_monthly_trend_by_neighborhood").df()
    types_nb = con.execute("select * from fct_complaint_type_by_neighborhood").df()
    con.close()
    return hoods, metric, trend, types, daily, mapdata, trend_nb, types_nb


@st.cache_data
def load_more():
    """The tables behind the data-health box and the 'What gets reported' page."""
    con = duckdb.connect(str(DB_PATH), read_only=True)
    out = {
        "source": con.execute("select * from fct_source_health order by system desc").df(),
        "excluded": con.execute("select * from fct_excluded_cases order by cases desc").df(),
        "by_system": con.execute("select * from fct_monthly_by_system order by month").df(),
        "opened_by": con.execute("select * from fct_old_system_opened_by order by cases desc").df(),
        "reports": con.execute("select * from fct_reports_by_neighborhood").df(),
        "bike": con.execute("select * from fct_bike_requests").df(),
        "closures": con.execute("select * from fct_closure_outcomes").df(),
    }
    con.close()
    return out


def _run_quiet(script: str, *args: str) -> str:
    r = subprocess.run([sys.executable, str(REPO / script), *args], cwd=REPO, capture_output=True, text=True,
                       timeout=180, env={**os.environ, "BOSTON_311_DB": str(DB_PATH)})
    return r.stdout


@st.cache_data
def checks() -> dict:
    """Re-run the checks against the data this page is showing: dbt's tests (from the last build), the
    assistant's known-answer eval, and the closure-note classifier's held-out agreement."""
    out = {"tests": None, "eval": None, "closure": None, "meta": {}}
    rr = REPO / "dbt" / "target" / "run_results.json"
    if rr.exists():
        res = [r for r in json.loads(rr.read_text())["results"] if r["unique_id"].startswith("test.")]
        out["tests"] = {s: sum(1 for r in res if r["status"] == s) for s in ("pass", "warn", "fail", "error")}
        out["tests"]["warned"] = [r["unique_id"].split(".")[-1] for r in res if r["status"] == "warn"]
    try:
        _run_quiet("eval/build_questions.py")
        m = re.search(r"(\d+)/(\d+) questions passed", _run_quiet("eval/run_eval.py"))
        out["eval"] = (int(m.group(1)), int(m.group(2))) if m else None
    except Exception:
        pass
    try:
        m = re.search(r"held-out: (\d+)/(\d+)", _run_quiet("eval/run_closure_eval.py"))
        out["closure"] = (int(m.group(1)), int(m.group(2))) if m else None
    except Exception:
        pass
    meta = REPO / "data" / "raw" / "source_meta.json"
    if meta.exists():
        out["meta"] = json.loads(meta.read_text())
    return out


def _warehouse_current() -> bool:
    """True only if the DB exists and has the latest expected tables. Guards against a stale build from a
    previous deploy (an older schema) that is missing newer marts."""
    try:
        con = duckdb.connect(str(DB_PATH), read_only=True)
        for t in ("mrt_citywide_responsiveness", "fct_map_neighborhood", "fct_daily_311_weather"):
            con.execute(f"select 1 from {t} limit 1")
        # Probe columns the app relies on, so a schema change (not just a missing table) forces a rebuild.
        con.execute("select map_area from fct_neighborhood_responsiveness limit 1")
        con.execute("select 1 from fct_monthly_trend_by_neighborhood limit 1")
        # Tables added when the app started reading both of Boston's 311 systems.
        for t in ("fct_source_health", "fct_closure_outcomes", "fct_monthly_by_system", "fct_bike_requests"):
            con.execute(f"select 1 from {t} limit 1")
        con.close()
        return True
    except Exception:
        return False

if st.sidebar.button("Refresh data now"):
    with st.spinner("Pulling fresh 311 + weather and rebuilding..."):
        try:
            build_warehouse(ingest=True)
            load.clear(); load_more.clear(); checks.clear()
        except Exception as e:
            st.sidebar.error(f"Refresh failed: {e}")

if not _warehouse_current():
    # Cold start: if a data snapshot is committed, build from it (fast). Only pull live if no snapshot.
    fast = raw_present()
    msg = "Preparing the dashboard (a few seconds)..." if fast else "Pulling live data and building (about a minute)..."
    with st.spinner(msg):
        try:
            build_warehouse(ingest=not fast)
            load.clear(); load_more.clear(); checks.clear()
        except Exception as e:
            st.error(f"Could not build the warehouse automatically: {e}\n\n"
                     "You can build it manually: `make all` (or run ingest then `dbt build`).")
            st.stop()

hoods, metric, trend, types, daily, mapdata, trend_nb, types_nb = load()
more = load_more()
st.title("Boston 311 Pulse")
st.caption("Are 311 service requests handled on time, and is every neighborhood served the same? Real City of Boston open data.")


def _day(ts) -> str:
    return pd.to_datetime(ts).strftime("%b %-d, %Y")


# ---- Data health: is this data current, and did it pass its checks? ------------------------------------
_chk = checks()
_src = more["source"].set_index("system")
_newest = pd.to_datetime(_src["newest_case_at"]).max()
_age = (dt.date.today() - _newest.date()).days
with st.container(border=True):
    st.markdown("**Data health** · rechecked every time the data rebuilds")
    h1, h2, h3, h4 = st.columns(4)
    h1.metric("Newest case", _day(_newest), help="Measured from the data itself: the most recent 311 case it "
              "contains. A file's 'last updated' date isn't enough (see below).")
    h1.caption(("✅ current" if _age <= 3 else f"⚠️ {_age} days old: refresh, or the source has stopped"))
    t = _chk["tests"]
    if t:
        bad = t["fail"] + t["error"]
        h2.metric("dbt tests", f"{t['pass']} passed", help="Tests on the data and every metric: unique keys, "
                  "no case counted twice, every excluded case accounted for, newest case is recent, no month's "
                  "volume falls off a cliff.")
        h2.caption("✅ all passed" if not bad and not t["warn"] else
                   f"{'❌ ' + str(bad) + ' failed' if bad else ''} {'⚠️ ' + str(t['warn']) + ' warning(s)' if t['warn'] else ''}")
    if _chk["eval"]:
        ok, n = _chk["eval"]
        h3.metric("Assistant eval", f"{ok} of {n}", help="Known-answer questions, with answers computed "
                  "separately from the warehouse, replayed against the assistant.")
        h3.caption("✅ all correct" if ok == n else "❌ check the assistant")
    if _chk["closure"]:
        ok, n = _chk["closure"]
        h4.metric("Closure-note classifier", f"{ok / n:.0%}", help="Agreement with hand labels on a held-out "
                  "sample of closure notes the rules were never tuned on.")
        h4.caption(f"{ok} of {n} held-out notes match the hand label")
    meta = _chk["meta"]
    if "old" in _src.index:
        stamp = f" (its 'last updated' stamp says {_day(meta['old_system_last_modified'])})" \
            if meta.get("old_system_last_modified") else ""
        st.caption(
            f"Boston moved 311 to a new system in 2026. The old system's file stopped getting new cases on "
            f"{_day(_src.loc['old', 'newest_case_at'])}, but it still updates daily{stamp}, so a pipeline "
            "reading only that file looks current while missing every new case. This app reads both systems "
            "and checks the newest case, not the file date.")
    with st.expander("What's left out of the numbers, and why"):
        ex = more["excluded"].rename(columns={"system": "System", "excluded_because": "Left out because",
                                              "cases": "Cases"})
        st.dataframe(ex, hide_index=True, width="stretch")
        st.caption("Each case is counted once. A dbt test checks that every case is either counted or listed "
                   "here, so nothing disappears silently.")
    st.markdown("![nightly check](https://github.com/amanda-nathan/boston-311-pulse/actions/workflows/ci.yml/badge.svg) "
                "· the same checks run every night on a fresh pull of the city's data")

view = st.sidebar.radio("View", ["All neighborhoods", "My neighborhood", "Trends & types", "What gets reported"])
# Every page-1 visual is clickable: a map shape, a bar, a scatter dot or a table row. A click (stored in that
# widget's state from the previous run) is carried into the neighborhood selector BEFORE the selectbox is
# created, since a widget's state can't be set after it exists. So one click highlights that neighborhood
# across the whole page, and carries over to the other pages.
_CLICKABLE = ("nbhd_map", "bar_pick", "scatter_pick", "table_pick")


def _clicked_name(key: str) -> str | None:
    state = st.session_state.get(key)
    try:
        sel = (state.get("selection", state) if state else {}) or {}
        if key == "nbhd_map":
            objs = sel.get("objects", {}).get("neighborhoods", [])
            if not objs:
                return None
            area = (objs[0].get("properties", objs[0]) or {}).get("name")
            m = hoods[hoods["map_area"] == area].sort_values("cases_total", ascending=False)
            return m.iloc[0]["neighborhood"] if not m.empty else None
        if key == "table_pick":
            rows = sel.get("rows", [])
            return hoods.iloc[rows[0]]["neighborhood"] if rows else None
        pts = sel.get("pick", [])
        return pts[0].get("neighborhood") if pts else None
    except Exception:
        return None


for _k in _CLICKABLE:
    _name = _clicked_name(_k)
    if _name != st.session_state.get(f"_last_{_k}"):
        st.session_state[f"_last_{_k}"] = _name
        if _name:
            st.session_state["nbhd_select"] = _name
            st.session_state["_nbhd_chosen"] = True


def _clear_clicks() -> None:
    for k in _CLICKABLE:
        st.session_state.pop(k, None)
        st.session_state[f"_last_{k}"] = None


def _picked_in_sidebar() -> None:
    # A pick in the sidebar wins over an earlier click, and highlights that neighborhood on page 1 too.
    st.session_state["_nbhd_chosen"] = True
    _clear_clicks()


nbhd = st.sidebar.selectbox("Neighborhood (type to search)", sorted(hoods["neighborhood"].tolist()),
                            key="nbhd_select", on_change=_picked_in_sidebar)
st.sidebar.markdown("[View the code on GitHub](https://github.com/amanda-nathan/boston-311-pulse)")
st.sidebar.markdown("**AI for understanding questions**")
ai_mode = st.sidebar.selectbox(
    "Mode", ["Free (keyword, or local model)", "Bring your own key"],
    help="Free uses keyword matching in the cloud, or a free local model on a laptop. Or bring any "
         "provider's key. Keys are used only this session, never stored.")
# Each preset is (provider_path, base_url_or_None, default_model). Everything except Claude goes through the
# one OpenAI-compatible path, so a single menu covers OpenAI, Grok, Groq, OpenRouter, local servers, etc.
_PROVIDERS = {
    "Claude (Anthropic)": ("anthropic", None, "claude-opus-4-8"),
    "OpenAI": ("openai", "https://api.openai.com/v1", "gpt-4o-mini"),
    "xAI (Grok)": ("openai", "https://api.x.ai/v1", "grok-2-latest"),
    "Groq": ("openai", "https://api.groq.com/openai/v1", "llama-3.1-8b-instant"),
    "OpenRouter (one key, hundreds of models)": ("openai", "https://openrouter.ai/api/v1", "openai/gpt-4o-mini"),
    "Together": ("openai", "https://api.together.xyz/v1", "meta-llama/Llama-3.1-8B-Instruct-Turbo"),
    "Other / local server": ("openai", "http://localhost:1234/v1", "local-model"),
}
user_key, user_base_url, user_model, forced_provider = None, None, None, None
if ai_mode == "Bring your own key":
    choice = st.sidebar.selectbox("Provider", list(_PROVIDERS))
    p, du, dm = _PROVIDERS[choice]
    if du is not None:
        user_base_url = st.sidebar.text_input("Base URL", value=du)
    user_model = st.sidebar.text_input("Model", value=dm, help="Edit to any model your provider offers.")
    user_key = st.sidebar.text_input("API key", type="password", help="Used only this session, never stored.")
    forced_provider = p if user_key else None
    st.sidebar.caption("Tip: OpenRouter gives you Grok, Gemini, Llama, Claude and more through one key.")

with st.sidebar.expander("About / how this works"):
    _mode = {"ollama": "a free local AI model", "anthropic": "Claude",
             "none": "keyword matching (no AI model on this free host)"}[assistant_provider()]
    st.markdown(
        "**Data (public, no key):** live Boston 311 service requests (data.boston.gov) from both of the "
        "city's 311 systems (it switched systems in 2026), neighborhood boundaries (City of Boston GIS), and "
        "daily weather (Open-Meteo), joined by date. Each case is placed in its neighborhood by its "
        "coordinates, so both systems are grouped the same way.\n\n"
        "**Pipeline:** the data is modeled with dbt, where each number (like the on-time rate) is defined "
        "once and tested, then served here. The charts and the assistant all read from those tested tables.\n\n"
        "**The assistant:** it only answers from the tested numbers, so it cannot invent a figure, and it only "
        "speaks for the chosen neighborhood plus citywide totals. It never reports another neighborhood.\n\n"
        f"**Question understanding right now:** {_mode}. On a laptop it can use a free local model; in the "
        "cloud, full AI understanding can be turned on with a Claude key. Keen to add it if there's interest.\n\n"
        "*Independent project, not affiliated with the City of Boston.*"
    )

st.subheader("Citywide on-time rate")
c1, c2, c3 = st.columns(3)
_H_ONTIME = "On time = the city closed the request by its own service-level target date (SLA) for that request type."
_H_WEIGHTED = "Case-weighted: every request counts once, so busy neighborhoods carry their true weight. The honest citywide figure."
_H_NAIVE = "A plain average of each neighborhood's rate, which lets a quiet neighborhood count as much as a busy one. Shown only for contrast; do not quote it."
_H_REQUESTS = "A 311 service request: a report from a resident or city worker (pothole, missed trash, graffiti, streetlight, etc.)."
_H_MEDIAN = ("Median days to close: half of the closed requests took less time than this, half took more. "
             "Volume does not distort it (it is just the middle value), but it reflects the mix of request "
             "types a neighborhood reports, and it only counts closed cases, so pair it with Open & overdue.")

c1.metric("Case-weighted (use this)", f"{metric['on_time_rate_weighted']*100:.0f}%", help=_H_WEIGHTED)
c2.metric("Plain average of neighborhoods", f"{metric['on_time_rate_naive']*100:.0f}%", help=_H_NAIVE)
c3.metric("Requests this year", f"{int(metric['cases_total']):,}", help=_H_REQUESTS)
st.caption(
    f"{int(metric['cases_closed']):,} closed so far. The city's on-time flag matched the published dates on "
    f"{'all' if int(metric['flag_mismatches'])==0 else 'all but ' + format(int(metric['flag_mismatches']), ',')} closed cases, "
    "a basic data-trust check. Lead with the case-weighted rate, not the plain average."
)
with st.expander("What do these terms mean?"):
    st.markdown(
        "- **311 request:** a report from a resident or city worker, like a pothole, missed trash pickup, "
        "graffiti, or a broken streetlight.\n"
        "- **On time:** the city closed the request by its own target date (the service-level agreement, or "
        "SLA) for that kind of request. Different request types have different targets.\n"
        "- **On-time rate:** the share of requests that were handled on time.\n"
        "- **Case-weighted vs plain average:** case-weighted counts every request once (the honest citywide "
        "number); a plain average of neighborhood rates lets a quiet neighborhood count as much as a busy "
        "one, so it is shown only for contrast.\n"
        "- **Median days to close:** half of the closed requests took less time than this, half took more.\n"
        "- **Open & overdue:** still open past its target date.")
st.divider()

if view.startswith("All"):
    st.info("Every neighborhood, ranked by on-time rate. Pick a neighborhood in the left panel, or click one on "
            "the map, to highlight it everywhere on this page.")
    # The chosen neighborhood (sidebar pick or map click, kept in step above), or None to show all evenly.
    active = nbhd if st.session_state.get("_nbhd_chosen") else None
    _row = hoods[hoods["neighborhood"] == active].iloc[0] if active in set(hoods["neighborhood"]) else None
    sel_area = _row["map_area"] if _row is not None and pd.notna(_row["map_area"]) else None

    st.markdown("#### Map: on-time rate by neighborhood")
    st.caption("Darker blue = higher on-time rate. Only the City of Boston runs this 311 system, so only Boston neighborhoods are shaded; surrounding towns appear on the basemap for context only. Grey areas have no matched 311 label.")
    try:
        gj = boston_geojson()
        rates = {r.map_area: r for r in mapdata.itertuples()}
        vals = [r.on_time_rate for r in rates.values()]
        lo, hi = (min(vals), max(vals)) if vals else (0, 1)
        for f in gj["features"]:
            nm = f["properties"].get("name")
            m = rates.get(nm)
            if m is not None:
                f["properties"]["fill"] = _blue(m.on_time_rate, lo, hi)
                f["properties"]["on_time_pct"] = round(m.on_time_rate * 100)
                f["properties"]["cases_total"] = int(m.cases_total)
            else:
                f["properties"]["fill"] = [220, 220, 220, 120]
                f["properties"]["on_time_pct"] = "n/a"
                f["properties"]["cases_total"] = "n/a"
        layer = pdk.Layer("GeoJsonLayer", gj, id="neighborhoods", pickable=True, auto_highlight=True,
                          stroked=True, filled=True, get_fill_color="properties.fill",
                          get_line_color=[255, 255, 255], line_width_min_pixels=1)
        layers = [layer]
        if sel_area:
            # The chosen neighborhood gets an amber outline, drawn as its own layer on top.
            sel_gj = {"type": "FeatureCollection",
                      "features": [f for f in gj["features"] if f["properties"].get("name") == sel_area]}
            layers.append(pdk.Layer("GeoJsonLayer", sel_gj, id="selected", pickable=False, stroked=True,
                                    filled=False, get_line_color=[217, 119, 6], line_width_min_pixels=4))
        view_state = pdk.ViewState(latitude=42.32, longitude=-71.07, zoom=10.0)
        event = st.pydeck_chart(
            pdk.Deck(layers=layers, initial_view_state=view_state,
                     map_provider="carto", map_style=pdk.map_styles.CARTO_LIGHT,  # free basemap, no token
                     tooltip={"text": "{name}\nOn-time: {on_time_pct}%\nRequests: {cases_total}"}),
            on_select="rerun", selection_mode="single-object", key="nbhd_map")
        if st.button("Show all / reset selection"):
            _clear_clicks()
            st.session_state["_nbhd_chosen"] = False
            st.rerun()

        # Color legend: the blue gradient with the actual on-time-rate endpoints.
        stops = ", ".join(f"rgb({r},{g},{b}) {i/(len(_BLUES)-1)*100:.0f}%"
                          for i, (r, g, b) in enumerate(_BLUES))
        st.markdown(
            f'<div style="display:flex;align-items:center;gap:8px;font-size:0.85rem;opacity:0.85;">'
            f'<span>{lo*100:.0f}% on time</span>'
            f'<div style="flex:1;max-width:260px;height:12px;border-radius:6px;'
            f'background:linear-gradient(to right,{stops});border:1px solid #ddd;"></div>'
            f'<span>{hi*100:.0f}%</span></div>',
            unsafe_allow_html=True)
        st.caption("Click a neighborhood on the map, a bar, a dot or a table row (or pick one in the left "
                   "panel) to highlight it everywhere on this page; use Show all / reset to clear.")

        picked = None
        try:
            objs = event.selection["objects"].get("neighborhoods", [])
            if objs:
                picked = objs[0].get("properties", objs[0])
        except Exception:
            picked = None
        if picked and picked.get("on_time_pct") in (None, "n/a"):
            st.info(f"{picked.get('name')} has no matched 311 data in this file.")
    except Exception as e:
        st.caption(f"(Map unavailable right now: {e})")
    if _row is not None:
        st.markdown(f"**{active}**")
        m1, m2, m3 = st.columns(3)
        m1.metric("On-time rate", f"{_row['on_time_rate']*100:.0f}%", help=_H_ONTIME)
        m2.metric("Requests", f"{int(_row['cases_total']):,}", help=_H_REQUESTS)
        m3.metric("Median days to close", f"{_row['median_days_to_close']:.1f}"
                  if pd.notna(_row["median_days_to_close"]) else "n/a", help=_H_MEDIAN)
    plot = hoods.copy()
    _metric_opts = {
        "On-time rate (%)": ("on_time_rate", True, ".0f"),
        "Requests": ("cases_total", False, ","),
        "Closed": ("cases_closed", False, ","),
        "Median days to close": ("median_days_to_close", False, ".1f"),
        "Open & overdue": ("open_and_overdue", False, ","),
    }
    mlabel = st.selectbox("Rank bars by", list(_metric_opts), key="bar_metric",
                          help="Every neighborhood is always shown; the bars just re-sort by the metric "
                               "you pick, so a given neighborhood moves up or down the list.")
    mcol, is_pct, mfmt = _metric_opts[mlabel]
    plot["metric_val"] = plot[mcol] * (100 if is_pct else 1)
    if is_pct:
        plot["metric_val"] = plot["metric_val"].round(0)
    xscale = alt.Scale(domain=[0, 100]) if is_pct else alt.Scale(nice=True)
    hl = active if _row is not None else None  # the highlighted neighborhood in the charts and table
    if hl:
        # When a neighborhood is picked: it's amber, everyone else goes grey, and its name is labeled on it.
        plot["group"] = ["Selected" if n == hl else "Other" for n in plot["neighborhood"]]
        cscale = alt.Scale(domain=["Selected", "Other"], range=[AMBER, "#9aa0a6"])
    else:
        plot["group"] = ["Few requests (thin)" if small else "Reported" for small in plot["is_small"]]
        cscale = alt.Scale(domain=["Reported", "Few requests (thin)"], range=[BLUE, GRAY])
    # An explicit order, not sort="-x": with the highlight's label layered on top, "-x" falls back to A-Z.
    order = plot.sort_values("metric_val", ascending=False)["neighborhood"].tolist()
    yenc = alt.Y("neighborhood:N", title=None, sort=order,
                 axis=alt.Axis(labelOverlap=False, labelLimit=300))
    bar = alt.Chart(plot).mark_bar(cornerRadiusEnd=4).encode(
        x=alt.X("metric_val:Q", title=mlabel, scale=xscale),
        y=yenc,
        color=alt.Color("group:N", title=None, scale=cscale),
        tooltip=[alt.Tooltip("neighborhood:N", title="Neighborhood"),
                 alt.Tooltip("metric_val:Q", title=mlabel, format=mfmt),
                 alt.Tooltip("cases_total:Q", title="Requests", format=","),
                 alt.Tooltip("median_days_to_close:Q", title="Median days", format=".1f")],
    ).add_params(alt.selection_point(name="pick", fields=["neighborhood"], on="click"))
    chart = bar
    if hl:
        sel_df = plot[plot["group"] == "Selected"]
        label = alt.Chart(sel_df).mark_text(align="left", dx=5, color=AMBER, fontWeight="bold").encode(
            x="metric_val:Q", y=yenc, text="neighborhood:N")
        chart = bar + label
    st.markdown(f"#### {mlabel} by neighborhood")
    if hl:
        st.caption(f"Highlighting {hl} in amber; the rest are greyed. Click another bar to switch, or Show all / "
                   "reset to clear.")
    else:
        st.caption("Each bar is a neighborhood; click one to highlight it everywhere on this page. Thin-sample "
                   "neighborhoods are greyed; read their counts, not their rate.")
    st.altair_chart(chart.properties(height=max(520, len(plot) * 26)), width="stretch",
                    on_select="rerun", key="bar_pick")

    st.markdown("#### Volume vs on-time rate")
    st.caption("Each dot is a neighborhood. Right = more requests; up = handled on time more often. "
               "Busy-and-struggling neighborhoods sit in the lower right. Your pick is amber; click a dot to "
               "pick it.")
    sc = plot.copy()
    sc["on_time_pct"] = (sc["on_time_rate"] * 100).round(0)
    scatter = alt.Chart(sc).mark_circle(size=130, opacity=0.8).encode(
        x=alt.X("cases_total:Q", title="Requests this year (volume)"),
        y=alt.Y("on_time_pct:Q", title="On-time rate (%)", scale=alt.Scale(domain=[0, 100])),
        color=alt.Color("group:N", title=None, scale=cscale),
        tooltip=[alt.Tooltip("neighborhood:N", title="Neighborhood"),
                 alt.Tooltip("cases_total:Q", title="Requests", format=","),
                 alt.Tooltip("on_time_pct:Q", title="On-time %", format=".0f"),
                 alt.Tooltip("median_days_to_close:Q", title="Median days", format=".1f")],
    ).add_params(alt.selection_point(name="pick", fields=["neighborhood"], on="click"))
    if hl:
        sc_lab = alt.Chart(sc[sc["group"] == "Selected"]).mark_text(
            align="left", dx=7, color=AMBER, fontWeight="bold").encode(
            x="cases_total:Q", y="on_time_pct:Q", text="neighborhood:N")
        scatter = scatter + sc_lab
    st.altair_chart(scatter.properties(height=400), width="stretch", on_select="rerun", key="scatter_pick")

    tbl = pd.DataFrame({
        "Neighborhood": hoods["neighborhood"].values,
        "Requests": hoods["cases_total"].astype("Int64").values,
        "Closed": hoods["cases_closed"].astype("Int64").values,
        "On-time %": (hoods["on_time_rate"] * 100).round(0).astype("Int64").values,
        "Median days": hoods["median_days_to_close"].round(1).values,
        "Open & overdue": hoods["open_and_overdue"].astype("Int64").values,
    })
    styler = tbl.style.format({"Requests": "{:,}", "Closed": "{:,}", "On-time %": "{:.0f}",
                               "Median days": "{:.1f}", "Open & overdue": "{:,}"})
    if hl:
        sel_mask = (hoods["neighborhood"] == hl).to_numpy()
        styler = styler.apply(
            lambda row: ["background-color: #ffd6dd; color: #111" if sel_mask[row.name] else ""
                         for _ in row], axis=1)
    st.caption("Click a row to highlight that neighborhood everywhere on this page.")
    st.dataframe(styler, width="stretch", hide_index=True, on_select="rerun", selection_mode="single-row",
                 key="table_pick")
elif view == "My neighborhood":
    st.info("One neighborhood at a time. The assistant below uses only this neighborhood's rows plus citywide totals and declines other neighborhoods, the data-isolation pattern you'd use for partner-facing data.")
    name = nbhd  # chosen in the left sidebar
    st.caption(f"Showing {name}. Change it with the Neighborhood search in the left sidebar.")
    row = hoods[hoods["neighborhood"] == name].iloc[0]

    a, b, c = st.columns(3)
    a.metric("On-time rate", f"{row['on_time_rate']*100:.0f}%", help=_H_ONTIME)
    b.metric("Requests", f"{int(row['cases_total']):,}", help=_H_REQUESTS)
    c.metric("Median days to close", f"{row['median_days_to_close']:.1f}" if pd.notna(row['median_days_to_close']) else "n/a", help=_H_MEDIAN)
    if row["is_small"]:
        st.warning(f"Only {int(row['cases_total']):,} requests here, so read the count ({int(row['on_time_count'])} on time), not the rate.")

    comp = pd.DataFrame({"who": [name, "Citywide"],
                         "value": [row["on_time_rate"]*100, float(metric["on_time_rate_weighted"])*100]})
    chart = (alt.Chart(comp).mark_bar(cornerRadiusEnd=4, height=28).encode(
        x=alt.X("value:Q", title="On-time rate (%)", scale=alt.Scale(domain=[0, 100])),
        y=alt.Y("who:N", title=None, sort=None),
        color=alt.Color("who:N", scale=alt.Scale(domain=[name, "Citywide"], range=[BLUE, GRAY]), legend=None),
        tooltip=[alt.Tooltip("who:N", title=""), alt.Tooltip("value:Q", title="%", format=".0f")],
    ).properties(height=110))
    labels = chart.mark_text(align="left", dx=6, color="#374151").encode(text=alt.Text("value:Q", format=".0f"))
    st.altair_chart(chart + labels, width="stretch")

    st.markdown("#### Ask the 311 assistant")
    prov = forced_provider or assistant_provider()
    mode = {"ollama": "a free local model", "anthropic": "Claude",
            "openai": "your OpenAI-compatible model", "none": "keyword matching"}[prov]
    st.caption(f"It answers only for this neighborhood and citywide, and declines other neighborhoods. "
               f"Question understanding: {mode}. Every number comes from the tested data.")
    q = st.text_input("Question", "What is our 311 on-time rate?")
    if q:
        if prov in ("anthropic", "openai"):
            ans = answer_smart(Scope(name), q, provider=prov, model=user_model,
                               api_key=user_key or None, base_url=user_base_url)
        elif prov != "none":
            ans = answer_smart(Scope(name), q, provider=prov)
        else:
            ans = answer(Scope(name), q)
        (st.warning if ans.refused else st.success)(ans.text)

    with st.expander("About this assistant, and how it could be better"):
        st.markdown(
            "**What it does:** answers a fixed set of questions about this neighborhood and citywide, the "
            "on-time rate, the number of requests, the time to close, and the snow-vs-clear comparison, "
            "reading every number from the tested data. It phrases answers; it never computes or guesses a "
            "figure, and it declines other neighborhoods and anything outside 311.\n\n"
            "**Limits:** this is a demo, not a finished product. In the free cloud mode it matches on "
            "keywords, so unusual phrasings may not be understood, and it only knows the handful of question "
            "types above. It has no memory of previous questions.\n\n"
            "**To make it better:** turn on a model for free-form understanding (a free local model, or your "
            "own Claude key in the sidebar), add more question types backed by tested metrics, and grow the "
            "known-answer evaluation set that guards it so new answers stay correct before anyone sees them."
        )

elif view == "Trends & types":
    scope = st.radio("Show trends for", ["Citywide", nbhd], horizontal=True, key="trend_scope")
    if scope != "Citywide":
        trend = trend_nb[trend_nb["neighborhood"] == nbhd].sort_values("month")
        types = types_nb[types_nb["neighborhood"] == nbhd].sort_values("cases_total", ascending=False)
        st.info(f"Trends for {nbhd}. The weather comparison at the bottom stays citywide.")
    else:
        st.info("Citywide trends over time and by kind of request. Thin-volume types are greyed; read their count, not their rate.")

    t = trend.copy()
    t["month_label"] = pd.to_datetime(t["month"]).dt.strftime("%b")
    t["on_time_pct"] = (t["on_time_rate"] * 100).round(0)

    st.markdown("#### On-time rate by month")
    line = (
        alt.Chart(t).mark_line(point=True, strokeWidth=2, color=BLUE).encode(
            x=alt.X("month:T", title="Month"),
            y=alt.Y("on_time_pct:Q", title="On-time rate (%)", scale=alt.Scale(domain=[0, 100])),
            tooltip=[alt.Tooltip("month:T", title="Month"),
                     alt.Tooltip("on_time_pct:Q", title="On-time %", format=".0f"),
                     alt.Tooltip("cases_opened:Q", title="Opened", format=",")],
        ).properties(height=260)
    )
    st.altair_chart(line, width="stretch")

    st.markdown("#### Requests opened by month")
    if scope == "Citywide":
        bs = more["by_system"].copy()
        bs["System"] = bs["system"].map({"old": "Old 311 system", "new": "New 311 system"})
        vol = (
            alt.Chart(bs).mark_bar().encode(
                x=alt.X("month:T", title="Month"),
                y=alt.Y("cases_opened:Q", title="Requests opened", stack=True),
                color=alt.Color("System:N", title=None, sort=["Old 311 system", "New 311 system"],
                                scale=alt.Scale(domain=["Old 311 system", "New 311 system"], range=[GRAY, BLUE])),
                order=alt.Order("system:N", sort="descending"),
                tooltip=[alt.Tooltip("month:T", title="Month"), alt.Tooltip("System:N"),
                         alt.Tooltip("cases_opened:Q", title="Opened", format=",")],
            ).properties(height=240)
        )
        st.altair_chart(vol, width="stretch")
        st.caption("Boston moved 311 to a new system during 2026; by November nearly every case is in the new "
                   "one. The two record slightly different things (the old system also published cases city "
                   "staff opened themselves, like parking enforcement), so compare months within a system, not "
                   "straight across the switch. The current month is partial.")
    else:
        vol = (
            alt.Chart(t).mark_bar(cornerRadiusEnd=4, color=BLUE).encode(
                x=alt.X("month:T", title="Month"),
                y=alt.Y("cases_opened:Q", title="Requests opened"),
                tooltip=[alt.Tooltip("month:T", title="Month"), alt.Tooltip("cases_opened:Q", title="Opened", format=",")],
            ).properties(height=220)
        )
        st.altair_chart(vol, width="stretch")
        st.caption("Both city systems combined. Boston switched 311 systems during 2026, so a step around the "
                   "switch can reflect what each system records, not only what people reported. The current "
                   "month is partial.")

    st.markdown("#### On-time rate by kind of request (top 12 by volume)")
    st.caption("Categories from both city systems, which name some of the same requests differently. For "
               "what gets reported most in today's categories, see the What gets reported view.")
    ty = types.head(12).copy()
    ty["group"] = ty["is_small"].map({True: "Few requests (thin)", False: "Reported"})
    ty["on_time_pct"] = (ty["on_time_rate"] * 100).round(0)
    bar = (
        alt.Chart(ty).mark_bar(cornerRadiusEnd=4).encode(
            x=alt.X("on_time_pct:Q", title="On-time rate (%)", scale=alt.Scale(domain=[0, 100])),
            y=alt.Y("reason:N", title=None, sort="-x"),
            color=alt.Color("group:N", title=None,
                            scale=alt.Scale(domain=["Reported", "Few requests (thin)"], range=[BLUE, GRAY])),
            tooltip=[alt.Tooltip("reason:N", title="Type"),
                     alt.Tooltip("cases_total:Q", title="Requests", format=","),
                     alt.Tooltip("on_time_pct:Q", title="On-time %", format=".0f"),
                     alt.Tooltip("median_days_to_close:Q", title="Median days", format=".1f")],
        ).properties(height=360)
    )
    st.altair_chart(bar, width="stretch")

    st.markdown("#### Weather and demand: daily requests vs snowfall")
    st.caption("Second data source: daily Boston weather (Open-Meteo), joined to 311 by date. Each dot is a day.")
    if len(daily):
        dd = daily.copy()
        dd["snowfall_in"] = dd["snowfall_in"].fillna(0)
        dd["snow"] = dd["is_snow_day"].map({True: "Snow day", False: "No snow"})
        scatter = (
            alt.Chart(dd).mark_circle(opacity=0.7).encode(
                x=alt.X("snowfall_in:Q", title="Snowfall (inches)"),
                y=alt.Y("cases_opened:Q", title="Requests opened that day"),
                color=alt.Color("snow:N", title=None,
                                scale=alt.Scale(domain=["No snow", "Snow day"], range=[GRAY, BLUE])),
                tooltip=[alt.Tooltip("day:T", title="Date"),
                         alt.Tooltip("cases_opened:Q", title="Opened", format=","),
                         alt.Tooltip("snowfall_in:Q", title="Snow (in)", format=".1f"),
                         alt.Tooltip("temp_max_f:Q", title="High (F)", format=".0f")],
            ).properties(height=300).interactive()
        )
        st.altair_chart(scatter, width="stretch")
        snow = dd[dd["is_snow_day"]]["cases_opened"].mean()
        clear = dd[~dd["is_snow_day"]]["cases_opened"].mean()
        st.caption(f"On the {int(dd['is_snow_day'].sum())} snow days this year, Boston averaged "
                   f"{snow:,.0f} requests a day versus {clear:,.0f} on clear days.")

else:  # What gets reported
    rep = more["reports"].copy()
    rep["month"] = pd.to_datetime(rep["month"])
    months = sorted(rep["month"].unique())
    labels = [pd.Timestamp(m).strftime("%b %Y") for m in months]
    scope = st.radio("Show", ["Citywide", nbhd], horizontal=True, key="report_scope")
    # Default to July onward, when the city's new 311 system carries nearly every case; drag to change.
    default_start = next((lb for m, lb in zip(months, labels) if pd.Timestamp(m) >= pd.Timestamp("2026-07-01")),
                         labels[0])
    start_lb, end_lb = st.select_slider("Months", options=labels, value=(default_start, labels[-1]),
                                        key="report_months")
    m0, m1 = months[labels.index(start_lb)], months[labels.index(end_lb)]
    span = start_lb if start_lb == end_lb else f"{start_lb} to {end_lb}"
    in_range = lambda df: df[(pd.to_datetime(df["month"]) >= m0) & (pd.to_datetime(df["month"]) <= m1)]
    st.info(f"What people reported to 311, and what the city did about it: {span}"
            f"{'' if scope == 'Citywide' else ', ' + nbhd}. The slider starts at July because that's when the "
            "city's new 311 system took over; drag it to include earlier months.")
    if pd.Timestamp(m0) < pd.Timestamp("2026-07-01"):
        st.caption("Your range includes months from the old 311 system, which names some requests differently "
                   "(\"Parking Enforcement\" vs \"Illegal Parking\"), so one kind of request can appear twice, "
                   "and the old system also counted cases city staff opened themselves.")
    if pd.Timestamp(m1) == pd.Timestamp(months[-1]):
        st.caption(f"{labels[-1]} is still in progress, so it's a partial month.")

    st.markdown("#### Most-reported requests")
    r = in_range(rep)
    if scope != "Citywide":
        r = r[r["neighborhood"] == nbhd]
    top = (r.groupby(["topic", "system"], as_index=False)["cases_total"].sum()
           .sort_values("cases_total", ascending=False).head(10))
    if len(top):
        mixed = top["system"].nunique() > 1
        top["label"] = top["topic"] + (top["system"].map({"old": " (old system)", "new": ""}) if mixed else "")
        bar = alt.Chart(top).mark_bar(cornerRadiusEnd=4, color=BLUE).encode(
            x=alt.X("cases_total:Q", title=f"Requests, {span}"),
            y=alt.Y("label:N", title=None, sort="-x", axis=alt.Axis(labelLimit=300)),
            tooltip=[alt.Tooltip("label:N", title="Request"),
                     alt.Tooltip("cases_total:Q", title="Requests", format=",")],
        ).properties(height=320)
        st.altair_chart(bar + bar.mark_text(align="left", dx=4, color="#374151").encode(
            text=alt.Text("cases_total:Q", format=",")), width="stretch")
    else:
        st.caption("No requests in this range.")

    ob = more["opened_by"].set_index("opened_by")["cases"]
    if "City staff" in ob.index and ob.sum():
        st.caption(f"Not every 311 case is a complaint. In the old system, where it's recorded, "
                   f"{ob.get('City staff', 0) / ob.sum():.0%} of 2026 cases ({int(ob.get('City staff', 0)):,} of "
                   f"{int(ob.sum()):,}) were opened by city staff themselves, such as parking officers logging "
                   "enforcement. The new system doesn't record who opened a case.")

    st.markdown("#### Closed isn't the same as fixed")
    cl = in_range(more["closures"])
    if scope != "Citywide":
        cl = cl[cl["neighborhood"] == nbhd]
    cols = ["action_taken", "referred_elsewhere", "nothing_found", "duplicate", "not_done_or_pending", "no_detail"]
    names = {"action_taken": "Work done or ticket issued", "referred_elsewhere": "Referred elsewhere",
             "nothing_found": "Checked, nothing found", "duplicate": "Duplicate",
             "not_done_or_pending": "Not done or pending", "no_detail": "No detail in the note"}
    row = cl[cols].sum()
    total = int(row.sum())
    if total:
        oc = pd.DataFrame({"Outcome": [names[c] for c in cols], "cases": [int(row[c]) for c in cols]})
        oc["share"] = (oc["cases"] / total * 100).round(0)
        ob_chart = alt.Chart(oc).mark_bar(cornerRadiusEnd=4, color=BLUE).encode(
            x=alt.X("share:Q", title="% of closed cases", scale=alt.Scale(domain=[0, 100])),
            y=alt.Y("Outcome:N", title=None, sort=[names[c] for c in cols]),
            tooltip=[alt.Tooltip("Outcome:N"), alt.Tooltip("cases:Q", title="Cases", format=","),
                     alt.Tooltip("share:Q", title="%", format=".0f")],
        ).properties(height=230)
        st.altair_chart(ob_chart + ob_chart.mark_text(align="left", dx=4, color="#374151").encode(
            text=alt.Text("share:Q", format=".0f")), width="stretch")
        acc = _chk["closure"]
        st.caption(
            f"From the {total:,} cases opened {span}{'' if scope == 'Citywide' else ' in ' + nbhd} and closed "
            "since, read from the free-text note the city writes when it closes a case. The on-time rate counts "
            "every one of these as handled. Notes are sorted by tested rules"
            + (f" that matched hand labels on {acc[0]} of {acc[1]} held-out notes" if acc else "")
            + "; misses lean toward 'No detail', so 'Work done' is, if anything, undercounted. Note text is "
            "never shown here, since notes can include addresses and staff names.")
    else:
        st.caption("No closed cases in this range.")

    st.markdown("#### Bike requests")
    bk = in_range(more["bike"])
    if len(bk):
        bk = bk.groupby(["request_type", "system"], as_index=False)[["cases_total", "cases_closed", "on_time_count"]].sum()
        bk["System"] = bk["system"].map({"old": "Old system", "new": "New system"})
        bk["On-time %"] = (bk["on_time_count"] / bk["cases_total"] * 100).round(0)
        bk = bk.sort_values("cases_total", ascending=False)
        st.dataframe(bk[["request_type", "System", "cases_total", "cases_closed", "On-time %"]]
                     .rename(columns={"request_type": "Request", "cases_total": "Requests", "cases_closed": "Closed"}),
                     hide_index=True, width="stretch")
        st.caption(f"{int(bk['cases_total'].sum()):,} bike-related requests citywide, {span}: abandoned bikes, "
                   "racks and bike parking, and Bluebikes. Small numbers, so read the counts. The two city systems "
                   "set different target dates, so compare on-time rates within a system, not across them.")
    else:
        st.caption(f"No bike-related requests citywide, {span}.")

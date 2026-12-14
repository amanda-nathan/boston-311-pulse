"""Pull real Boston 311 service-request data (City of Boston open data, CKAN datastore, no key).

Boston moved 311 to a new system during 2026. Cases from the old system (12-digit case numbers) are in one
resource per year; cases from the new system ("BCS-" case numbers) are in a separate "NEW SYSTEM" resource.
The old 2026 resource stopped receiving new cases on Nov 10, 2026, but its "last modified" date still
updates daily, so a pipeline reading only that file looks current while silently missing every new case.
We pull both and combine them in dbt.

We keep the columns needed to measure responsiveness by neighborhood, plus the city's closure notes (for
the closure-outcome classifier) and coordinates (to place each case in a neighborhood the same way in both
systems). Street addresses are deliberately not kept.

Also pulls the City of Boston neighborhood boundaries, used both for the map and for placing cases.

Run:  python ingest/fetch.py --year 2026
"""
from __future__ import annotations
import argparse
import csv
import gzip
import json
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path


def _urlopen_retry(req, timeout: int = 120, attempts: int = 4):
    """Open a URL, retrying on transient network errors (public APIs occasionally time out)."""
    last = None
    for i in range(attempts):
        try:
            return urllib.request.urlopen(req, timeout=timeout)
        except Exception as e:  # noqa: BLE001 - retry any transient network failure
            last = e
            if i < attempts - 1:
                time.sleep(2 * (i + 1))
    raise last


RAW = Path(__file__).resolve().parent.parent / "data" / "raw"
CKAN = "https://data.boston.gov/api/3/action"
UA = {"User-Agent": "boston-311-pulse/0.1 (public-data demo)"}

# Old system: City of Boston 311 resource ids by year (the yearly CSVs exposed through the CKAN datastore).
RESOURCES = {
    2026: "1a0b420d-99f1-4887-9851-990b2a5a6e17",
    2025: "9d7c2214-4709-478a-a2e8-fb2020a5bb94",
    2024: "dff4d804-5031-443a-8409-8344efd0e5c8",
}
# New system (BCS- case numbers), one resource for all years.
NEW_SYSTEM = "254adca6-64ab-4c5c-9fc0-a6da622be185"

COLUMNS = [
    "case_enquiry_id", "open_dt", "sla_target_dt", "closed_dt", "on_time", "case_status",
    "closure_reason", "reason", "type", "department", "neighborhood", "city_council_district",
    "location_zipcode", "source", "latitude", "longitude",
]
NEW_COLUMNS = [
    "case_id", "open_date", "target_close_date", "close_date", "on_time", "case_status",
    "closure_reason", "closure_comments", "case_topic", "service_name", "assigned_department",
    "neighborhood", "city_council_district", "zip_code", "report_source", "latitude", "longitude",
]

BOUNDARIES = ("https://gis.boston.gov/arcgis/rest/services/Basemaps/basemap_IPS/"
              "MapServer/17/query?where=1%3D1&outFields=name&f=geojson")


def datastore_page(resource_id: str, columns: list[str], offset: int, limit: int) -> list[dict]:
    params = urllib.parse.urlencode({
        "resource_id": resource_id,
        "limit": limit,
        "offset": offset,
        "fields": ",".join(columns),
    })
    url = f"{CKAN}/datastore_search?{params}"
    with _urlopen_retry(urllib.request.Request(url, headers=UA), timeout=120) as r:
        payload = json.load(r)
    if not payload.get("success"):
        raise RuntimeError(f"CKAN error: {payload}")
    return payload["result"]["records"]


def last_modified(resource_id: str) -> str | None:
    """The city's own 'last modified' stamp for a resource (kept to show it can't be trusted alone)."""
    url = f"{CKAN}/resource_show?id={resource_id}"
    with _urlopen_retry(urllib.request.Request(url, headers=UA), timeout=60) as r:
        return json.load(r)["result"].get("last_modified")


def fetch_resource(resource_id: str, columns: list[str], out: Path) -> int:
    limit, offset, total = 20000, 0, 0
    # Gzipped: the snapshot is committed for fast cold starts, and DuckDB reads .csv.gz directly.
    with gzip.open(out, "wt", newline="") as f:
        w = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore")
        w.writeheader()
        while True:
            records = datastore_page(resource_id, columns, offset, limit)
            if not records:
                break
            for rec in records:
                w.writerow({c: rec.get(c) for c in columns})
            total += len(records)
            print(f"  fetched {total:,} rows...", file=sys.stderr)
            if len(records) < limit:
                break
            offset += limit
    return total


def fetch_boundaries() -> None:
    with _urlopen_retry(urllib.request.Request(BOUNDARIES, headers=UA), timeout=120) as r:
        (RAW / "neighborhoods.geojson").write_bytes(r.read())
    print("wrote data/raw/neighborhoods.geojson")


def fetch_year(year: int) -> None:
    rid = RESOURCES.get(year)
    if rid is None:
        raise SystemExit(f"No known resource id for year {year}. Known: {sorted(RESOURCES)}")
    RAW.mkdir(parents=True, exist_ok=True)

    n_old = fetch_resource(rid, COLUMNS, RAW / "service_requests.csv.gz")
    print(f"wrote data/raw/service_requests.csv.gz ({n_old:,} rows, old system, year {year})")
    n_new = fetch_resource(NEW_SYSTEM, NEW_COLUMNS, RAW / "service_requests_new.csv.gz")
    print(f"wrote data/raw/service_requests_new.csv.gz ({n_new:,} rows, new system)")

    # Record what the city says about each file, so the dashboard can show it next to the newest case.
    meta = {"old_system_last_modified": last_modified(rid),
            "new_system_last_modified": last_modified(NEW_SYSTEM),
            "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
    (RAW / "source_meta.json").write_text(json.dumps(meta, indent=2) + "\n")
    fetch_boundaries()


def main() -> int:
    ap = argparse.ArgumentParser(description="Fetch Boston 311 data (old and new system) for one year.")
    ap.add_argument("--year", type=int, default=2026)
    args = ap.parse_args()
    fetch_year(args.year)
    return 0


if __name__ == "__main__":
    sys.exit(main())

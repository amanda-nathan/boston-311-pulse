"""Pull real Boston 311 service-request data (City of Boston open data, CKAN datastore, no key).

Boston publishes one 311 resource per year on data.boston.gov, refreshed daily. We pull the current year
(fresh) via the CKAN datastore API and keep the columns needed to measure responsiveness by neighborhood:
when a case opened and closed, its SLA target, the city's own on-time flag, and where it was.

Run:  python ingest/fetch.py --year 2026
"""
from __future__ import annotations
import argparse
import csv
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

# City of Boston 311 resource ids by year (the yearly CSVs exposed through the CKAN datastore).
RESOURCES = {
    2026: "1a0b420d-99f1-4887-9851-990b2a5a6e17",
    2025: "9d7c2214-4709-478a-a2e8-fb2020a5bb94",
    2024: "dff4d804-5031-443a-8409-8344efd0e5c8",
}

COLUMNS = [
    "case_enquiry_id", "open_dt", "sla_target_dt", "closed_dt", "on_time", "case_status",
    "reason", "type", "department", "neighborhood", "city_council_district",
    "location_zipcode", "source",
]


def datastore_page(resource_id: str, offset: int, limit: int) -> list[dict]:
    params = urllib.parse.urlencode({
        "resource_id": resource_id,
        "limit": limit,
        "offset": offset,
        "fields": ",".join(COLUMNS),
    })
    url = f"{CKAN}/datastore_search?{params}"
    req = urllib.request.Request(url, headers={"User-Agent": "boston-311-pulse/0.1 (public-data demo)"})
    with _urlopen_retry(req, timeout=120) as r:
        payload = json.load(r)
    if not payload.get("success"):
        raise RuntimeError(f"CKAN error: {payload}")
    return payload["result"]["records"]


def fetch_year(year: int) -> None:
    rid = RESOURCES.get(year)
    if rid is None:
        raise SystemExit(f"No known resource id for year {year}. Known: {sorted(RESOURCES)}")
    RAW.mkdir(parents=True, exist_ok=True)
    out = RAW / "service_requests.csv"
    limit, offset, total = 20000, 0, 0
    with out.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS, extrasaction="ignore")
        w.writeheader()
        while True:
            records = datastore_page(rid, offset, limit)
            if not records:
                break
            for rec in records:
                w.writerow({c: rec.get(c) for c in COLUMNS})
            total += len(records)
            print(f"  fetched {total:,} rows...", file=sys.stderr)
            if len(records) < limit:
                break
            offset += limit
    print(f"wrote {out.relative_to(RAW.parent.parent)} ({total:,} rows, year {year})")


def main() -> int:
    ap = argparse.ArgumentParser(description="Fetch Boston 311 data for one year.")
    ap.add_argument("--year", type=int, default=2026)
    args = ap.parse_args()
    fetch_year(args.year)
    return 0


if __name__ == "__main__":
    sys.exit(main())

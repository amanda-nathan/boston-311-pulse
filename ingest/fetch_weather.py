"""Pull daily Boston weather from Open-Meteo's free historical archive (no API key).

A second, independent data source. Joined to 311 by date, it lets the dashboard ask whether request volume
and on-time performance move with the weather (snow days, storms).

Run:  python ingest/fetch_weather.py --year 2026
"""
from __future__ import annotations
import argparse
import csv
import datetime as dt
import json
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path


def urlopen_retry(req, timeout: int = 60, attempts: int = 4):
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
ARCHIVE = "https://archive-api.open-meteo.com/v1/archive"
BOSTON = (42.3601, -71.0589)


def fetch_year(year: int) -> None:
    start = f"{year}-01-01"
    # The archive lags a few days; cap the end at year-end or ~5 days ago, whichever is earlier.
    cap = dt.date.today() - dt.timedelta(days=5)
    end = min(dt.date(year, 12, 31), cap).isoformat()
    params = urllib.parse.urlencode({
        "latitude": BOSTON[0], "longitude": BOSTON[1],
        "start_date": start, "end_date": end,
        "daily": "temperature_2m_max,precipitation_sum,snowfall_sum",
        "temperature_unit": "fahrenheit", "precipitation_unit": "inch",
        "timezone": "America/New_York",
    })
    req = urllib.request.Request(f"{ARCHIVE}?{params}", headers={"User-Agent": "boston-311-pulse/0.1"})
    with urlopen_retry(req, timeout=60) as r:
        daily = json.load(r)["daily"]
    RAW.mkdir(parents=True, exist_ok=True)
    out = RAW / "weather.csv"
    with out.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["date", "temp_max_f", "precip_in", "snowfall_in"])
        for i, day in enumerate(daily["time"]):
            w.writerow([day, daily["temperature_2m_max"][i],
                        daily["precipitation_sum"][i], daily["snowfall_sum"][i]])
    print(f"wrote {out.relative_to(RAW.parent.parent)} ({len(daily['time'])} days, {start} to {end})")


def main() -> int:
    ap = argparse.ArgumentParser(description="Fetch daily Boston weather for one year.")
    ap.add_argument("--year", type=int, default=2026)
    args = ap.parse_args()
    fetch_year(args.year)
    return 0


if __name__ == "__main__":
    sys.exit(main())

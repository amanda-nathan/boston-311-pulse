"""Build the warehouse, so a running dashboard can serve data and stay current on its own.

Two speeds:
  - build_warehouse(ingest=False)  just runs `dbt build` on whatever raw CSVs are already present. Fast
    (~10-15s). Used on a cold start when a data snapshot is committed in the repo, so visitors don't wait
    for a full live pull.
  - build_warehouse(ingest=True)   pulls fresh Boston 311 + weather first, then builds. Used by the
    "Refresh data now" button and the nightly CI run.

dbt stays the single source of truth; this just invokes it.
"""
from __future__ import annotations
import os
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DBT_DIR = REPO / "dbt"
RAW = REPO / "data" / "raw"
DB = Path(os.environ.get("BOSTON_311_DB", REPO / "boston_311.duckdb"))
YEAR = os.environ.get("BOSTON_311_YEAR", "2026")


def raw_present() -> bool:
    return all((RAW / f).exists() for f in ("service_requests.csv.gz", "service_requests_new.csv.gz",
                                             "neighborhoods.geojson", "weather.csv"))


def _fresh(ttl_hours: float) -> bool:
    return DB.exists() and (time.time() - DB.stat().st_mtime) < ttl_hours * 3600


def ingest_sources() -> None:
    py = sys.executable
    subprocess.run([py, str(REPO / "ingest" / "fetch.py"), "--year", YEAR], check=True, cwd=REPO)
    subprocess.run([py, str(REPO / "ingest" / "fetch_weather.py"), "--year", YEAR], check=True, cwd=REPO)


def _dbt_build() -> None:
    env = {**os.environ, "BOSTON_311_DB": str(DB), "DBT_PROFILES_DIR": str(DBT_DIR)}
    # The dashboard rebuilds from whatever data it has, so a stale source WARNS here (the health box shows
    # it) instead of failing the page. The nightly CI run keeps it an error.
    subprocess.run(
        [sys.executable, "-m", "dbt.cli.main", "build",
         "--vars", f"{{raw_dir: {RAW}, freshness_severity: warn}}"],
        check=True, cwd=DBT_DIR, env=env,
    )


def build_warehouse(ingest: bool = True) -> Path:
    """Build the DB. With ingest=True, pull fresh data first; otherwise build from the CSVs on disk."""
    if ingest or not raw_present():
        ingest_sources()
    _dbt_build()
    return DB


def ensure_warehouse(force: bool = False, ttl_hours: float = 12.0) -> Path:
    if _fresh(ttl_hours) and not force:
        return DB
    return build_warehouse(ingest=True)


if __name__ == "__main__":
    print("built:", build_warehouse(ingest=True))

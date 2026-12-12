"""Rebuild the warehouse from live sources, so a running dashboard can stay current on its own.

ensure_warehouse() runs the same steps as `make all`'s data half: pull Boston 311 and weather, then
`dbt build`. It rebuilds when the DuckDB file is missing or older than `ttl_hours` (or when forced), so a
deployed app refreshes itself without a person running anything. dbt stays the single source of truth; this
just invokes it.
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


def _fresh(ttl_hours: float) -> bool:
    return DB.exists() and (time.time() - DB.stat().st_mtime) < ttl_hours * 3600


def ensure_warehouse(force: bool = False, ttl_hours: float = 12.0) -> Path:
    if _fresh(ttl_hours) and not force:
        return DB
    py = sys.executable
    subprocess.run([py, str(REPO / "ingest" / "fetch.py"), "--year", YEAR], check=True, cwd=REPO)
    subprocess.run([py, str(REPO / "ingest" / "fetch_weather.py"), "--year", YEAR], check=True, cwd=REPO)
    env = {**os.environ, "BOSTON_311_DB": str(DB), "DBT_PROFILES_DIR": str(DBT_DIR)}
    subprocess.run(
        [py, "-m", "dbt.cli.main", "build", "--vars", f"{{raw_dir: {RAW}}}"],
        check=True, cwd=DBT_DIR, env=env,
    )
    return DB


if __name__ == "__main__":
    print("built:", ensure_warehouse(force=True))

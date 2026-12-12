"""Locate and open the warehouse the dbt build produced. Read-only by default."""
from __future__ import annotations
import os
from pathlib import Path
import duckdb

REPO_ROOT = Path(__file__).resolve().parent.parent
DB_PATH = Path(os.environ.get("BOSTON_311_DB", REPO_ROOT / "boston_311.duckdb"))


def connect(read_only: bool = True) -> duckdb.DuckDBPyConnection:
    if not DB_PATH.exists():
        raise FileNotFoundError(
            f"{DB_PATH} not found. Build it first: run ingest/fetch.py then `dbt build` in dbt/."
        )
    return duckdb.connect(str(DB_PATH), read_only=read_only)

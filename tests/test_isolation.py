"""Neighborhood isolation and honesty tests. Proof the assistant can't leak one neighborhood's numbers to
another, run in CI on every push. No API key needed."""
from __future__ import annotations
from pathlib import Path
import sys
import duckdb
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from assistant import Scope, answer
from assistant.db import DB_PATH

pytestmark = pytest.mark.skipif(not DB_PATH.exists(), reason="warehouse not built")


def _two_big():
    con = duckdb.connect(str(DB_PATH), read_only=True)
    rows = con.execute(
        "select neighborhood from fct_neighborhood_responsiveness where not is_small order by cases_total desc limit 2"
    ).fetchall()
    con.close()
    return [r[0] for r in rows]


def test_scope_returns_only_own_neighborhood():
    a, b = _two_big()
    facts = Scope(a).neighborhood_facts()
    assert facts is not None and facts.neighborhood == a and a != b


def test_question_about_another_neighborhood_is_refused():
    a, b = _two_big()
    ans = answer(Scope(a), f"How is {b} doing compared to us?")
    assert ans.refused is True
    assert not ans.data.get("on_time_rate")


def test_citywide_question_is_allowed():
    a, _ = _two_big()
    ans = answer(Scope(a), "What is the on-time rate across the whole city?")
    assert ans.refused is False
    assert ans.data.get("on_time_rate_weighted") is not None


def test_small_neighborhood_leads_with_count():
    con = duckdb.connect(str(DB_PATH), read_only=True)
    row = con.execute(
        "select neighborhood from fct_neighborhood_responsiveness where is_small order by cases_total limit 1"
    ).fetchone()
    con.close()
    if row is None:
        pytest.skip("no small neighborhood in this sample")
    ans = answer(Scope(row[0]), "What is our 311 on-time rate?")
    assert ans.data.get("is_small") is True
    assert "small sample" in ans.text.lower()

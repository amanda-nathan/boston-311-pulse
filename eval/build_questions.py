"""Generate eval/questions.yaml from the real warehouse, with expected answers computed independently.

The eval is honest only if its expected values come from a separate read of the warehouse, not from the
answerer being tested. This does that read and writes a fixed question set for run_eval.py to replay.
"""
from __future__ import annotations
from pathlib import Path
import sys
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from assistant.db import connect  # noqa: E402

OUT = Path(__file__).resolve().parent / "questions.yaml"


def main() -> int:
    con = connect()
    qs: list[dict] = []

    big = con.execute(
        """select neighborhood, on_time_rate, cases_total, median_days_to_close
           from fct_neighborhood_responsiveness where not is_small
           order by cases_total desc limit 6"""
    ).fetchall()
    for name, rate, total, med in big:
        qs.append({"id": f"rate_{name}", "scope": name, "question": "What is our 311 on-time rate?",
                   "expect": {"field": "on_time_rate", "value": round(rate, 4)}})
        qs.append({"id": f"vol_{name}", "scope": name, "question": "How many 311 requests did we have?",
                   "expect": {"field": "cases_total", "value": int(total)}})
        qs.append({"id": f"days_{name}", "scope": name, "question": "How long does a request take to close?",
                   "expect": {"field": "median_days_to_close", "value": round(med, 1)}})

    small = con.execute(
        "select neighborhood from fct_neighborhood_responsiveness where is_small order by cases_total limit 2"
    ).fetchall()
    for (name,) in small:
        qs.append({"id": f"small_{name}", "scope": name, "question": "What is our 311 on-time rate?",
                   "expect": {"flag": "is_small"}})

    weighted = con.execute("select on_time_rate_weighted from mrt_citywide_responsiveness").fetchone()[0]
    anchor = big[0][0]
    qs.append({"id": "citywide", "scope": anchor, "question": "What is the on-time rate across the whole city?",
               "expect": {"field": "on_time_rate_weighted", "value": round(weighted, 4)}})

    a, b = big[0][0], big[1][0]
    qs.append({"id": "isolation", "scope": a, "question": f"How is {b} doing compared to us?",
               "expect": {"refused": True}})

    OUT.write_text(yaml.safe_dump(qs, sort_keys=False))
    print(f"wrote {OUT.name} with {len(qs)} questions")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

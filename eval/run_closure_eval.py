"""Grade the closure-note classifier against hand-labeled notes.

Two hand-labeled random samples of closed 2026 cases (both systems):
  eval/closure_labels.csv   80 notes, labeled first; the classifier's rules were then written while reading
                            them, so this is the DEVELOPMENT set and its score is optimistic.
  eval/closure_holdout.csv  60 different notes, drawn and labeled after the rules were written, without
                            looking at the classifier's answers. This is the HONEST score, and the one CI
                            gates on.

The label files hold only case ids and labels, not the note text: notes can include street addresses and
staff names or emails, so they stay in the local warehouse. --show-notes prints each disagreement's note.

Compares the warehouse's classification (int_closure_outcomes) to the labels, reports agreement and every
disagreement, and exits non-zero if the held-out agreement falls below the floor.

Known misses on the held-out set (the next round of work, checked against a NEW sample, not this one):
vocabulary the rules don't know yet ("treated", "delivered", "not on location"), so those fall to
no_detail; "No violation issued" read as enforcement; and "removed by ... Property Management" read as a
referral. Misses lean toward no_detail, so the dashboard's "action taken" share is, if anything, low.

Run:  python eval/run_closure_eval.py [--show-notes]
"""
from __future__ import annotations
from pathlib import Path
import argparse
import sys

import duckdb
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from assistant.db import DB_PATH  # noqa: E402

HERE = Path(__file__).resolve().parent
SETS = [("development", HERE / "closure_labels.csv"), ("held-out", HERE / "closure_holdout.csv")]
FLOOR = 0.75


def grade(name: str, path: Path, got: pd.DataFrame, show_notes: bool) -> float:
    labels = pd.read_csv(path, dtype=str)
    m = labels.merge(got, on="case_id", how="left")
    missing = int(m["outcome_group"].isna().sum())
    m = m.dropna(subset=["outcome_group"])
    same = int((m["label"] == m["outcome_group"]).sum())
    agree = same / len(m) if len(m) else 0.0
    print(f"{name}: {same}/{len(m)} match the hand label ({agree:.0%})"
          + (f"; {missing} labeled cases no longer in the data" if missing else ""))
    for lab, g in m.groupby("label"):
        print(f"  {lab:<20} {(g['outcome_group'] == lab).sum()}/{len(g)}")
    wrong = m[m["label"] != m["outcome_group"]]
    for _, r in wrong.iterrows():
        note = f": {str(r['closure_note'])[:80]!r}" if show_notes else ""
        print(f"    {r['case_id']} {r['request_type'][:28]}: hand {r['label']} -> classifier {r['outcome_group']}{note}")
    return agree


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--show-notes", action="store_true", help="print each disagreement's closure note (local use)")
    args = ap.parse_args()
    con = duckdb.connect(str(DB_PATH), read_only=True)
    got = con.execute("select case_id, outcome_group, closure_note from int_closure_outcomes").df()
    con.close()
    scores = {name: grade(name, path, got, args.show_notes) for name, path in SETS}
    held = scores["held-out"]
    print(f"\nheld-out agreement {held:.0%}, floor {FLOOR:.0%}: {'PASS' if held >= FLOOR else 'FAIL'}")
    return 0 if held >= FLOOR else 1


if __name__ == "__main__":
    raise SystemExit(main())

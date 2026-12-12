"""Replay the known-answer eval against the 311 assistant and report a pass rate.

Two modes:
  --provider none    (default) grades the deterministic answer's structured data. Free, no model, runs in CI.
  --provider ollama  rephrases each answer with a FREE local model and grades the MODEL'S OWN TEXT for the
                     correct number. This is the real "test the AI" mode: it catches a model that rounds
                     wrong, drops a figure, or invents one. Needs Ollama running (e.g. `ollama pull qwen3:8b`).
  --provider anthropic  same, through the Claude API (needs ANTHROPIC_API_KEY).

Isolation questions are always graded on the deterministic layer: the model is never handed another
neighborhood's numbers, so isolation holds by construction and does not depend on the model.

Non-zero exit on any failure, so CI treats a regression as a build failure.
"""
from __future__ import annotations
import argparse
import math
from pathlib import Path
import sys
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from assistant import Scope, answer  # noqa: E402
from assistant import llm  # noqa: E402

QUESTIONS = Path(__file__).resolve().parent / "questions.yaml"

PCT_FIELDS = {"on_time_rate", "on_time_rate_weighted", "on_time_rate_naive"}
DAY_FIELDS = {"median_days_to_close"}


def expected_strings(field: str, value) -> list[str]:
    if field in PCT_FIELDS:
        # Accept the rounded form the deterministic text uses AND the more precise raw value, since a
        # faithful model may echo either (e.g. "71%" or "71.25%"); both are correct.
        p = float(value) * 100
        cands = {f"{round(p)}%", f"{round(p)} percent", f"{p:.1f}%", f"{p:.2f}%"}
        return list(cands)
    if field in DAY_FIELDS:
        return [f"{float(value):.1f}"]
    v = int(round(float(value)))
    return [f"{v:,}", str(v)]


def check(q: dict, provider: str, model: str | None) -> tuple[bool, str]:
    ans = answer(Scope(q["scope"]), q["question"])
    exp = q["expect"]

    if exp.get("refused"):
        return ans.refused, "expected a refusal (isolation)"
    if "flag" in exp:
        ok = bool(ans.data.get("is_small")) and "small sample" in ans.text.lower()
        return ok, "expected a small-sample count, not a firm rate"

    if "field" not in exp:
        return False, "no checkable expectation"

    if provider == "none":
        got = ans.data.get(exp["field"])
        if got is None:
            return False, f"answer missing field {exp['field']}"
        tol = max(0.01, abs(float(exp["value"])) * 0.01)
        return math.isclose(float(got), float(exp["value"]), abs_tol=tol), \
            f"expected {exp['field']}={exp['value']}, got {got}"

    # Model mode: grade the model's phrased text for the expected number.
    text = llm.rephrase(ans, provider=provider, model=model).lower()
    wanted = expected_strings(exp["field"], exp["value"])
    ok = any(w.lower() in text for w in wanted)
    return ok, f"model text missing {wanted}; said: {text[:120]!r}"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--provider", choices=["none", "ollama", "anthropic"], default="none")
    ap.add_argument("--model", default=None)
    args = ap.parse_args()

    qs = yaml.safe_load(QUESTIONS.read_text())
    passed, failures = 0, []
    print(f"grading with provider={args.provider}" + (f" model={args.model}" if args.model else ""))
    for q in qs:
        ok, why = check(q, args.provider, args.model)
        print(f"  [{'PASS' if ok else 'FAIL'}] {q['id']:<22} {q['question'][:44]}")
        if ok:
            passed += 1
        else:
            failures.append(f"{q['id']}: {why}")
    print(f"\n{passed}/{len(qs)} questions passed")
    if failures:
        print("\nFailures:")
        for f in failures:
            print("  -", f)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

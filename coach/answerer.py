"""The 311 coach answerer.

Deterministic by design: it reads only through a `Scope`, and every number it says traces to one modeled
field, so it is testable with a known-answer eval and safe against cross-neighborhood leakage.

Honesty rule: a neighborhood with too few cases (is_small) gets its count first and the rate flagged as
thin, never a confident percentage. Citywide figures are given case-weighted, with the naive average named
as the number not to lean on.

An optional Claude layer (coach/llm.py) can rephrase an Answer from these same facts; it never gets raw
database access. The eval and tests run against this deterministic layer, so they need no API key.
"""
from __future__ import annotations
import re
from dataclasses import dataclass, field
from functools import lru_cache
from .scope import Scope


@dataclass
class Answer:
    text: str
    data: dict = field(default_factory=dict)
    refused: bool = False


@lru_cache(maxsize=1)
def _other_names() -> list[str]:
    # Names usable to detect a reference to another neighborhood. Drop the generic/ambiguous ones.
    return [n for n in Scope.all_neighborhoods() if n not in ("Boston", "Unknown")]


def _mentions_other(scope: Scope, question: str) -> str | None:
    for name in _other_names():
        if name == scope.neighborhood:
            continue
        if re.search(r"\b" + re.escape(name) + r"\b", question, re.IGNORECASE):
            return name
    return None


def _pct(x: float) -> str:
    return f"{x * 100:.0f}%"


def answer(scope: Scope, question: str) -> Answer:
    q = question.lower().strip()
    n = scope.neighborhood_facts()
    if n is None:
        return Answer(f"I don't have 311 data for {scope.neighborhood}.", refused=True)

    # Help: what can this coach answer?
    help_words = ("what can i ask", "what can you", "what do you", "what should i ask", "help",
                  "examples", "example question", "how do i use", "what can i do", "options", "capabilities")
    if any(w in q for w in help_words):
        return Answer(
            f"I answer questions about 311 service requests for {n.neighborhood}, or citywide. Try:\n"
            f"- What is our on-time rate?\n"
            f"- How many requests did we have?\n"
            f"- How long do requests take to close?\n"
            f"- What is the citywide on-time rate?\n"
            f"I only cover 311 responsiveness, and I won't report another neighborhood's numbers.",
            data={"help": True},
        )

    # Citywide question (checked before the isolation guard so "how is the city doing" is not mistaken
    # for a question about a neighborhood).
    if any(w in q for w in ("citywide", "city wide", "the city", "overall", "all neighborhoods", "across boston", "whole city")):
        c = scope.city()
        return Answer(
            f"Citywide, {_pct(c.on_time_rate_weighted)} of the {c.cases_total:,} requests were handled on "
            f"time (case-weighted). A plain average of neighborhood rates would read "
            f"{_pct(c.on_time_rate_naive)}, {abs(c.gap_points)*100:.1f} points {'higher' if c.gap_points>0 else 'different'}, "
            f"because it lets a quiet neighborhood count as much as a busy one. The city's on-time flag "
            f"matched the published dates on {('all' if c.flag_mismatches==0 else f'all but {c.flag_mismatches:,}')} closed cases.",
            data=c.__dict__,
        )

    # Isolation guard: a question about another neighborhood is declined.
    other = _mentions_other(scope, question)
    if other:
        return Answer(
            f"I can only share {scope.neighborhood}'s own 311 numbers and citywide totals. "
            f"I can't pull another neighborhood's figures.",
            data={"blocked_reference": other}, refused=True,
        )

    # Volume.
    if any(w in q for w in ("how many", "volume", "requests", "cases", "count")):
        return Answer(
            f"{n.neighborhood} had {n.cases_total:,} 311 requests this year, {n.cases_closed:,} now closed "
            f"and {n.open_and_overdue:,} still open past their target.",
            data={"cases_total": n.cases_total, "cases_closed": n.cases_closed, "open_and_overdue": n.open_and_overdue},
        )

    # Speed.
    if any(w in q for w in ("how long", "days", "fast", "slow", "time to close", "turnaround")):
        if n.median_days_to_close is None:
            return Answer(f"{n.neighborhood} has no closed cases to measure a time from yet.")
        return Answer(
            f"In {n.neighborhood}, the median closed request took about {n.median_days_to_close:.1f} days.",
            data={"median_days_to_close": n.median_days_to_close},
        )

    # On-time / performance intent. Only answer the rate when the question actually asks about it.
    rate_words = ("on time", "on-time", "ontime", "sla", "rate", "perform", "how are we",
                  "how's", "how is", "doing", "served", "overdue", "late", "on track")
    if any(w in q for w in rate_words):
        if n.is_small:
            return Answer(
                f"{n.neighborhood} had only {n.cases_total:,} requests, so I'll give the count, not a firm rate: "
                f"{n.on_time_count:,} of {n.cases_total:,} were on time. Treat that as a small sample.",
                data={"is_small": True, "on_time_count": n.on_time_count, "cases_total": n.cases_total},
            )
        return Answer(
            f"{n.neighborhood}'s 311 on-time rate is {_pct(n.on_time_rate)} "
            f"({n.on_time_count:,} of {n.cases_total:,} requests), median close about {n.median_days_to_close:.1f} days.",
            data={"on_time_rate": n.on_time_rate, "on_time_count": n.on_time_count,
                  "cases_total": n.cases_total, "median_days_to_close": n.median_days_to_close},
        )

    # Out of scope: decline instead of answering a different question than was asked.
    bikeish = any(w in q for w in ("bike", "bicycle", "cyclist", "crash", "collision"))
    extra = (" This dataset is 311 service requests only, so it has no bike or crash data."
             if bikeish else "")
    return Answer(
        f"I can only answer about 311 service-request responsiveness for {n.neighborhood} or citywide: "
        f"the on-time rate, how many requests there were, and how long they take to close.{extra} "
        f"Ask \"what can I ask?\" to see examples.",
        data={"out_of_scope": True}, refused=True,
    )

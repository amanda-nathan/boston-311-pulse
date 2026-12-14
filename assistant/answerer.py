"""The 311 assistant.

Two ways in, same guarantees:
  - answer()        keyword routing. Deterministic, no model, used by the eval and CI.
  - answer_smart()  the LLM reads the question and picks the intent (so free-form phrasings work), then the
                    SAME fact builders answer it. The model chooses WHAT to look up; it never supplies a
                    number. Numbers always come from the Scope (the tested dbt marts), so the assistant cannot
                    invent or leak one. Falls back to keyword routing if the model is unavailable.

Both honor row-level isolation: a question about another neighborhood is declined.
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
    return [n for n in Scope.all_neighborhoods() if n not in ("Boston", "Unknown")]


def _mentions_other(scope: Scope, question: str) -> str | None:
    # Boundary names can combine places ("Allston/Brighton"), so each part counts as a mention too.
    own = {scope.neighborhood, *scope.neighborhood.split("/")}
    for name in _other_names():
        if name == scope.neighborhood:
            continue
        for alias in {name, *name.split("/")} - own:
            if re.search(r"\b" + re.escape(alias) + r"\b", question, re.IGNORECASE):
                return name
    return None


def _pct(x: float) -> str:
    return f"{x * 100:.0f}%"


# ---- fact -> Answer builders (shared by both routers) --------------------------------------------------

def a_help(n) -> Answer:
    return Answer(
        f"I answer questions about 311 service requests for {n.neighborhood}, or citywide. Try:\n"
        f"- What is our on-time rate?\n- How many requests did we have?\n"
        f"- How long do requests take to close?\n- What is the citywide on-time rate?\n"
        f"I only cover 311 responsiveness, and I won't report another neighborhood's numbers.",
        data={"help": True})


def a_citywide(scope: Scope) -> Answer:
    c = scope.city()
    return Answer(
        f"Citywide, {_pct(c.on_time_rate_weighted)} of the {c.cases_total:,} requests were handled on time "
        f"(case-weighted). A plain average of neighborhood rates would read {_pct(c.on_time_rate_naive)}, "
        f"{abs(c.gap_points)*100:.1f} points {'higher' if c.gap_points>0 else 'different'}, because it lets a "
        f"quiet neighborhood count as much as a busy one. The city's on-time flag matched the published dates "
        f"on {('all' if c.flag_mismatches==0 else f'all but {c.flag_mismatches:,}')} closed cases.",
        data=c.__dict__)


def a_decline_other(scope: Scope, other: str | None) -> Answer:
    return Answer(
        f"I can only share {scope.neighborhood}'s own 311 numbers and citywide totals. "
        f"I can't pull another neighborhood's figures.",
        data={"blocked_reference": other}, refused=True)


def a_volume(n) -> Answer:
    return Answer(
        f"{n.neighborhood} had {n.cases_total:,} 311 requests this year, {n.cases_closed:,} now closed and "
        f"{n.open_and_overdue:,} still open past their target.",
        data={"cases_total": n.cases_total, "cases_closed": n.cases_closed, "open_and_overdue": n.open_and_overdue})


def a_speed(n) -> Answer:
    if n.median_days_to_close is None:
        return Answer(f"{n.neighborhood} has no closed cases to measure a time from yet.")
    return Answer(f"In {n.neighborhood}, the median closed request took about {n.median_days_to_close:.1f} days.",
                  data={"median_days_to_close": n.median_days_to_close})


def a_rate(n) -> Answer:
    if n.is_small:
        return Answer(
            f"{n.neighborhood} had only {n.cases_total:,} requests, so I'll give the count, not a firm rate: "
            f"{n.on_time_count:,} of {n.cases_total:,} were on time. Treat that as a small sample.",
            data={"is_small": True, "on_time_count": n.on_time_count, "cases_total": n.cases_total})
    return Answer(
        f"{n.neighborhood}'s 311 on-time rate is {_pct(n.on_time_rate)} "
        f"({n.on_time_count:,} of {n.cases_total:,} requests), median close about {n.median_days_to_close:.1f} days.",
        data={"on_time_rate": n.on_time_rate, "on_time_count": n.on_time_count,
              "cases_total": n.cases_total, "median_days_to_close": n.median_days_to_close})


def a_weather(scope: Scope) -> Answer:
    w = scope.weather_effect()
    if w is None:
        return Answer("I don't have the weather data joined in yet.")
    return Answer(
        f"Citywide, on the {w['snow_days']} snow days this year Boston averaged {w['snow_avg']:,} 311 "
        f"requests a day versus {w['clear_avg']:,} on clear days. Heads up: that is a simple day-by-day "
        f"comparison, not cause and effect. Snow days tend to bring more snow and ice reports, but weekends, "
        f"holidays and one-off events also move daily volume, and this does not adjust for them.",
        data=w)


def a_out_of_scope(n, question: str) -> Answer:
    bikeish = any(w in question.lower() for w in ("bike", "bicycle", "cyclist", "crash", "collision"))
    extra = " This dataset is 311 service requests only, so it has no bike or crash data." if bikeish else ""
    return Answer(
        f"I can only answer about 311 service-request responsiveness for {n.neighborhood} or citywide: the "
        f"on-time rate, how many requests there were, and how long they take to close.{extra} "
        f"Ask \"what can I ask?\" to see examples.",
        data={"out_of_scope": True}, refused=True)


def _dispatch(scope: Scope, n, intent: str, question: str, other: str | None) -> Answer:
    if other:
        return a_decline_other(scope, other)
    return {
        "help": lambda: a_help(n),
        "citywide": lambda: a_citywide(scope),
        "volume": lambda: a_volume(n),
        "speed": lambda: a_speed(n),
        "on_time_rate": lambda: a_rate(n),
        "weather": lambda: a_weather(scope),
    }.get(intent, lambda: a_out_of_scope(n, question))()


# ---- keyword routing (deterministic; used by eval + CI) ------------------------------------------------

def answer(scope: Scope, question: str) -> Answer:
    q = question.lower().strip()
    n = scope.neighborhood_facts()
    if n is None:
        return Answer(f"I don't have 311 data for {scope.neighborhood}.", refused=True)

    if any(w in q for w in ("what can i ask", "what can you", "what do you", "what should i ask", "help",
                            "examples", "example question", "how do i use", "what can i do", "options", "capabilities")):
        return a_help(n)
    if any(w in q for w in ("citywide", "city wide", "the city", "overall", "all neighborhoods", "across boston", "whole city")):
        return a_citywide(scope)
    other = _mentions_other(scope, question)
    if other:
        return a_decline_other(scope, other)
    if any(w in q for w in ("weather", "snow", "snowfall", "rain", "storm", "temperature")):
        return a_weather(scope)
    if any(w in q for w in ("how many", "volume", "requests", "cases", "count")):
        return a_volume(n)
    if any(w in q for w in ("how long", "days", "fast", "slow", "time to close", "turnaround")):
        return a_speed(n)
    if any(w in q for w in ("on time", "on-time", "ontime", "sla", "rate", "perform", "how are we",
                            "how's", "how is", "doing", "served", "overdue", "late", "on track")):
        return a_rate(n)
    return a_out_of_scope(n, question)


# ---- LLM routing (the model understands the question; numbers still come from the marts) ---------------

def answer_smart(scope: Scope, question: str, provider: str = "ollama", model: str | None = None,
                 api_key: str | None = None, base_url: str | None = None) -> Answer:
    n = scope.neighborhood_facts()
    if n is None:
        return Answer(f"I don't have 311 data for {scope.neighborhood}.", refused=True)
    from . import llm
    routed = llm.route(question, scope.neighborhood, _other_names(), provider=provider, model=model,
                       api_key=api_key, base_url=base_url)
    if routed is None:
        return answer(scope, question)  # model unavailable -> keyword fallback
    other = routed.get("neighborhood")
    if other and other != scope.neighborhood and other in _other_names():
        return a_decline_other(scope, other)
    return _dispatch(scope, n, routed.get("intent", "out_of_scope"), question, None)

"""Neighborhood-level isolation, enforced in one place.

A `Scope` is bound to one neighborhood. Every neighborhood read goes through it and is filtered to that
neighborhood's own row. Citywide figures come only from the single pre-aggregated metric row, which names
no neighborhood. So a assistant built on this can speak for your neighborhood and the city as a whole, but
cannot pull another neighborhood's numbers. This is the layer the isolation test checks.
"""
from __future__ import annotations
from dataclasses import dataclass
from .db import connect


@dataclass(frozen=True)
class NeighborhoodFacts:
    neighborhood: str
    cases_total: int
    cases_closed: int
    on_time_count: int
    on_time_rate: float
    open_and_overdue: int
    median_days_to_close: float | None
    is_small: bool


@dataclass(frozen=True)
class CityFacts:
    on_time_rate_weighted: float
    on_time_rate_naive: float
    gap_points: float
    cases_total: int
    cases_closed: int
    median_days_to_close: float | None
    flag_mismatches: int


class Scope:
    def __init__(self, neighborhood: str):
        self.neighborhood = neighborhood

    def neighborhood_facts(self) -> NeighborhoodFacts | None:
        with connect() as con:
            row = con.execute(
                """select neighborhood, cases_total, cases_closed, on_time_count, on_time_rate,
                          open_and_overdue, median_days_to_close, is_small
                   from fct_neighborhood_responsiveness where neighborhood = ?""",
                [self.neighborhood],
            ).fetchone()
        return NeighborhoodFacts(*row) if row else None

    def city(self) -> CityFacts:
        with connect() as con:
            row = con.execute(
                """select on_time_rate_weighted, on_time_rate_naive, gap_points, cases_total,
                          cases_closed, median_days_to_close, flag_mismatches
                   from mrt_citywide_responsiveness"""
            ).fetchone()
        return CityFacts(*row)

    @staticmethod
    def all_neighborhoods() -> list[str]:
        with connect() as con:
            return [r[0] for r in con.execute(
                "select neighborhood from fct_neighborhood_responsiveness order by neighborhood").fetchall()]

    @staticmethod
    def weather_effect() -> dict | None:
        """Citywide: how daily request volume compares on snow days vs clear days (from the weather join)."""
        with connect() as con:
            row = con.execute(
                """select sum(case when is_snow_day then 1 else 0 end),
                          round(avg(case when is_snow_day then cases_opened end)),
                          round(avg(case when not is_snow_day then cases_opened end))
                   from fct_daily_311_weather where temp_max_f is not null"""
            ).fetchone()
        if not row or row[0] is None:
            return None
        return {"snow_days": int(row[0]), "snow_avg": int(row[1]), "clear_avg": int(row[2])}

"""From the network to the planner: cost of a road cell = c * (1 + lambda * P(delay)), lambda = 1.43 in our instance.

The city is cut into 7x7 ZONES (city.zones, D-22). What the control tower KNOWS about a zone in a slot (the evidence of the query):
  * weather today, rush hour now, public event in the zone today: always known (forecast, clock, calendar);
  * congestion: only if the zone's traffic sensor works in that slot (SENSOR_UP of the time). When it is down the network fills the gap:
    that is the "some information is missing" case of the task;
  * driver fatigue: never observed.
P(delay | that evidence) comes from exact inference (src/project/risk/exact.py) and gives one multiplier per zone and slot.

DayConditions draws the hidden truth of one day from the ground-truth simulator, so the daily simulation (Task 4) and the planner look at
the same day: the simulator uses the truth, the planner only `evidence()`.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

import numpy as np

from src import config as C
from src.project import api, city
from src.project.instance import PROJECT, ProjectConfig
from src.project.risk import exact
from src.project.risk import world_sim as W

SENSOR_UP = 0.70


@dataclass(frozen=True, eq=False)
class DayConditions:
    key: str
    weather: int
    event: dict                 # zone -> 0/1 (all day)
    rush: tuple                 # slot -> 0/1
    congestion: dict            # (zone, slot) -> 0/1
    sensor: dict                # (zone, slot) -> bool: is the congestion known?

    def evidence(self, zone, slot: int) -> dict:
        ev = {"weather": W.STATES["weather"][self.weather], "rush_hour": W.STATES["rush_hour"][self.rush[slot]],
              "public_event": W.STATES["public_event"][self.event[zone]]}
        if self.sensor[zone, slot]:
            ev["congestion"] = W.STATES["congestion"][self.congestion[zone, slot]]
        return ev

    def p_delay(self, zone, slot: int) -> float:
        return exact.p_delay(**self.evidence(zone, slot))

    def district_p_delay(self, district: str, slot: int) -> float:
        """Average over the district's cells (for summaries and the dispatcher's "is the east corridor risky?")."""
        cells = city.districts()[district]
        return sum(self.p_delay(city.zone_of(c), slot) for c in cells) / len(cells)


@lru_cache(maxsize=512)
def day_conditions(day: int, horizon: int = PROJECT.horizon_slots, seed_tag: str = "main") -> DayConditions:
    rng = C.derived_rng(f"project:risk:day:{seed_tag}:{day}")
    zs, p_event = list(city.zones()), dict(W.TRUE.p_event)
    w = int(rng.choice(3, p=W.TRUE.p_weather))
    event = {z: int(rng.random() < p_event[city.zone_district(z)]) for z in zs}
    rush = tuple(int(rng.random() < W.p_rush(W.TRUE, s)) for s in range(horizon))
    cong, sensor = {}, {}
    for s in range(horizon):
        for z in zs:
            cong[z, s] = int(rng.random() < W.p_congestion_high(W.TRUE, w, rush[s], event[z]))
            sensor[z, s] = bool(rng.random() < SENSOR_UP)
    return DayConditions(f"{seed_tag}:{day}", w, event, rush, cong, sensor)


def layer_from(p_by_zone: dict, risk_lambda: float) -> api.RiskLayer:
    """One multiplier per zone, as a grid the planner can read. The key holds the numbers, so equal layers share cached routes."""
    n, size = C.INSTANCE.n, city.ZONE_SIZE
    grid = np.ones((n, n))
    for (r, c), p in p_by_zone.items():
        grid[r * size:(r + 1) * size, c * size:(c + 1) * size] = 1 + risk_lambda * p
    return api.RiskLayer("risk:" + ",".join(f"{r}.{c}={1 + risk_lambda * p:.6f}" for (r, c), p in sorted(p_by_zone.items())), grid)


@lru_cache(maxsize=4096)
def _risk_layer(cond: DayConditions, slot: int, risk_lambda: float) -> api.RiskLayer:
    return layer_from({z: cond.p_delay(z, slot) for z in city.zones()}, risk_lambda)


def risk_layer(cond: DayConditions, slot: int, pcfg: ProjectConfig = PROJECT) -> api.RiskLayer:
    return _risk_layer(cond, slot, pcfg.risk_lambda)

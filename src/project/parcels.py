"""Seeded parcels for the CSP (Task 2) and the daily simulation (Task 4), and the slot-length rule.

A parcel = id, destination cell, class (standard / fragile / cold_chain), time window [first, last] slot (inclusive,
`window_width` slots long, inside the horizon). Everything is drawn with derived_rng (sha256 of the CMS IDs + a tag):
    daily instance   tag "project:parcels:daily:<day>"   parcels_per_day parcels   (Task 2 uses day 0)
    stress instance  tag "project:parcels:stress:0"      stress_parcels parcels
Destinations: city cells that are not the depot, a charging station or a road segment (a closure must reroute
vans, not delete a customer), and that the fuel network can serve (api.serviceable_cells, D-5b: some station reaches
the cell and the van can still get back to a station; cells outside that area can never be delivered by any van).
Several parcels may share a cell (two customers in one building).

Slot length (progress/DECISIONS.md D-1), a rule fixed BEFORE any scheduling:
    L = median over the day-0 parcels of the FUEL-AWARE round trip depot -> p -> depot (api.leg: the drive a van really
        makes, station detours included), rounded UP to a multiple of 5.
So a van can serve one typical parcel and come back within one slot; near parcels can share a slot.
(The plain round trip, without the tank, underestimates the real drive by ~40 % on this city, so it is not used.)

    python -m src.project.parcels          prints both instances' summary and the measured cost facts (with the stamp)
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from functools import lru_cache

import numpy as np

from src import config as C
from src.project import api, city
from src.project.instance import PROJECT, ProjectConfig


@dataclass(frozen=True)
class Parcel:
    pid: int
    dest: tuple
    cls: str            # "standard" | "fragile" | "cold_chain" (| "hazmat" in other instances)
    first: int          # first slot of the time window
    last: int           # last slot of the time window (inclusive)

    @property
    def special(self) -> bool:
        return self.cls != "standard"

    def in_window(self, slot: int) -> bool:
        return self.first <= slot <= self.last


@lru_cache(maxsize=4)
def destination_pool(oel_cfg: C.Config = C.DEFAULT) -> tuple:
    ct = api.city(oel_cfg)
    banned = set(ct.stations) | {ct.depot} | set(city.all_segment_cells(oel_cfg))
    ok = api.serviceable_cells(api.PLAIN, oel_cfg)          # D-5b: inside the fuel network
    return tuple(sorted(c for c in ct.cells if c not in banned and c in ok))


def _tag(kind: str, day: int, pcfg: ProjectConfig) -> str:
    base = f"project:parcels:{kind}:{day}"
    return base if pcfg.seed_tag == "main" else f"{base}:{pcfg.seed_tag}"


@lru_cache(maxsize=256)
def generate(kind: str = "daily", day: int = 0, n: int | None = None, pcfg: ProjectConfig = PROJECT) -> tuple:
    """The parcels of one instance (tuple of Parcel, ids 0..n-1). kind = "daily" or "stress"."""
    if kind not in ("daily", "stress"):
        raise ValueError("kind must be 'daily' or 'stress'")
    if n is None:
        n = pcfg.parcels_per_day if kind == "daily" else pcfg.stress_parcels
    rng = C.derived_rng(_tag(kind, day, pcfg))
    pool = destination_pool(pcfg.oel)
    probs = pcfg.class_probabilities()
    names = list(probs)
    dests = rng.choice(len(pool), size=n, replace=True)
    classes = rng.choice(len(names), size=n, p=[probs[c] for c in names])
    starts = rng.integers(0, pcfg.horizon_slots - pcfg.window_width + 1, size=n)
    return tuple(Parcel(i, pool[int(d)], names[int(k)], int(s), int(s) + pcfg.window_width - 1)
                 for i, (d, k, s) in enumerate(zip(dests, classes, starts)))


def round_trip(dest, oel_cfg: C.Config = C.DEFAULT, model=api.PLAIN) -> float:
    """Plain round trip cost depot -> dest -> depot (no tank limit)."""
    depot = api.city(oel_cfg).depot
    return api.cost(depot, dest, model, oel_cfg) + api.cost(dest, depot, model, oel_cfg)


def fuel_round_trip(dest, oel_cfg: C.Config = C.DEFAULT, model=api.PLAIN) -> float:
    """Round trip depot -> dest -> depot as a van really drives it (api.leg: tank + station detours, full at the depot)."""
    depot = api.city(oel_cfg).depot
    out = api.leg(depot, dest, None, model, oel_cfg)
    back = api.leg(dest, depot, out.arrive_fuel, model, oel_cfg)
    return out.cost + back.cost if out.ok and back.ok else math.inf


def derived_slot_length(pcfg: ProjectConfig = PROJECT) -> float:
    """D-1 rule: median fuel-aware round trip over the day-0 parcels, rounded up to a multiple of 5."""
    trips = [fuel_round_trip(p.dest, pcfg.oel) for p in generate("daily", 0, pcfg=pcfg)]
    return float(5 * math.ceil(float(np.median(trips)) / 5))


def slot_length(pcfg: ProjectConfig = PROJECT) -> float:
    """The slot length in travel-cost units: the config value if set, else the D-1 rule."""
    return float(pcfg.slot_length) if pcfg.slot_length is not None else derived_slot_length(pcfg)


def summary(parcels) -> dict:
    out = {"n": len(parcels)}
    for c in sorted({p.cls for p in parcels}):
        out[c] = sum(p.cls == c for p in parcels)
    out["distinct_cells"] = len({p.dest for p in parcels})
    return out


def facts(pcfg: ProjectConfig = PROJECT) -> dict:
    """Measured numbers the CSP design depends on (printed by __main__, recorded in the docs)."""
    ct = api.city(pcfg.oel)
    daily = generate("daily", 0, pcfg=pcfg)
    plain = np.array([round_trip(p.dest, pcfg.oel) for p in daily])
    fuel = np.array([fuel_round_trip(p.dest, pcfg.oel) for p in daily])
    return {"city_cells": len(ct.cells), "fuel_serviceable_cells": len(api.serviceable_cells(api.PLAIN, pcfg.oel)),
            "destination_pool": len(destination_pool(pcfg.oel)), "tank": ct.capacity,
            "plain_round_trip_min_med_max": (float(plain.min()), float(np.median(plain)), float(plain.max())),
            "fuel_round_trip_min_med_max": (float(fuel.min()), float(np.median(fuel)), float(fuel.max())),
            "plain_round_trips_over_tank": int((plain > (ct.capacity or math.inf)).sum()),
            "slot_length": slot_length(pcfg)}


if __name__ == "__main__":
    print(C.stamp())
    for kind in ("daily", "stress"):
        print(kind, summary(generate(kind)))
    for k, v in facts().items():
        print(f"{k:24s} {v}")
    print(C.stamp())

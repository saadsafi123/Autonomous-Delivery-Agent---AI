"""Task 3 ground truth: a simulator of delivery conditions. The Bayesian network never sees the numbers in this file; it only sees
the simulated days (src/project/risk/network.py counts them).

One simulated run = one delivery context (a place in a time slot; the place has a district) and whether a van driving there was delayed:

    weather         clear / rain / storm
    rush_hour       no / yes
    public_event    no / yes       (instance cause)
    driver_fatigue  no / yes       (instance cause)
    congestion      low / high     <- weather, rush_hour, public_event
    delay           no / yes       <- congestion, weather, driver_fatigue

Our own model, and why (all numbers are assumptions, not measurements of a real city):
  * congestion is built from INDEPENDENT ADDED PRESSURES (rush hour is the strongest, then an event, then bad weather) passed through a
    logistic curve, so causes add up but never exceed 1.
  * delay: a jam is the main cause; bad weather slows a van even on an empty road; a tired driver is slower and makes mistakes.
  * the DISTRICT changes only how often there is an event (the east side hosts the venue). The SLOT changes rush hour (morning slots 2-3,
    evening slots 8-9) and fatigue (grows linearly over the day).
District and slot are not nodes of the network: they only change how often its root causes occur, and the dispatcher supplies the causes it
knows as evidence. The network's assumption that the root causes are independent holds exactly for the averaged runs: events depend on the
district only, and the rush slots are symmetric around midday, so rush hour is uncorrelated with a fatigue that grows linearly.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, replace

import numpy as np

from src import config as C
from src.project.city import DISTRICTS

NODES = ("weather", "rush_hour", "public_event", "driver_fatigue", "congestion", "delay")
STATES = {"weather": ("clear", "rain", "storm"), "rush_hour": ("no", "yes"), "public_event": ("no", "yes"),
          "driver_fatigue": ("no", "yes"), "congestion": ("low", "high"), "delay": ("no", "yes")}
RUSH_SLOTS = (2, 3, 8, 9)


@dataclass(frozen=True)
class TrueWorld:
    """The hidden parameters. Changing one of them changes the simulated days, never the network code."""
    p_weather: tuple = (0.60, 0.30, 0.10)                 # clear, rain, storm
    p_rush_in_rush_slot: float = 0.85                      # the rush is not there every day (holidays)
    p_rush_otherwise: float = 0.10
    p_event: tuple = (("north", 0.10), ("east", 0.40), ("south", 0.15), ("west", 0.10))
    p_fatigue_early: float = 0.10                          # grows linearly to p_fatigue_late over the day
    p_fatigue_late: float = 0.40
    # congestion: logit = base + pressures
    cong_base: float = -2.6
    cong_rush: float = 2.4
    cong_event: float = 1.9
    cong_weather: tuple = (0.0, 0.6, 1.3)
    # delay: logit = base + pressures
    delay_base: float = -3.0
    delay_congestion: float = 2.3
    delay_weather: tuple = (0.0, 0.7, 1.6)
    delay_fatigue: float = 1.0

    def with_(self, **kw):
        return replace(self, **kw)


TRUE = TrueWorld()


def _sig(x):
    return 1.0 / (1.0 + math.exp(-x))


def p_rush(world: TrueWorld, slot: int) -> float:
    return world.p_rush_in_rush_slot if slot in RUSH_SLOTS else world.p_rush_otherwise


def p_fatigue(world: TrueWorld, slot: int, horizon: int = 12) -> float:
    return world.p_fatigue_early + (world.p_fatigue_late - world.p_fatigue_early) * slot / max(1, horizon - 1)


def p_congestion_high(world: TrueWorld, weather: int, rush: int, event: int) -> float:
    return _sig(world.cong_base + world.cong_rush * rush + world.cong_event * event + world.cong_weather[weather])


def p_delay_yes(world: TrueWorld, congestion: int, weather: int, fatigue: int) -> float:
    return _sig(world.delay_base + world.delay_congestion * congestion + world.delay_weather[weather] + world.delay_fatigue * fatigue)


def sample_context(rng, slot: int, district: str, world: TrueWorld = TRUE, weather: int | None = None, horizon: int = 12) -> dict:
    """One draw of all six variables (as state indices) for a district and slot. `weather` can be fixed: it is the same
    everywhere in the city on one day."""
    w = int(rng.choice(3, p=world.p_weather)) if weather is None else int(weather)
    r = int(rng.random() < p_rush(world, slot))
    e = int(rng.random() < dict(world.p_event)[district])
    f = int(rng.random() < p_fatigue(world, slot, horizon))
    c = int(rng.random() < p_congestion_high(world, w, r, e))
    d = int(rng.random() < p_delay_yes(world, c, w, f))
    return {"weather": w, "rush_hour": r, "public_event": e, "driver_fatigue": f, "congestion": c, "delay": d}


def simulate(n: int, tag: str = "main", world: TrueWorld = TRUE, horizon: int = 12) -> np.ndarray:
    """n independent runs, each in a random slot and district. Returns an (n, 6) int array, columns in NODES order."""
    rng = C.derived_rng(f"project:risk:runs:{tag}")
    out = np.empty((n, len(NODES)), dtype=np.int8)
    for i in range(n):
        ctx = sample_context(rng, int(rng.integers(horizon)), DISTRICTS[int(rng.integers(4))], world, horizon=horizon)
        out[i] = [ctx[v] for v in NODES]
    return out


def true_cpt(node: str, world: TrueWorld = TRUE, horizon: int = 12) -> np.ndarray:
    """The hidden table behind a node (axes: parents in network order, then the node), to measure the error of the counted tables.
    Root causes are averaged over the uniform slots and districts of `simulate`."""
    if node == "weather":
        return np.array(world.p_weather)
    if node in ("rush_hour", "public_event", "driver_fatigue"):
        p = {"rush_hour": np.mean([p_rush(world, s) for s in range(horizon)]),
             "public_event": np.mean([q for _, q in world.p_event]),
             "driver_fatigue": np.mean([p_fatigue(world, s, horizon) for s in range(horizon)])}[node]
        return np.array([1 - p, p])
    if node == "congestion":
        t = np.array([[[p_congestion_high(world, w, r, e) for e in (0, 1)] for r in (0, 1)] for w in (0, 1, 2)])
    else:
        t = np.array([[[p_delay_yes(world, c, w, f) for f in (0, 1)] for w in (0, 1, 2)] for c in (0, 1)])
    return np.stack([1 - t, t], axis=-1)

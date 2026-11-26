"""Twist 2: fuel limit with charging stations (adds FUEL to the STATE and constrains TRANSITIONS).

Rules (all numbers are Config fields):
  * Tank holds `fuel_capacity` units, full at the depot at t=0.
  * A move burns fuel equal to the terrain cost of the cell ENTERED (mud/ford drain more).
  * You cannot make a move that needs more fuel than you have (that move is pruned).
  * Entering a charging station (or the depot) refuels to full, at no extra travel cost.
  * A SLIPPED move still burns fuel: in the simulator (src/sim.py) the agent really ENTERS the neighbour it
    slipped into, so it burns THAT cell's terrain cost (once), refuels if it is a station and delivers if it is a stop.
    (burn_on_slip below is only the Stage 0 helper for "an attempt that goes nowhere"; the simulator does not use it.)
  * Stranded states are pruned by the planner: if fuel is below the cheapest cost to reach ANY
    station or any still-undelivered stop (or the depot when it must return), nothing useful
    is reachable any more (see make_dead_fn).

Station placement is seeded (derived_rng("stations[:attempt]")) and VERIFIED:
  (1) our UCS finds a complete delivery under the fuel rules, and
  (2) the fuel-free optimum costs more than one tank, i.e. the twist really binds.
If a candidate set fails, the next attempt number is tried.
"""
from functools import lru_cache

from src import config as C
from src.twists.base import PRUNED, Twist
from src.twists.graph import component

MAX_ATTEMPTS = 200


class FuelTwist(Twist):
    name = "fuel_limit_with_charging_stations"

    def __init__(self, capacity, stations, info=None):
        self.capacity = capacity
        self.stations = frozenset(stations)       # includes the depot
        self.info = info or {}

    def init_extra(self):
        return self.capacity

    def next_extra(self, pos, nxt, terrain_cost, fuel):
        if terrain_cost > fuel:                   # cannot afford to enter
            return PRUNED
        return self.capacity if nxt in self.stations else fuel - terrain_cost


def burn_on_slip(fuel, terrain_cost):
    """Fuel left after a slipped move: the attempt burned fuel but did not enter a station.
    Returns None if the tank could not even cover the attempt."""
    return None if terrain_cost > fuel else fuel - terrain_cost


def make_dead_fn(full_stack, base_stack, cfg):
    """Return dead(pos, mask, extras) -> True when the state is stranded (provably cannot finish).

    Sound argument: reaching any cell X from `pos` costs at least d(pos->X) fuel (cheapest path on
    the one-way graph) before any refuel can happen, so if fuel < d to every station and every
    undelivered stop (and the depot when it must come home), the agent can never refuel or deliver.
    """
    from src.twists.verify import reverse_dists
    fuel = full_stack.get("fuel_limit_with_charging_stations")
    cells = component(full_stack.grid, tuple(cfg.start))
    stops = list(cfg.stops)
    targets = set(fuel.stations) | set(stops) | {tuple(cfg.start)}
    dist = reverse_dists(base_stack, targets, cells, metric="terrain")   # fuel burn, not travel cost
    station_min = {c: min(dist[s].get(c, float("inf")) for s in fuel.stations) for c in cells}
    fuel_pos = next(i for i, t in enumerate(full_stack.twists) if t is fuel)
    full_mask = (1 << len(stops)) - 1
    depot = tuple(cfg.start)

    def dead(pos, mask, extras):
        if mask == full_mask and not cfg.return_to_depot:
            return False                          # goal state, never prune
        f = extras[fuel_pos]
        need = station_min[pos]
        for i, s in enumerate(stops):
            if not mask >> i & 1:
                need = min(need, dist[s].get(pos, float("inf")))
        if mask == full_mask:                     # only the way home is left
            need = min(need, dist[depot].get(pos, float("inf")))
        return f < need

    return dead


def _pick_stations(cfg, attempt, cells):
    rng = C.derived_rng(C.tagged("stations", cfg) + (f"|{cfg.station_tag}" if cfg.station_tag else "") + (f":{attempt}" if attempt else ""))
    banned = {tuple(cfg.start)} | {tuple(s) for s in cfg.stops}
    pool = sorted(c for c in cells if c not in banned)
    pick = rng.choice(len(pool), cfg.n_stations, replace=False)
    return frozenset(pool[i] for i in pick) | {tuple(cfg.start)}


@lru_cache(maxsize=16)
def _choose(cfg):
    """Find the first attempt whose station set passes both feasibility checks."""
    from src.twists.build import build_stack
    from src.twists.verify import ucs_tour
    base_stack = build_stack(cfg.with_(fuel_limit=False))
    cells = component(C.INSTANCE.grid, tuple(cfg.start))
    unc = ucs_tour(base_stack, cfg.start, cfg.stops, cfg.return_to_depot)
    if not unc["found"]:
        raise RuntimeError("no delivery exists even without fuel limits")
    # Fuel burned = TERRAIN cost, even if another twist (fragile cargo) raises the travel cost.
    # So "does the twist bind?" asks: does the tour with the least terrain cost exceed one tank?
    burn = ucs_tour(build_stack(cfg.with_(fuel_limit=False, fragile_enabled=False)),
                    cfg.start, cfg.stops, cfg.return_to_depot)["cost"]
    binds = burn > cfg.fuel_capacity
    if not binds:
        raise RuntimeError(f"fuel_capacity {cfg.fuel_capacity} >= least fuel needed {burn}: "
                           "twist would not bind; lower the capacity")
    for attempt in range(cfg.station_attempt, cfg.station_attempt + cfg.station_attempts):
        stations = _pick_stations(cfg, attempt, cells)
        twist = FuelTwist(cfg.fuel_capacity, stations)
        stack = build_stack(cfg.with_(fuel_limit=False))
        stack.twists.append(twist)               # base rules + this candidate fuel twist
        dead = make_dead_fn(stack, base_stack, cfg)
        res = ucs_tour(stack, cfg.start, cfg.stops, cfg.return_to_depot, dead_fn=dead)
        if res["found"]:
            info = {"attempt": attempt, "feasible": True, "binds": binds,
                    "fuel_free_optimum": unc["cost"], "min_fuel_needed": burn, "fuel_optimum": res["cost"],
                    "fuel_penalty": res["cost"] - unc["cost"], "capacity": cfg.fuel_capacity,
                    "n_stations": len(stations) - 1, "component_cells": len(cells)}
            return stations, info
    raise RuntimeError(f"no feasible station set in {cfg.station_attempts} attempts; raise capacity/stations")


def build_fuel(cfg) -> FuelTwist:
    stations, info = _choose(cfg)
    return FuelTwist(cfg.fuel_capacity, stations, info)

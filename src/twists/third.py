"""Twist 3: fragile cargo with rough-terrain damage (changes the COST FUNCTION only).

One stop's parcel is fragile (`Config.fragile_stop`, picked with derived_rng("fragile")).
  * While that stop is NOT yet in the delivered set, entering a rough cell (mud or ford, the
    `rough_terrains` field) costs `fragile_multiplier` x its normal terrain cost.
  * After it is delivered, costs are normal again.
  * The surcharge is COST ONLY: it burns no extra fuel (fuel burn stays the terrain cost) and it
    adds nothing to the state. The twist is stateless (init_extra is None); it just READS the
    delivered bitmask that every search already carries in its state.

Contract: bit i of the `delivered` mask = Config.stops[i] (the order the searches use).
The move that ENTERS the fragile stop is still charged the surcharge if that cell is rough,
because the parcel is still on board when you drive into the cell.

Why it stays admissible: the surcharge only ever RAISES a move's cost (multiplier >= 1, checked
in build_fragile), so any lower bound computed from plain terrain costs is still a lower bound.
"""
from src import config as C
from src.twists.base import Twist
from src.twists.graph import free_neighbours


class FragileTwist(Twist):
    name = "fragile_cargo"

    def __init__(self, grid, fragile_stop, fragile_bit, multiplier, rough_codes, info=None):
        self.grid = grid
        self.fragile_stop = tuple(fragile_stop)
        self.bit = fragile_bit                    # position of the fragile stop in Config.stops
        self.multiplier = multiplier
        self.rough_codes = frozenset(rough_codes)  # terrain codes that damage the cargo
        self.info = info or {}

    def is_rough(self, cell):
        return int(self.grid[cell[0]][cell[1]]) in self.rough_codes

    def surcharge(self, cell, terrain_cost):
        """Extra cost of entering `cell` while the fragile parcel is on board."""
        return (self.multiplier - 1) * terrain_cost if self.is_rough(cell) else 0

    def step_cost(self, pos, nxt, cost, extra, delivered=0):
        if delivered >> self.bit & 1:             # fragile parcel already delivered: normal cost
            return cost
        terrain = C.cost_of(int(self.grid[nxt[0]][nxt[1]]))
        return cost + self.surcharge(nxt, terrain)


def resolve_fragile_stop(cfg):
    """The fragile stop to use. If cfg.fragile_stop is not one of cfg.stops (e.g. the viva changed
    the stops) fall back to a seeded pick among the new stops, so a live change never crashes."""
    stops = [tuple(s) for s in cfg.stops]
    if tuple(cfg.fragile_stop) in stops:
        return tuple(cfg.fragile_stop), "config"
    rng = C.derived_rng(C.tagged("fragile", cfg))
    return stops[int(rng.integers(len(stops)))], "derived-fallback"


def build_third(cfg) -> FragileTwist:
    if cfg.fragile_multiplier < 1:
        raise ValueError("fragile_multiplier must be >= 1 (below 1 the heuristics would stop being admissible)")
    stop, source = resolve_fragile_stop(cfg)
    stops = [tuple(s) for s in cfg.stops]
    unknown = [t for t in cfg.rough_terrains if t not in C.INSTANCE.terrain_cost]
    if unknown:
        raise ValueError(f"unknown rough terrain(s) {unknown}; use names from {list(C.INSTANCE.terrain_cost)}")
    codes = [code for code, name in C.TERRAIN_NAMES.items() if name in cfg.rough_terrains]
    info = {"fragile_stop": stop, "source": source, "multiplier": cfg.fragile_multiplier,
            "rough_terrains": tuple(cfg.rough_terrains)}
    return FragileTwist(C.INSTANCE.grid, stop, stops.index(stop), cfg.fragile_multiplier, codes, info)


def check_fragile_exposure(route, cfg=None):
    """Damage report for a route (list of cells, first = where we start). Meant as an LLM tool.

    Walks the route: every cell entered while the fragile parcel is still on board and rough
    counts as exposure. Returns
      damage_cost      extra cost caused by the surcharge on this route
      rough_cells      number of rough cells entered while carrying it
      cells_carrying   moves made while carrying it
      delivered        whether the route reaches the fragile stop (and at which step)
      route_cost       total travel cost with the twist (damage included)
    Raises ValueError for a route that is not a chain of adjacent free cells.
    """
    cfg = cfg or C.DEFAULT
    tw = build_third(cfg)
    grid, route = C.INSTANCE.grid, [tuple(c) for c in route]
    if not route:
        raise ValueError("route is empty")
    carrying = route[0] != tw.fragile_stop
    damage = rough = moves = total = 0
    delivered_step = 0 if not carrying else None
    for step, (a, b) in enumerate(zip(route, route[1:]), start=1):
        if b not in free_neighbours(grid, a):
            raise ValueError(f"step {step}: {a} -> {b} is not a move onto an adjacent free cell")
        terrain = C.cost_of(int(grid[b[0]][b[1]]))
        total += terrain
        if carrying:
            moves += 1
            extra = tw.surcharge(b, terrain)
            if extra:
                rough += 1
                damage += extra
                total += extra
            if b == tw.fragile_stop:              # delivered AFTER paying for this move
                carrying, delivered_step = False, step
    return {"fragile_stop": tw.fragile_stop, "damage_cost": damage, "rough_cells": rough,
            "cells_carrying": moves, "delivered": delivered_step is not None,
            "delivered_at_step": delivered_step, "route_cost": total}

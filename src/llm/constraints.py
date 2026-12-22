"""Planner constraints for the dispatcher (Part D): a wrapper around the Part B problem.  See docs/oel/part_d_llm_agent.md.

A dispatcher request can carry constraints our Part B planners did not have:
  stop_order       1-based stop numbers that must be delivered FIRST, in this order (the rest in any order)
  avoid_terrains   terrain names (road / grass / mud / ford) the route may not ENTER
  max_fuel         maximum TOTAL fuel burn of the whole route = sum of the terrain costs of every cell entered
                   (refuelling does not reduce it; the fragile surcharge is a cost, not fuel)
  forbidden_cells  cells the route may not enter

How they are enforced (all by filtering/extending the transition model, no change to the algorithms):
  * avoided terrains / forbidden cells / stop order: `ConstrainedProblem.successors` drops the move. A stop cell is a normal
    cell until it is delivered, so entering a later stop's cell early (which would deliver it) is dropped too.
  * max_fuel: the state gets a 4th element, the burn so far (`BurnTrackedProblem`); moves with
    burn + (lower bound of the remaining burn) > max_fuel are pruned. The lower bound is our own heuristic: its distance tables are
    in terrain cost, which IS the burn, so the pruning is sound.
With the default `Constraints()` nothing is wrapped: the plain Part B problem is searched and every earlier result is unchanged.
An impossible request returns status "infeasible" with a reason (cheap sound checks first, then an exhaustive search), never a crash.
"""
from __future__ import annotations

import time
from dataclasses import dataclass

from src import config as C
from src.game.context import get_context
from src.search.astar import astar
from src.search.bfs import bfs
from src.search.dfs_dls import dls
from src.search.greedy import greedy
from src.search.ids import ids
from src.search.problem import DeliveryProblem
from src.search.ucs import ucs

ALGORITHMS = ("astar", "ucs", "bfs", "greedy", "dls", "ids")
TERRAINS = tuple(C.TERRAIN_NAMES.values())                 # road, grass, mud, ford
MAX_NODES, MAX_SECONDS = 150_000, 25.0
_MEMO = {}


@dataclass(frozen=True)
class Constraints:
    stop_order: tuple = ()
    avoid_terrains: tuple = ()
    max_fuel: float | None = None
    forbidden_cells: tuple = ()

    def is_default(self):
        return not (self.stop_order or self.avoid_terrains or self.max_fuel is not None or self.forbidden_cells)

    def as_dict(self):
        return {"stop_order": list(self.stop_order), "avoid_terrains": list(self.avoid_terrains), "max_fuel": self.max_fuel,
                "forbidden_cells": [list(c) for c in self.forbidden_cells]}


def make_constraints(stop_order=(), avoid_terrains=(), max_fuel=None, forbidden_cells=()):
    """Normalise to a hashable Constraints (tuples, sorted terrains, int cells)."""
    return Constraints(tuple(int(s) for s in stop_order), tuple(sorted(set(avoid_terrains))),
                       None if max_fuel is None else float(max_fuel), tuple(sorted(tuple(int(x) for x in c) for c in forbidden_cells)))


def terrain_name(cell):
    return C.TERRAIN_NAMES[int(C.INSTANCE.grid[cell[0]][cell[1]])]


def burn_of(route):
    """Total fuel burn of a route (list of cells, first = start): the terrain cost of every cell entered."""
    return sum(C.cost_of(int(C.INSTANCE.grid[c[0]][c[1]])) for c in route[1:])


def delivery_order_of(route, stops):
    """1-based stop numbers in the order the route first enters them (entering a stop cell delivers it)."""
    order, seen = [], set()
    for c in route:
        c = tuple(c)
        if c in stops and c not in seen:
            seen.add(c)
            order.append(stops.index(c) + 1)
    return order


# ------------------------------------------------------------------ the wrapped problems
class ConstrainedProblem(DeliveryProblem):
    """Same state as DeliveryProblem; successors filtered by terrain, forbidden cells and stop order."""

    def __init__(self, base, cons):
        self.__dict__.update(base.__dict__)
        self.cons = cons
        self.avoid_codes = {code for code, name in C.TERRAIN_NAMES.items() if name in cons.avoid_terrains}
        self.forbidden = {tuple(c) for c in cons.forbidden_cells}
        self.prefix_bits = [1 << (i - 1) for i in cons.stop_order]
        self.prefix_mask = 0
        for b in self.prefix_bits:
            self.prefix_mask |= b

    def _allowed_stop(self, bit, mask):
        """May the stop with this bit be delivered now (given the delivered mask)?"""
        if not self.prefix_bits:
            return True
        if bit in self.prefix_bits:
            before = 0
            for b in self.prefix_bits[:self.prefix_bits.index(bit)]:
                before |= b
            return mask & before == before
        return mask & self.prefix_mask == self.prefix_mask

    def _cell_ok(self, cell, mask):
        if cell in self.forbidden or int(self.stack.grid[cell[0]][cell[1]]) in self.avoid_codes:
            return False
        bit = self.bit.get(cell, 0)
        return not (bit and not mask & bit) or self._allowed_stop(bit, mask)

    def successors(self, state):
        mask = state[1]
        return [(s, c) for s, c in super().successors(state) if self._cell_ok(s[0], mask)]


class BurnTrackedProblem(ConstrainedProblem):
    """State = (position, delivered mask, fuel, burn so far). Prunes every move that cannot stay within max_fuel."""

    def __init__(self, base, cons, h_burn):
        super().__init__(base, cons)
        self.max_fuel, self.h_burn = cons.max_fuel, h_burn

    def initial_state(self):
        return (*super().initial_state()[:3], 0) if self._initial is None else self._initial

    def is_goal(self, state):
        return super().is_goal(state[:3])

    def successors(self, state):
        out = []
        for s, c in ConstrainedProblem.successors(self, state[:3]):
            burn = state[3] + self.stack.terrain_cost(s[0])
            if burn + self.h_burn(s) <= self.max_fuel:
                out.append(((*s, burn), c))
        return out


# ------------------------------------------------------------------ planning
def _filtered_reachable(ctx, cons):
    """Cells reachable from the start on the one-way graph without entering avoided terrain / forbidden cells (order ignored)."""
    avoid = {code for code, name in C.TERRAIN_NAMES.items() if name in cons.avoid_terrains}
    forb = {tuple(c) for c in cons.forbidden_cells}
    start = tuple(ctx.problem.start)
    seen, stack = {start}, [start]
    grid = ctx.problem.stack.grid
    while stack:
        cell = stack.pop()
        for n, _, _ in ctx.moves0(cell, 0):
            if n not in seen and n not in forb and int(grid[n[0]][n[1]]) not in avoid:
                seen.add(n)
                stack.append(n)
    return seen


def _quick_infeasible(ctx, cons, cfg):
    """Cheap, sound reasons a request cannot be met (None if none found)."""
    stops = [tuple(s) for s in cfg.stops]
    n = len(stops)
    for i in cons.stop_order:
        if not 1 <= i <= n:
            return f"stop {i} does not exist (stops are numbered 1..{n})"
    if len(set(cons.stop_order)) != len(cons.stop_order):
        return "stop_order lists the same stop twice"
    reach = _filtered_reachable(ctx, cons)
    for i, s in enumerate(stops, start=1):
        if s not in reach:
            why = "on or only reachable through avoided terrain / forbidden cells"
            return f"stop {i} at {s} is {why}"
    if cons.max_fuel is not None:
        lb = ctx.heur(ctx.problem.initial_state())            # lower bound of the burn of ANY complete route
        if cons.max_fuel < lb:
            return f"every route burns at least {lb:g} fuel (shortest possible tour), more than max_fuel = {cons.max_fuel:g}"
    return None


def _result(status, **kw):
    return {"status": status, **kw}


def plan(cfg, cons=None, algorithm="astar", max_nodes=MAX_NODES, max_seconds=MAX_SECONDS, depth_limit=60):
    """Run one of the Part B planners under `cons`. Returns a dict:
       status  ok | infeasible | unfinished        (never raises for an impossible request)
       ok:     route (cells), cost (twists included), fuel_burn, moves, delivery_order (1-based), expanded, seconds, algorithm
       else:   reason
    """
    cons = cons or Constraints()
    if algorithm not in ALGORITHMS:
        raise ValueError(f"unknown algorithm {algorithm!r}; known: {ALGORITHMS}")
    key = (cfg.stops, cfg.fuel_capacity, cfg.fragile_enabled, cons, algorithm, max_nodes, depth_limit)
    if key in _MEMO:
        return _MEMO[key]
    ctx = get_context(cfg)
    t0 = time.perf_counter()
    reason = _quick_infeasible(ctx, cons, cfg)
    if reason:
        out = _result("infeasible", reason=reason, algorithm=algorithm, expanded=0, seconds=0.0)
        _MEMO[key] = out
        return out
    if cons.max_fuel is not None:
        # Cheap path first: solve WITHOUT the fuel cap. If that route already fits, it is the answer (a relaxation's
        # optimum that is feasible is optimal); if even the relaxed problem has no solution, neither has this one.
        relaxed = plan(cfg, Constraints(cons.stop_order, cons.avoid_terrains, None, cons.forbidden_cells), algorithm,
                       max_nodes, max_seconds, depth_limit)
        if relaxed["status"] == "infeasible":
            _MEMO[key] = relaxed
            return relaxed
        if relaxed["status"] == "ok" and relaxed["fuel_burn"] <= cons.max_fuel:
            _MEMO[key] = relaxed
            return relaxed
    base = ctx.problem
    h3 = ctx.heur
    if cons.max_fuel is not None:
        prob = BurnTrackedProblem(base, cons, h3)
        h = lambda s: h3(s[:3])                                 # noqa: E731  (the heuristic ignores the burn)
    elif cons.is_default():
        prob, h = base, h3                                       # nothing wrapped: identical to Part B
    else:
        prob, h = ConstrainedProblem(base, cons), h3
    caps = {"max_nodes": max_nodes, "max_seconds": max_seconds}
    if algorithm == "astar":
        r = astar(prob, h, **caps)
    elif algorithm == "ucs":
        r = ucs(prob, **caps)
    elif algorithm == "bfs":
        r = bfs(prob, **caps)
    elif algorithm == "greedy":
        r = greedy(prob, h, **caps)
    elif algorithm == "dls":
        r = dls(prob, depth_limit, **caps)
    else:
        r = ids(prob, **caps)
    stops = [tuple(s) for s in cfg.stops]
    if r.solved:
        route = [tuple(c) for c in r.path]
        out = _result("ok", route=route, cost=r.cost, fuel_burn=burn_of(route), moves=len(route) - 1,
                      delivery_order=delivery_order_of(route, stops), expanded=r.expanded, seconds=time.perf_counter() - t0,
                      algorithm=algorithm)
    elif r.status == "no_solution":
        why = "no route satisfies all constraints"
        if cons.max_fuel is not None:
            why += f" within max_fuel = {cons.max_fuel:g}"
        out = _result("infeasible", reason=why, algorithm=algorithm, expanded=r.expanded, seconds=time.perf_counter() - t0)
    else:
        out = _result("unfinished", reason=f"{algorithm} did not finish within its cap ({r.status}, {r.expanded} nodes expanded); "
                      "try astar", algorithm=algorithm, expanded=r.expanded, seconds=time.perf_counter() - t0)
    _MEMO[key] = out
    return out


# ------------------------------------------------------------------ independent route check
def check_route(cfg, route, cons=None):
    """Check a route against the instance and the constraints WITHOUT trusting the planner that made it.
    Returns {legal, error, cost, all_delivered, delivery_order, fuel_burn, violations[]}; the route satisfies every constraint
    iff legal and all_delivered and not violations."""
    cons = cons or Constraints()
    ctx = get_context(cfg)
    route = [tuple(c) for c in route]
    stops = [tuple(s) for s in cfg.stops]
    out = {"legal": False, "error": None, "cost": None, "all_delivered": False, "delivery_order": [], "fuel_burn": None,
           "violations": []}
    try:
        cost, state = ctx.problem.replay(route)            # one-way streets, blocked cells, fuel, stranding
    except (ValueError, IndexError, TypeError) as e:
        out["error"] = str(e)
        return out
    out.update(legal=True, cost=cost, all_delivered=state[1] == ctx.problem.full_mask, fuel_burn=burn_of(route),
               delivery_order=delivery_order_of(route, stops))
    v = out["violations"]
    for cell in route[1:]:
        if terrain_name(cell) in cons.avoid_terrains:
            v.append(f"enters {terrain_name(cell)} at {cell}")
            break
    for cell in route[1:]:
        if cell in {tuple(c) for c in cons.forbidden_cells}:
            v.append(f"enters forbidden cell {cell}")
            break
    k = len(cons.stop_order)
    if k and out["delivery_order"][:k] != list(cons.stop_order):
        v.append(f"delivery order {out['delivery_order']} does not start with {list(cons.stop_order)}")
    if cons.max_fuel is not None and out["fuel_burn"] > cons.max_fuel:
        v.append(f"burns {out['fuel_burn']:g} fuel, more than max_fuel = {cons.max_fuel:g}")
    return out

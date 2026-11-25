"""Everything the game search and the simulator share for one Config, built once and cached.

  problem   the full delivery problem (all twists)            -> physics of the real world
  stack0    the same twists WITHOUT the fuel twist            -> cheap, mask-dependent move lists
                                                                 (fuel is tracked by the game itself)
  heur      OwnHeuristic with its exact cost-to-target tables (terrain metric)
  plan()    A* (our own, src/search/astar.py) from any state, memoised

Building the problem takes several seconds (fuel verification), hence `get_context(cfg)`.
"""
from __future__ import annotations

from collections import deque

from src.heuristics import OwnHeuristic
from src.search.astar import astar
from src.search.problem import FUEL_NAME, DeliveryProblem
from src.twists.base import PRUNED
from src.twists.build import build_stack
from src.twists.fuel import FuelTwist
from src.twists.graph import component

_CACHE = {}
RESERVE_MAX_NODES = 40_000      # reserve plans that need more than this are abandoned (fall back to no reserve)
BIG = 1e6                       # stands for "unreachable" inside evaluation sums


def timed_context(cfg):
    """(context, seconds to build it, was_cached). Used by the capacity sensitivity to report setup cost."""
    import time
    from src import config as C
    base = C.Config()
    key = cfg.with_(**{f: getattr(base, f) for f in NON_STRUCTURAL})
    if key in _CACHE:
        return _CACHE[key], 0.0, True
    t0 = time.perf_counter()
    _CACHE[key] = GameContext(key)
    return _CACHE[key], time.perf_counter() - t0, False


class ReserveFuelTwist(FuelTwist):
    """FuelTwist that also forbids dropping below `reserve` fuel unless the move enters a station.
    Only used by the replanner as a hedge against slips (a slip burns fuel the plan did not count on)."""

    def __init__(self, capacity, stations, reserve, info=None):
        super().__init__(capacity, stations, info)
        self.reserve = reserve

    def next_extra(self, pos, nxt, terrain_cost, fuel):
        out = super().next_extra(pos, nxt, terrain_cost, fuel)
        if out is PRUNED or nxt in self.stations or out >= self.reserve:
            return out
        return PRUNED


# Config fields that do NOT change the world, the planner tables or the cached plans: contexts are shared across them
# (so tuning weights or sweeping the slip probability does not rebuild the problem every time).
NON_STRUCTURAL = ("slip_probability", "rival_type", "rival_depth", "rival_max_stay", "rival_start", "window_size", "b1_factor",
                  "b2_factor", "wait_cost", "fuel_reserve", "max_turns", "w_heuristic", "w_rival", "w_fuel",
                  "w_fragile", "w_mobility", "fuel_margin")


def get_context(cfg):
    from src import config as C
    base = C.Config()
    key = cfg.with_(**{f: getattr(base, f) for f in NON_STRUCTURAL})
    if key not in _CACHE:
        _CACHE[key] = GameContext(key)
    return _CACHE[key]


class GameContext:
    def __init__(self, cfg):
        self.cfg = cfg
        self.problem = DeliveryProblem.from_config(cfg)
        self.stack0 = build_stack(cfg.with_(fuel_limit=False))
        self.extras0 = self.stack0.initial_extras()
        self.heur = OwnHeuristic(self.problem, refuel=True)    # refuel term is proved admissible
        fuel = self.problem.stack.get(FUEL_NAME)
        self.stations = frozenset(fuel.stations) if fuel else frozenset()
        self.capacity = fuel.capacity if fuel else None
        self.stops = self.problem.stops
        self.bit = self.problem.bit
        self.full_mask = self.problem.full_mask
        self.cells = component(self.problem.stack.grid, tuple(cfg.start))
        self._moves, self._plans, self._fields, self._reserve_problems = {}, {}, {}, {}
        self.optimal = self.plan(self.problem.initial_state())     # no-rival, slip-free optimum
        self.optimal_cost = self.optimal[0]
        self.optimal_path = self.optimal[1]

    # ---- legal moves with costs (fuel handled by the caller) ----
    def moves0(self, cell, mask):
        """((next_cell, step_cost, terrain_cost), ...) for the one-way, blocked and fragile rules."""
        key = (cell, mask)
        m = self._moves.get(key)
        if m is None:
            m = tuple((n, c, self.stack0.terrain_cost(n)) for n, c, _ in self.stack0.moves(cell, self.extras0, mask))
            self._moves[key] = m
        return m

    def neighbours(self, cell):
        """Structural neighbours (mask-independent), used for the rival's walk."""
        return tuple(n for n, _, _ in self.moves0(cell, 0))

    def distance_field(self, target):
        """Fewest MOVES from every cell to `target` on the one-way graph (BFS on reversed edges); cached."""
        f = self._fields.get(target)
        if f is None:
            rev = {c: [] for c in self.cells}
            for c in self.cells:
                for n in self.neighbours(c):
                    rev[n].append(c)
            f, q = {target: 0}, deque([target])
            while q:
                v = q.popleft()
                for u in rev[v]:
                    if u not in f:
                        f[u] = f[v] + 1
                        q.append(u)
            self._fields[target] = f
        return f

    # ---- planning ----
    def reserve_problem(self, reserve):
        if reserve not in self._reserve_problems:
            fuel = self.problem.stack.get(FUEL_NAME)
            twists = [ReserveFuelTwist(fuel.capacity, fuel.stations, reserve, fuel.info) if t is fuel else t
                      for t in self.problem.stack.twists]
            from src.twists.base import TwistStack
            p = self.problem
            self._reserve_problems[reserve] = DeliveryProblem(TwistStack(p.stack.grid, twists), p.start, p.stops,
                                                              p.return_to_depot, p.dead_fn, f"reserve {reserve}")
        return self._reserve_problems[reserve]

    def plan(self, state, reserve=0):
        """(cost, path, expanded) of the optimal remaining plan from `state`, or (None, None, n). Memoised.
        With reserve > 0 the plan never lets the tank fall below `reserve` between stations; if no such plan is
        found within RESERVE_MAX_NODES the plain optimal plan is returned instead."""
        key = (state, reserve)
        if key not in self._plans:
            res = None
            if reserve and self.capacity is not None:
                r = astar(self.reserve_problem(reserve).from_state(state), self.heur, max_nodes=RESERVE_MAX_NODES)
                res = (r.cost, r.path, r.expanded) if r.solved else None
            if res is None:
                r = astar(self.problem.from_state(state), self.heur)
                res = (r.cost, r.path, r.expanded) if r.solved else (None, None, r.expanded)
            self._plans[key] = res
        return self._plans[key]

    def waypoints(self, path, mask):
        """Cells of `path` where something happens: a delivery or a charging station, in order."""
        out = []
        for cell in path[1:]:
            b = self.bit.get(cell, 0)
            if b and not mask & b:
                mask |= b
                out.append(cell)
            elif cell in self.stations:
                out.append(cell)
        return out

    def dist(self, a, b):
        """Exact cheapest terrain cost a -> b (b a stop, station or the depot); BIG if impossible."""
        d = self.heur.d(a, b)
        return BIG if d == float("inf") else d

    def undelivered(self, mask):
        return [s for i, s in enumerate(self.stops) if not mask >> i & 1]

    def is_stranded(self, pos, mask, fuel):
        """True when the tank cannot reach any station or undelivered stop (provably dead, as in fuel.py)."""
        if fuel is None:
            return False
        goals = list(self.stations) + self.undelivered(mask)
        return fuel < min((self.dist(pos, g) for g in goals), default=0)

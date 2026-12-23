"""Our own heuristic for the delivery search (Part B) and two baselines.   See docs/part_b_heuristic_proof.md.

OwnHeuristic is built from switchable components so Part E can ablate them:

  (a) true-distance tables  d(x -> t): cheapest cost from every cell x to each target t (every stop,
      the start/depot, every charging station), by OUR OWN Dijkstra on the one-way-aware graph with
      terrain cost of the entered cell. Fuel and the fragile surcharge are ignored (relaxation).
      Computed once; the time is kept in `precompute_seconds`, separate from search time.
  (b) nearest leg   : min over undelivered stops u of d(pos -> u)
  (c) tour term     : MST over the undelivered stops, edge weight min(d(u->v), d(v->u))
                      h_sum = nearest leg + MST
  (e) farthest leg  : max over undelivered stops u of d(pos -> u)        h = max(h_sum, farthest)
  (d) refuel term   : OPTIONAL, off by default. If fuel < nearest leg, no stop can be reached before a
                      refuel, so the nearest leg is replaced by  min over stations s of
                      d(pos -> s) + min_u d(s -> u).  Proved admissible in docs/part_b_heuristic_proof.md.

With return_to_depot the depot joins the MST and the farthest leg, and when every stop is delivered
h is the exact distance home.  Every term is a lower bound on the true remaining cost, and the max
of lower bounds is a lower bound; tests check admissibility and consistency exhaustively.
"""
from __future__ import annotations

import time

from src.search.placeholder import MIN_TERRAIN_COST, manhattan, manhattan_min_cost
from src.twists.base import TwistStack
from src.twists.graph import component
from src.twists.verify import reverse_dists

FUEL_NAME = "fuel_limit_with_charging_stations"
INF = float("inf")


def mst_edges(nodes, weight):
    """Links [(u, v, w)] of a minimum spanning tree over `nodes` (Prim, O(n^2)); `weight(u, v)` is symmetric.
    best[v] = (cheapest link from the tree to v, the tree node it comes from)."""
    nodes = list(nodes)
    edges = []
    best = {v: (weight(nodes[0], v), nodes[0]) for v in nodes[1:]}
    while best:
        v = min(best, key=lambda x: best[x][0])
        w, u = best.pop(v)
        edges.append((u, v, w))
        for x in best:
            wx = weight(v, x)
            if wx < best[x][0]:
                best[x] = (wx, v)
    return edges


def mst_weight(nodes, weight):
    """Total weight of that tree: 0 for fewer than two nodes; inf if some node cannot be connected."""
    return sum(w for _, _, w in mst_edges(nodes, weight))


class OwnHeuristic:
    """h(state) for DeliveryProblem states (position, delivered mask, fuel)."""

    def __init__(self, problem, nearest=True, mst=True, farthest=True, refuel=False):
        self.use_nearest, self.use_mst, self.use_farthest, self.use_refuel = nearest, mst, farthest, refuel
        self.stops, self.start, self.ret = problem.stops, problem.start, problem.return_to_depot
        t0 = time.perf_counter()
        # (a) distance tables on the graph WITHOUT the fuel twist; terrain metric ignores the fragile surcharge
        base = TwistStack(problem.stack.grid, [t for t in problem.stack.twists if t.name != FUEL_NAME])
        fuel_twist = problem.stack.get(FUEL_NAME)
        self.stations = frozenset(fuel_twist.stations) if fuel_twist else frozenset()
        cells = component(problem.stack.grid, self.start)
        targets = set(self.stops) | {self.start} | set(self.stations)
        self.to = reverse_dists(base, targets, cells, metric="terrain")      # self.to[t][x] = d(x -> t)
        k = len(self.stops)
        self._undelivered = [tuple(s for i, s in enumerate(self.stops) if not m >> i & 1) for m in range(1 << k)]
        self._mst = [self._tour_term(U) for U in self._undelivered]
        self._station_leg = {}                                              # mask -> {station: min_u d(s -> u)}
        self.precompute_seconds = time.perf_counter() - t0
        self.table_entries = sum(len(d) for d in self.to.values())
        self.calls = self.refuel_triggers = 0

    # ---- pieces ----
    def d(self, a, b):
        """Cheapest cost a -> b (b must be a stop, the start or a station)."""
        return self.to[b].get(a, INF)

    def _sym(self, u, v):
        return min(self.d(u, v), self.d(v, u))

    def _tour_term(self, U):
        nodes = list(U) + ([self.start] if self.ret and U else [])
        return mst_weight(nodes, self._sym) if self.use_mst else 0

    def _refuel_leg(self, pos, mask, nearest):
        legs = self._station_leg.get(mask)
        if legs is None:
            U = self._undelivered[mask]
            legs = {s: min(self.d(s, u) for u in U) for s in self.stations}
            self._station_leg[mask] = legs
        via = min((self.d(pos, s) + m for s, m in legs.items()), default=INF)
        return max(nearest, via)

    def __call__(self, state):
        pos, mask, fuel = state
        self.calls += 1
        U = self._undelivered[mask]
        if not U:
            return self.d(pos, self.start) if self.ret else 0
        total = 0
        if self.use_nearest:
            near = min(self.d(pos, u) for u in U)
            if self.use_refuel and fuel is not None and fuel < near:
                self.refuel_triggers += 1
                near = self._refuel_leg(pos, mask, near)
            total += near
        total += self._mst[mask] if self.use_mst else 0
        if self.use_farthest:
            far = max(self.d(pos, u) for u in U)
            if self.ret:
                far = max(far, self.d(pos, self.start))
            total = max(total, far)
        return total

    def name(self):
        parts = [n for n, on in (("nearest", self.use_nearest), ("mst", self.use_mst),
                                 ("farthest", self.use_farthest), ("refuel", self.use_refuel)) if on]
        return "own(" + "+".join(parts) + ")" if parts else "zero"


# ---------------------------------------------------------------- baselines
def baseline_nearest(problem):
    """Baseline 1: min terrain cost (5) x Manhattan distance to the NEAREST undelivered stop
    (the depot once everything is delivered and a return is required). Admissible: some undelivered
    stop must be reached first, and every move costs at least 5."""
    stops, start, ret = problem.stops, problem.start, problem.return_to_depot

    def h(state):
        pos, mask, _ = state
        U = [s for i, s in enumerate(stops) if not mask >> i & 1]
        if not U:
            return MIN_TERRAIN_COST * manhattan(pos, start) if ret else 0
        return MIN_TERRAIN_COST * min(manhattan(pos, s) for s in U)

    return h


def baseline_farthest(problem):
    """Baseline 2: min terrain cost x Manhattan distance to the FARTHEST undelivered stop."""
    return manhattan_min_cost(problem)

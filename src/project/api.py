"""The OEL planner as a service: the two functions the project spec asks for, plus a few helpers.

    cost(a, b)            cheapest travel cost from cell a to cell b          (spec: "a function cost(a, b)")
    plan(start, goals)    the cheapest route from start through ALL goals     (spec: "a function plan(start, goals)")

Both respect the OEL city rules: blocked cells, terrain costs (cost of ENTERING a cell), one-way streets.
`plan` also applies the fuel twist (tank + the city's charging stations) and our fragile-cargo twist, and
uses the OEL A* with our own admissible heuristic (src/heuristics.py) -- no library path finder.

A `CostModel` changes the price of moving, the same way in both functions:
  * fragile=True   the whole leg is driven with a fragile parcel on board: mud/ford cost x fragile_multiplier (OEL twist 3)
  * risk=RiskLayer each entered cell's cost is multiplied by risk.mult[cell] = 1 + lambda * P(delay)   (Task 3)
  * closed=cells   these cells cannot be entered (Task 4 road closure)
Every change can only RAISE a cost or remove a move, so the OEL heuristic (built from plain terrain costs)
stays admissible under every model.

`cost` ignores fuel on purpose: it is the pure travel cost of the cheapest path (used by the CSP time checks).
Fuel feasibility of a whole trip is checked by `plan` (exact, A* over (cell, delivered, fuel)) or by the CSP's
fuel rule (src/project/csp).

The charging stations are those of the OEL instance, FIXED for the city (progress/DECISIONS.md D-12): the OEL
picks them for its own three stops, and a planner for arbitrary goals must not move them.
"""
from __future__ import annotations

import heapq
import time
from dataclasses import dataclass, field
from functools import lru_cache
from types import SimpleNamespace

import numpy as np

from src import config as C
from src.heuristics import OwnHeuristic
from src.search.astar import astar
from src.search.problem import DeliveryProblem
from src.twists.base import Twist, TwistStack
from src.twists.fuel import FuelTwist, make_dead_fn
from src.twists.graph import component, free_neighbours

INF = float("inf")


# ------------------------------------------------------------------------------------------------ the city
@dataclass
class City:
    """Everything about the map that never changes during the project (built once, cached)."""
    grid: np.ndarray
    depot: tuple
    cells: frozenset            # free cells of the depot's component (every parcel lives here)
    out: dict                   # cell -> list of cells you may step to (one-way rules applied)
    terrain: dict               # cell -> terrain cost of entering it (= fuel burned)
    rough: frozenset            # mud/ford cells (fragile surcharge applies here)
    one_way: Twist | None       # the OEL one-way twist (None when the flag is off)
    stations: frozenset         # charging stations, depot included
    capacity: int | None        # tank size (None when the fuel twist is off)
    fragile_multiplier: float


@lru_cache(maxsize=4)
def city(oel_cfg: C.Config = C.DEFAULT) -> City:
    grid = C.INSTANCE.grid
    depot = tuple(oel_cfg.start)
    one_way = None
    if oel_cfg.one_way_streets:
        from src.twists.one_way import build_one_way
        one_way = build_one_way(oel_cfg)
    stations, capacity = frozenset({depot}), None
    if oel_cfg.fuel_limit:
        from src.twists.fuel import build_fuel
        fuel = build_fuel(oel_cfg)                      # the OEL's verified station set (D-12: fixed for the city)
        stations, capacity = frozenset(fuel.stations), fuel.capacity
    cells = frozenset(component(grid, depot))
    out = {}
    for c in cells:
        nbrs = free_neighbours(grid, c)
        out[c] = one_way.neighbours(c, nbrs, None) if one_way else nbrs
    terrain = {c: C.cost_of(int(grid[c])) for c in cells}
    rough_codes = {code for code, name in C.TERRAIN_NAMES.items() if name in oel_cfg.rough_terrains}
    rough = frozenset(c for c in cells if int(grid[c]) in rough_codes)
    return City(grid, depot, cells, out, terrain, rough, one_way, stations, capacity, oel_cfg.fragile_multiplier)


# ------------------------------------------------------------------------------------------------ cost models
@dataclass(frozen=True)
class RiskLayer:
    """Multiplier per cell (>= 1). Equality and hashing use only `key`, so give every distinct layer its own key."""
    key: str
    mult: np.ndarray = field(compare=False, hash=False, repr=False)

    def __post_init__(self):
        if np.nanmin(self.mult) < 1:
            raise ValueError("risk multipliers must be >= 1 (1 + lambda * P(delay) with lambda >= 0)")


@dataclass(frozen=True)
class CostModel:
    fragile: bool = False
    risk: RiskLayer | None = None
    closed: frozenset = frozenset()

    def with_(self, **kw) -> "CostModel":
        return CostModel(**{**self.__dict__, **kw})

    def step(self, ct: City, cell, carrying_fragile=False) -> float:
        """Cost of ENTERING `cell` under this model (inf if closed)."""
        if cell in self.closed:
            return INF
        c = ct.terrain[cell]
        if (self.fragile or carrying_fragile) and cell in ct.rough:
            c *= ct.fragile_multiplier
        if self.risk is not None:
            c *= float(self.risk.mult[cell])
        return c


PLAIN = CostModel()


# ------------------------------------------------------------------------------------------------ cost(a, b)
@lru_cache(maxsize=1024)      # one entry holds the whole city (~150 KB); 8192 of them filled the memory in the 30-day runs
def _dijkstra(source, model: CostModel, oel_cfg: C.Config = C.DEFAULT):
    """Our own Dijkstra from `source` on the directed city graph. Returns (dist, parent) dicts."""
    ct = city(oel_cfg)
    dist, parent = {source: 0.0}, {source: None}
    heap = [(0.0, source)]
    while heap:
        g, v = heapq.heappop(heap)
        if g > dist[v]:
            continue                                    # stale heap entry
        for n in ct.out[v]:
            ng = g + model.step(ct, n)
            if ng < dist.get(n, INF):
                dist[n], parent[n] = ng, v
                heapq.heappush(heap, (ng, n))
    return dist, parent


def cost(a, b, model: CostModel = PLAIN, oel_cfg: C.Config = C.DEFAULT) -> float:
    """Cheapest travel cost a -> b (cost of every entered cell; one-way aware; fuel ignored). inf if unreachable."""
    a, b = tuple(a), tuple(b)
    if a == b:
        return 0.0
    if a not in city(oel_cfg).cells:
        return INF
    return _dijkstra(a, model, oel_cfg)[0].get(b, INF)


def path(a, b, model: CostModel = PLAIN, oel_cfg: C.Config = C.DEFAULT):
    """The cell list of a cheapest a -> b path (a and b included), or None if unreachable."""
    a, b = tuple(a), tuple(b)
    if a == b:
        return [a]
    if a not in city(oel_cfg).cells:
        return None
    dist, parent = _dijkstra(a, model, oel_cfg)
    if b not in dist:
        return None
    out = [b]
    while out[-1] != a:
        out.append(parent[out[-1]])
    return out[::-1]


def burn(a, b, model: CostModel = PLAIN, oel_cfg: C.Config = C.DEFAULT) -> float:
    """Fuel burned along the path `cost` takes (terrain cost of every entered cell). inf if unreachable."""
    p = path(a, b, model, oel_cfg)
    if p is None:
        return INF
    t = city(oel_cfg).terrain
    return float(sum(t[c] for c in p[1:]))


# ------------------------------------------------------------------------------------------------ plan(start, goals)
class FragileSetTwist(Twist):
    """OEL twist 3 for several parcels: while ANY fragile goal is still undelivered, rough cells cost x multiplier."""
    name = "fragile_cargo"

    def __init__(self, ct: City, fragile_mask: int):
        self.ct, self.mask = ct, fragile_mask

    def step_cost(self, pos, nxt, cost, extra, delivered=0):
        if (delivered & self.mask) != self.mask and nxt in self.ct.rough:
            return cost + (self.ct.fragile_multiplier - 1) * self.ct.terrain[nxt]
        return cost


class ModelTwist(Twist):
    """Applies a CostModel inside the OEL search: closed cells are not entered, always-fragile surcharge, risk multiplier."""
    name = "cost_model"

    def __init__(self, ct: City, model: CostModel):
        self.ct, self.model = ct, model

    def neighbours(self, pos, nbrs, extra):
        return [n for n in nbrs if n not in self.model.closed] if self.model.closed else nbrs

    def step_cost(self, pos, nxt, cost, extra, delivered=0):
        if self.model.fragile and nxt in self.ct.rough:
            cost = cost + (self.ct.fragile_multiplier - 1) * self.ct.terrain[nxt]
        if self.model.risk is not None:
            cost = cost * float(self.model.risk.mult[nxt])
        return cost


@dataclass
class PlanResult:
    solved: bool
    status: str
    route: list | None          # cells from start to the last goal (or home)
    cost: float                 # under the cost model used
    burn: float                 # fuel burned (terrain cost of every entered cell)
    order: list                 # goals in the order they are first reached
    expanded: int
    seconds: float
    refuels: list = field(default_factory=list)    # stations entered on the way (in order)


def _stack(ct: City, goals, fragile_goals, model: CostModel, use_fuel: bool):
    twists = []
    if ct.one_way is not None:
        twists.append(ct.one_way)
    fmask = sum(1 << i for i, g in enumerate(goals) if g in fragile_goals)
    if fmask and not model.fragile:
        twists.append(FragileSetTwist(ct, fmask))
    if model != PLAIN:
        twists.append(ModelTwist(ct, model))
    base = TwistStack(ct.grid, twists)
    if use_fuel and ct.capacity is not None:
        return TwistStack(ct.grid, twists + [FuelTwist(ct.capacity, ct.stations)]), base
    return base, base


def plan(start, goals, model: CostModel = PLAIN, fragile_goals=(), return_home: bool = False, fuel: float | None = None,
         use_fuel: bool = True, max_nodes: int = 300_000, max_seconds: float = 30.0, oel_cfg: C.Config = C.DEFAULT) -> PlanResult:
    """Cheapest route from `start` through every cell in `goals` (any order), with the OEL twists.

    fragile_goals : goals whose parcel is fragile; rough cells cost more while any of them is still on board
    return_home   : the route must end back at `start` (a depot round trip)
    fuel          : fuel in the tank at `start` (None = full tank); ignored when the fuel twist is off
    use_fuel      : False plans without the tank limit
    """
    t0 = time.perf_counter()
    ct = city(oel_cfg)
    start = tuple(start)
    goals = list(dict.fromkeys(tuple(g) for g in goals))
    fragile_goals = {tuple(g) for g in fragile_goals}
    bad = [g for g in [start, *goals] if g not in ct.cells or g in model.closed]
    if bad:
        return PlanResult(False, f"unreachable cell(s) {bad}", None, INF, INF, [], 0, time.perf_counter() - t0)
    if not goals:
        return PlanResult(True, "solved", [start], 0.0, 0.0, [], 0, time.perf_counter() - t0)
    stack, base = _stack(ct, goals, fragile_goals, model, use_fuel)
    dead = None
    if stack is not base:
        dead = make_dead_fn(stack, base, SimpleNamespace(start=start, stops=goals, return_to_depot=return_home))
    problem = DeliveryProblem(stack, start, goals, return_home, dead, "project plan")
    if stack is not base and fuel is not None:
        f0 = ct.capacity if start in ct.stations else min(float(fuel), ct.capacity)
        problem = problem.from_state((start, problem.bit.get(start, 0), f0))
    res = astar(problem, OwnHeuristic(problem), max_nodes=max_nodes, max_seconds=max_seconds)
    if not res.solved:
        return PlanResult(False, res.status, None, INF, INF, [], res.expanded, time.perf_counter() - t0)
    route = [tuple(c) for c in res.path]                # SearchResult.path is already a list of cells
    order, seen = [], set()
    for c in route:
        if c in problem.bit and c not in seen:
            seen.add(c)
            order.append(c)
    refuels = [c for c in route[1:] if c in ct.stations] if stack is not base else []
    burned = float(sum(ct.terrain[c] for c in route[1:]))
    return PlanResult(True, "solved", route, float(res.cost), burned, order, res.expanded, time.perf_counter() - t0, refuels)


# ------------------------------------------------------------------------------------------------ fuel-aware legs
@dataclass(frozen=True)
class Leg:
    """One drive a -> b that respects the tank: directly, or through a chain of charging stations."""
    ok: bool
    cost: float                 # travel cost (detours to stations included)
    burn: float                 # fuel burned in total
    arrive_fuel: float          # fuel left on arrival at b (full if b is a station)
    via: tuple = ()             # stations visited on the way, in order
    paths: CostModel | None = None  # set when the paths come from another model than the prices (see leg)

    def cells(self, a, b, model: CostModel = PLAIN, oel_cfg: C.Config = C.DEFAULT):
        """The driven cells a ... b (None if the leg is impossible)."""
        if not self.ok:
            return None
        model = self.paths or model
        points, out = [tuple(a), *self.via, tuple(b)], [tuple(a)]
        for x, y in zip(points, points[1:]):
            out += path(x, y, model, oel_cfg)[1:]
        return out


@lru_cache(maxsize=64)
def _station_hops(model: CostModel, oel_cfg: C.Config = C.DEFAULT):
    """Cheapest station-to-station travel where every hop fits in one full tank (Floyd-Warshall on the
    6 stations; a hop s -> t is allowed if burn(s, t) <= tank). Returns (stations, dist, next_hop)."""
    ct = city(oel_cfg)
    st = sorted(ct.stations)
    dist = {s: {t: (0.0 if s == t else INF) for t in st} for s in st}
    nxt = {s: {t: (t if s == t else None) for t in st} for s in st}
    for s in st:
        for t in st:
            if s != t and burn(s, t, model, oel_cfg) <= ct.capacity:
                dist[s][t], nxt[s][t] = cost(s, t, model, oel_cfg), t
    for k in st:
        for i in st:
            for j in st:
                if dist[i][k] + dist[k][j] < dist[i][j]:
                    dist[i][j], nxt[i][j] = dist[i][k] + dist[k][j], nxt[i][k]
    return st, dist, nxt


def reserve(cell, model: CostModel = PLAIN, oel_cfg: C.Config = C.DEFAULT) -> float:
    """Least fuel needed to get from `cell` to some charging station (0 at a station, and 0 when the fuel twist is off).
    Arriving anywhere with less than this is the OEL's 'stranded' state: the van could never refuel again."""
    ct = city(oel_cfg)
    if ct.capacity is None or tuple(cell) in ct.stations:
        return 0.0
    return min(burn(cell, s, model, oel_cfg) for s in ct.stations)


@lru_cache(maxsize=8)
def serviceable_cells(model: CostModel = PLAIN, oel_cfg: C.Config = C.DEFAULT) -> frozenset:
    """Cells a van can serve: it can drive there from the depot with a full tank (stations on the way allowed) and come home again.
    With a small tank some stations cannot be reached from the depot; cells that only those could serve do not count. (Every cell when the fuel twist is off.)"""
    ct = city(oel_cfg)
    if ct.capacity is None:
        return ct.cells
    there = {c: leg(ct.depot, c, None, model, oel_cfg) for c in ct.cells}
    return frozenset(c for c, go in there.items() if go.ok and leg(c, ct.depot, go.arrive_fuel, model, oel_cfg).ok)


def leg(a, b, fuel: float | None = None, model: CostModel = PLAIN, oel_cfg: C.Config = C.DEFAULT) -> Leg:
    """Cached front of _leg (the CSP asks the same legs many times). Returned Leg objects must not be modified.
    With a fragile or risk-aware model the preferred paths are longer and may not fit the tank although the shortest ones do. Then the
    van takes the plain shortest paths, at the prices of `model`: a rough or risky way is better than no delivery."""
    a, b, fuel = tuple(a), tuple(b), None if fuel is None else float(fuel)
    lg = _leg(a, b, fuel, model, oel_cfg)
    return lg if lg.ok or not (model.fragile or model.risk) else _plain_way(a, b, fuel, model, oel_cfg)


@lru_cache(maxsize=100_000)
def _plain_way(a, b, fuel, model: CostModel, oel_cfg: C.Config) -> Leg:
    plain = CostModel(closed=model.closed)
    lg = _leg(a, b, fuel, plain, oel_cfg)
    if not lg.ok:
        return lg
    ct = city(oel_cfg)
    price = sum(model.step(ct, c) for c in lg.cells(a, b, plain, oel_cfg)[1:])
    return Leg(True, float(price), lg.burn, lg.arrive_fuel, lg.via, plain)


@lru_cache(maxsize=500_000)
def _leg(a, b, fuel, model: CostModel, oel_cfg: C.Config) -> Leg:
    """Cheapest way to drive a -> b with `fuel` in the tank (None = full), under the OEL fuel rules.

    Options: the direct cheapest path if its burn fits the tank, or a -> s1 -> ... -> s2 -> b through stations
    (each hop fits a full tank). Among equal costs the one arriving with more fuel wins.
    RESERVE RULE: the van must arrive at b with at least reserve(b) fuel, so it can always reach a station
    afterwards (the OEL planner prunes such 'stranded' states the same way). This makes legs chainable.
    It is a POLICY, not a full search: accounting ignores the bonus refuel when a cheapest path happens to cross
    a station, so a leg it accepts is always really drivable (sound), and it may miss a few exotic routes.
    The exact search over (cell, fuel) states is plan(); the CSP and the simulator use this fast policy."""
    a, b = tuple(a), tuple(b)
    ct = city(oel_cfg)
    if a == b:
        f = ct.capacity if ct.capacity is not None and a in ct.stations else fuel
        return Leg(True, 0.0, 0.0, ct.capacity if fuel is None else f)
    if ct.capacity is None:                               # fuel twist off
        c = cost(a, b, model, oel_cfg)
        return Leg(c < INF, c, burn(a, b, model, oel_cfg) if c < INF else INF, INF)
    cap = ct.capacity
    # a van leaves a station with a full PLANNED tank; on the road it may hold more than that (the simulator's emergency canister)
    f0 = cap if fuel is None or a in ct.stations else fuel
    need = reserve(b, model, oel_cfg)                     # fuel that must be left on arrival (reserve = 0 at a station)
    best = None                                           # (cost, -arrive_fuel, via, burned)
    d_burn = burn(a, b, model, oel_cfg)
    if f0 - d_burn >= need:
        arrive = cap if b in ct.stations else f0 - d_burn
        best = (cost(a, b, model, oel_cfg), -arrive, (), d_burn)
    st, sdist, snext = _station_hops(model, oel_cfg)
    for s1 in st:
        b1 = burn(a, s1, model, oel_cfg)
        if b1 > f0 or s1 == a:
            continue
        c1 = cost(a, s1, model, oel_cfg)
        for s2 in st:
            if sdist[s1][s2] == INF:
                continue
            b2 = burn(s2, b, model, oel_cfg)
            if cap - b2 < need:
                continue
            total = c1 + sdist[s1][s2] + cost(s2, b, model, oel_cfg)
            arrive = cap if b in ct.stations else cap - b2
            if best is None or (total, -arrive) < best[:2]:
                via, s = [s1], s1
                while s != s2:
                    s = snext[s][s2]
                    via.append(s)
                via = tuple(v for v in via if v != b)
                hops = [a, *via, b]
                burned = sum(burn(x, y, model, oel_cfg) for x, y in zip(hops, hops[1:]))
                best = (total, -arrive, via, burned)
    if best is None:
        return Leg(False, INF, INF, 0.0)
    return Leg(True, float(best[0]), float(best[3]), float(-best[1]), best[2])


def route_cost(route, model: CostModel = PLAIN, fragile_goals=(), oel_cfg: C.Config = C.DEFAULT) -> float:
    """Price an existing route under a cost model (fragile surcharge while any fragile goal is still ahead).
    Used to compare a plain route and a risk-aware route under the same prices. inf if a step is illegal."""
    ct = city(oel_cfg)
    ahead = {tuple(g) for g in fragile_goals}
    total = 0.0
    for a, b in zip(route, route[1:]):
        a, b = tuple(a), tuple(b)
        if b not in ct.out.get(a, ()):
            return INF
        total += model.step(ct, b, carrying_fragile=bool(ahead))
        ahead.discard(b)
    return total

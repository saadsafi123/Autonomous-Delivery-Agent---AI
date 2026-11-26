"""The dispatcher's tools (Part D).  Every tool takes a plain dict of arguments and returns a JSON-serialisable dict.

  plan_route(algorithm, stop_order, avoid_terrains, max_fuel, forbidden_cells)  -> our Part B planners + constraints
  simulate(route_id, slip_probability, seed)                                   -> the Part C stochastic simulator
  check_fragile_exposure(route_id)                                            -> damage report (the custom tool tied to the fragile twist)

Routes are ~55 cells long; making the model copy them would invite typos, so plan_route returns a `route_id` ("r1", "r2", ...)
and the other tools take that id. A Session stores the routes of one dispatcher run.

TOOL LAYER vs VALIDATOR. The tools only check SHAPE (missing argument, wrong type, unknown route_id) and say so clearly. Like a plain Python
function they otherwise TRUST their caller: an unknown algorithm falls back to astar, unknown terrain names or stop numbers are ignored,
unknown parameters are dropped, a slip of 7.0 is used as given. The result always echoes the constraints that were really applied. Checking
the VALUES against the instance is the job of src/llm/validator.py, which runs before the tool and sends a corrective message back.
"""
from __future__ import annotations

from src import config as C
from src.game.context import get_context
from src.llm.constraints import ALGORITHMS, TERRAINS, make_constraints, plan
from src.sim import NaiveAgent, run_episode
from src.twists.third import check_fragile_exposure as _fragile_report

TOOL_SPECS = [
    {"name": "plan_route",
     "description": ("Plan the delivery route with one of our search algorithms, optionally under constraints. Returns status "
                     "ok / infeasible / unfinished, a route_id for the other tools, total cost (fragile surcharge included), "
                     "fuel burned, the delivery order (stop numbers) and the constraints that were applied."),
     "parameters": {"type": "object", "properties": {
         "algorithm": {"type": "string", "description": "astar (default, optimal), ucs (optimal), bfs (fewest moves), greedy (fast, not optimal), dls, ids"},
         "stop_order": {"type": "array", "items": {"type": "integer"}, "description": "stop numbers that must be delivered FIRST, in this order (1-based)"},
         "avoid_terrains": {"type": "array", "items": {"type": "string"}, "description": "terrains the route must never enter: road, grass, mud, ford"},
         "max_fuel": {"type": "number", "description": "maximum TOTAL fuel burned by the whole route (sum of terrain costs of the cells entered)"},
         "forbidden_cells": {"type": "array", "items": {"type": "array", "items": {"type": "integer"}}, "description": "cells [row, col] the route must never enter"}}}},
    {"name": "simulate",
     "description": ("Drive a planned route in the stochastic simulator (moves slip with some probability; the driver replans after a slip). "
                     "Returns outcome (delivered / stranded / over_budget / timeout), total cost, fuel left, number of slips and replans."),
     "parameters": {"type": "object", "properties": {
         "route_id": {"type": "string", "description": "id returned by plan_route"},
         "slip_probability": {"type": "number", "description": "chance that a move slips, 0 to 1 (default: the instance value 0.20)"},
         "seed": {"type": "integer", "description": "random seed (default 0)"}}, "required": ["route_id"]}},
    {"name": "check_fragile_exposure",
     "description": ("Damage report for the fragile parcel along a route: extra cost caused by mud/ford while the parcel is on board, "
                     "number of rough cells entered while carrying it, and when it is delivered."),
     "parameters": {"type": "object", "properties": {
         "route_id": {"type": "string", "description": "id returned by plan_route"}}, "required": ["route_id"]}},
]
TOOL_NAMES = tuple(t["name"] for t in TOOL_SPECS)
PARAMS = {t["name"]: set(t["parameters"]["properties"]) for t in TOOL_SPECS}
REQUIRED = {t["name"]: set(t["parameters"].get("required", [])) for t in TOOL_SPECS}


class Session:
    """The routes planned during one dispatcher run (route_id -> route and the plan result)."""

    def __init__(self, cfg=None):
        self.cfg = cfg or C.DEFAULT
        self.routes, self.plans = {}, {}

    def add(self, result):
        rid = f"r{len(self.routes) + 1}"
        self.routes[rid] = [tuple(c) for c in result["route"]]
        self.plans[rid] = result
        return rid


class RouteFollower(NaiveAgent):
    """Drives a GIVEN route; after a slip it replans from where it stands (plain A*, the dispatcher constraints are not re-applied)."""
    name = "route follower"

    def __init__(self, ctx, cfg, route):
        super().__init__(ctx, cfg)
        self.route0 = [tuple(c) for c in route]

    def reset(self, world):
        self.replans = self.plan_changes = self.infeasible_replans = self.nodes = 0
        self.path, self.k = list(self.route0), 0
        self.wps = self.ctx.waypoints(self.path, world.mask)


def _err(msg):
    return {"status": "error", "error": msg}


def _num(v, name):
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise TypeError(f"{name} must be a number, got {v!r}")
    return float(v)


def _plan_route(session, args):
    cfg = session.cfg
    n = len(cfg.stops)
    alg = args.get("algorithm", "astar")
    if not isinstance(alg, str):
        return _err(f"algorithm must be a string, got {alg!r}")
    used = alg if alg in ALGORITHMS else "astar"                 # lenient: unknown name -> astar (the result says which one ran)
    order, seen = [], set()
    so = args.get("stop_order") or []
    if not isinstance(so, (list, tuple)):
        return _err(f"stop_order must be a list of stop numbers, got {so!r}")
    for s in so:
        if isinstance(s, bool) or not isinstance(s, (int, float)) or int(s) != s:
            return _err(f"stop_order entries must be integers, got {s!r}")
        if 1 <= int(s) <= n and int(s) not in seen:             # lenient: unknown stop numbers are ignored
            order.append(int(s))
            seen.add(int(s))
    av = args.get("avoid_terrains") or []
    if not isinstance(av, (list, tuple)) or not all(isinstance(t, str) for t in av):
        return _err(f"avoid_terrains must be a list of terrain names, got {av!r}")
    av = [t for t in av if t in TERRAINS]                        # lenient: unknown terrain names are ignored
    mf = args.get("max_fuel")
    try:
        mf = None if mf is None else _num(mf, "max_fuel")
    except TypeError as e:
        return _err(str(e))
    cells = []
    for c in args.get("forbidden_cells") or []:
        if not (isinstance(c, (list, tuple)) and len(c) == 2 and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in c)):
            return _err(f"forbidden_cells entries must be [row, col] pairs, got {c!r}")
        r, col = int(c[0]), int(c[1])
        if 0 <= r < len(C.INSTANCE.grid) and 0 <= col < len(C.INSTANCE.grid):
            cells.append((r, col))
    cons = make_constraints(order, av, mf, cells)
    res = plan(cfg, cons, used)
    out = {"status": res["status"], "algorithm": used, "applied_constraints": cons.as_dict(), "nodes_expanded": res.get("expanded")}
    if res["status"] == "ok":
        out.update(route_id=session.add(res), cost=res["cost"], fuel_burn=res["fuel_burn"], moves=res["moves"],
                   delivery_order=res["delivery_order"])
    else:
        out["reason"] = res["reason"]
    return out


def _get_route(session, args):
    rid = args.get("route_id")
    if not isinstance(rid, str):
        return None, _err(f"route_id must be a string such as 'r1', got {rid!r}")
    if rid not in session.routes:
        known = ", ".join(session.routes) or "none yet (call plan_route first)"
        return None, _err(f"unknown route_id {rid!r}; routes available: {known}")
    return rid, None


def _simulate(session, args):
    rid, err = _get_route(session, args)
    if err:
        return err
    cfg = session.cfg
    try:
        slip = cfg.slip_probability if args.get("slip_probability") is None else _num(args["slip_probability"], "slip_probability")
        seed = 0 if args.get("seed") is None else int(_num(args["seed"], "seed"))
    except TypeError as e:
        return _err(str(e))
    route = session.routes[rid]
    ctx = get_context(cfg)
    r = run_episode(cfg, RouteFollower, None, slip, f"llm:{seed}", False, route=route)
    planned, _ = ctx.problem.replay(route)
    return {"status": "ok", "route_id": rid, "slip_probability": slip, "seed": seed, "outcome": r.reason,
            "stops_delivered": r.delivered, "planned_cost": planned, "total_cost": r.cost, "fuel_left": r.fuel_left,
            "slips": r.slips, "replans": r.replans, "turns": r.turns}


def _fragile(session, args):
    rid, err = _get_route(session, args)
    if err:
        return err
    try:
        rep = _fragile_report(session.routes[rid], session.cfg)
    except ValueError as e:
        return _err(str(e))
    stops = [tuple(s) for s in session.cfg.stops]
    return {"status": "ok", "route_id": rid, **{k: (list(v) if isinstance(v, tuple) else v) for k, v in rep.items()},
            "fragile_stop_number": stops.index(tuple(rep["fragile_stop"])) + 1}


_TOOLS = {"plan_route": _plan_route, "simulate": _simulate, "check_fragile_exposure": _fragile}


def execute(session, name, args):
    """Run a tool. Unknown tool or non-dict arguments give a clear error dict; nothing here raises for bad model output."""
    if name not in _TOOLS:
        return _err(f"unknown tool {name!r}; available tools: {', '.join(TOOL_NAMES)}")
    if not isinstance(args, dict):
        return _err(f"arguments must be a JSON object, got {type(args).__name__}")
    missing = REQUIRED[name] - set(args)
    if missing:
        return _err(f"missing required argument(s): {', '.join(sorted(missing))}")
    try:
        return _TOOLS[name](session, args)
    except Exception as e:                                       # a tool must never crash the agent loop
        return _err(f"{type(e).__name__}: {e}")

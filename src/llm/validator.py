"""Validation layer: check LLM-generated arguments against the INSTANCE before a tool runs (Part D).

`validate(name, args, session)` returns a list of issues {type, parameter, message}; empty = accept. On rejection the agent sends the
messages back as the tool observation, so the model can correct itself, and the tool is NOT executed.

Caught (by `type`):
  unknown_tool         tool name not in the tool list
  not_an_object        arguments are not a JSON object
  missing_parameter    a required parameter is absent
  unknown_parameter    a parameter the tool does not have (the lenient tool layer would silently drop it)
  bad_type             wrong JSON type (e.g. max_fuel = "low", stop_order = 3)
  unknown_algorithm    not one of astar, ucs, bfs, greedy, dls, ids (the tool would silently run astar)
  unknown_terrain      not one of road, grass, mud, ford (the tool would silently ignore it)
  bad_stop_index       stop number outside 1..number of stops, or listed twice (the tool would silently ignore it)
  fuel_out_of_range    max_fuel not in (0, 10000]
  bad_cell             forbidden cell is not a [row, col] pair inside the grid
  slip_out_of_range    slip_probability not in [0, 1]
  bad_seed             seed not an integer in [0, 1_000_000]
  unknown_route_id     route_id was never returned by plan_route in this run

NOT caught (by design: these need the user's intent, not the instance): a valid but wrong value (stop 2 instead of stop 3, mud instead of
ford), a constraint the user did not ask for, a constraint the user asked for but the model left out, a wrong tool choice, a request
that is infeasible only because of the map (that is the planner's answer), and a correct call whose result the model then misreports.
"""
from __future__ import annotations

from src import config as C
from src.llm.constraints import ALGORITHMS, TERRAINS
from src.llm.tools import PARAMS, REQUIRED, TOOL_NAMES

MAX_FUEL_LIMIT = 10_000
ISSUE_TYPES = ("unknown_tool", "not_an_object", "missing_parameter", "unknown_parameter", "bad_type", "unknown_algorithm",
               "unknown_terrain", "bad_stop_index", "fuel_out_of_range", "bad_cell", "slip_out_of_range", "bad_seed", "unknown_route_id")


def _issue(kind, param, msg):
    return {"type": kind, "parameter": param, "message": msg}


def _is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def validate(name, args, session):
    n_stops, size = len(session.cfg.stops), len(C.INSTANCE.grid)
    if name not in TOOL_NAMES:
        return [_issue("unknown_tool", name, f"There is no tool {name!r}. Available tools: {', '.join(TOOL_NAMES)}.")]
    if not isinstance(args, dict):
        return [_issue("not_an_object", "arguments", "Tool arguments must be a JSON object.")]
    out = []
    for p in sorted(REQUIRED[name] - set(args)):
        out.append(_issue("missing_parameter", p, f"Missing required parameter {p!r} for {name}."))
    for p in sorted(set(args) - PARAMS[name]):
        out.append(_issue("unknown_parameter", p, f"{name} has no parameter {p!r}. Its parameters are: {', '.join(sorted(PARAMS[name]))}."))
    a = args
    if name == "plan_route":
        if "algorithm" in a:
            if not isinstance(a["algorithm"], str):
                out.append(_issue("bad_type", "algorithm", "algorithm must be a string."))
            elif a["algorithm"] not in ALGORITHMS:
                out.append(_issue("unknown_algorithm", "algorithm",
                                  f"Unknown algorithm {a['algorithm']!r}. Valid algorithms: {', '.join(ALGORITHMS)}."))
        if a.get("stop_order") is not None:
            so = a["stop_order"]
            if not isinstance(so, list) or not all(_is_num(s) and int(s) == s for s in so):
                out.append(_issue("bad_type", "stop_order", "stop_order must be a list of integer stop numbers, e.g. [3]."))
            else:
                bad = [s for s in so if not 1 <= s <= n_stops]
                if bad:
                    out.append(_issue("bad_stop_index", "stop_order",
                                      f"Stop number(s) {bad} do not exist. There are {n_stops} stops, numbered 1 to {n_stops}."))
                if len(set(so)) != len(so):
                    out.append(_issue("bad_stop_index", "stop_order", "stop_order lists the same stop more than once."))
        if a.get("avoid_terrains") is not None:
            av = a["avoid_terrains"]
            if not isinstance(av, list) or not all(isinstance(t, str) for t in av):
                out.append(_issue("bad_type", "avoid_terrains", "avoid_terrains must be a list of terrain names."))
            else:
                for t in av:
                    if t not in TERRAINS:
                        out.append(_issue("unknown_terrain", "avoid_terrains",
                                          f"{t!r} is not a terrain. Valid terrains: {', '.join(TERRAINS)}."))
        if a.get("max_fuel") is not None:
            mf = a["max_fuel"]
            if not _is_num(mf):
                out.append(_issue("bad_type", "max_fuel", f"max_fuel must be a number, got {mf!r}."))
            elif not 0 < mf <= MAX_FUEL_LIMIT:
                out.append(_issue("fuel_out_of_range", "max_fuel", f"max_fuel = {mf} is out of range; give a number in (0, {MAX_FUEL_LIMIT}]."))
        if a.get("forbidden_cells") is not None:
            fc = a["forbidden_cells"]
            if not isinstance(fc, list):
                out.append(_issue("bad_type", "forbidden_cells", "forbidden_cells must be a list of [row, col] pairs."))
            else:
                for c in fc:
                    if not (isinstance(c, list) and len(c) == 2 and all(_is_num(x) and int(x) == x for x in c)):
                        out.append(_issue("bad_cell", "forbidden_cells", f"{c!r} is not a [row, col] pair of integers."))
                    elif not all(0 <= x < size for x in c):
                        out.append(_issue("bad_cell", "forbidden_cells", f"Cell {c} is outside the {size}x{size} grid (rows and columns 0 to {size - 1})."))
    else:
        if "route_id" in a:
            if not isinstance(a["route_id"], str):
                out.append(_issue("bad_type", "route_id", "route_id must be a string such as 'r1'."))
            elif a["route_id"] not in session.routes:
                known = ", ".join(session.routes) or "none yet; call plan_route first"
                out.append(_issue("unknown_route_id", "route_id", f"Unknown route_id {a['route_id']!r}. Routes available: {known}."))
        if name == "simulate":
            if a.get("slip_probability") is not None:
                sp = a["slip_probability"]
                if not _is_num(sp):
                    out.append(_issue("bad_type", "slip_probability", "slip_probability must be a number."))
                elif not 0 <= sp <= 1:
                    out.append(_issue("slip_out_of_range", "slip_probability", f"slip_probability = {sp} must be between 0 and 1."))
            if a.get("seed") is not None:
                sd = a["seed"]
                if not (_is_num(sd) and int(sd) == sd and 0 <= sd <= 1_000_000):
                    out.append(_issue("bad_seed", "seed", "seed must be an integer between 0 and 1000000."))
    return out


def format_issues(issues):
    """The text sent back to the model as the observation."""
    return {"status": "rejected_by_validator", "tool_was_executed": False,
            "issues": [f"{i['type']} ({i['parameter']}): {i['message']}" for i in issues],
            "hint": "Fix the arguments and call the tool again."}

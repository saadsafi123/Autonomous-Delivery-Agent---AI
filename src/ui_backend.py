"""Everything the Streamlit UI computes, with NO streamlit import (so it is testable and the app file stays thin).  Part E.

  make_config(params)      sidebar values -> Config (one place where the UI maps onto the single Config)
  param_problems(params)   cheap checks that give a clear message before anything expensive runs
  get_context_safe(cfg)    (context, None) or (None, message): never raises for an infeasible setting
  run_algorithm(...)       one search run with caps -> SearchResult (peak memory optional)
  fuel_profile(...)        fuel (and delivered mask) after every move of a route
  draw_grid(...)           the 34x34 map: terrain, blocked, one-way arrows, stations, depot, stops, route, agent, rival
  draw_fuel(...)           fuel-over-route chart
  heuristic_steps(...)     our own h taken apart at every turn of a route (the "How it works" tab)
  draw_heuristic(...)      our guess h against the true cost left, along the route
  tool_sentence(...)       a tool result of the LLM dispatcher in plain words (event_sentence: a scoring finding)
  city_html(...)           the animated city map (app/city_map.html) filled with a route or a recorded game
Every figure carries the group stamp (C.stamp()).
"""
from __future__ import annotations

import json
import time

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt                                  # noqa: E402
import numpy as np                                               # noqa: E402
from matplotlib.colors import ListedColormap                     # noqa: E402
from matplotlib.lines import Line2D                              # noqa: E402

from src import config as C                                      # noqa: E402
from src.game.context import get_context                         # noqa: E402
from src.heuristics import OwnHeuristic, baseline_farthest, baseline_nearest, mst_edges   # noqa: E402
from src.search.astar import astar                               # noqa: E402
from src.search.bfs import bfs                                   # noqa: E402
from src.search.dfs_dls import dls                               # noqa: E402
from src.search.greedy import greedy                             # noqa: E402
from src.search.ids import ids                                   # noqa: E402
from src.search.problem import FUEL_NAME                         # noqa: E402
from src.search.ucs import ucs                                   # noqa: E402

ALGORITHMS = ["BFS", "UCS", "DLS", "IDS", "Greedy", "A*", "Weighted A*"]
HEURISTICS = ["own (nearest + MST, max farthest)", "baseline 1 (5 x Manhattan to nearest stop)", "baseline 2 (5 x Manhattan to farthest stop)"]
USES_HEURISTIC = ("Greedy", "A*", "Weighted A*")
TERRAIN_COLOURS = {0: "#d9d9d9", 1: "#a8d08d", 2: "#a0785a", 3: "#7fb7e6"}      # road, grass, mud, ford
BLOCKED_COLOUR = "#2b2b2b"
NOT_FINISHED = "did not finish within cap"


# ------------------------------------------------------------------ parameters -> Config
def default_params():
    d = C.DEFAULT
    return {"algorithm": "A*", "heuristic": HEURISTICS[0], "weight": 1.5, "dls_limit": 60,
            "slip": d.slip_probability, "capacity": d.fuel_capacity,
            "one_way": d.one_way_streets, "fuel": d.fuel_limit, "fragile": d.fragile_enabled, "return_to_depot": d.return_to_depot,
            "stops": [tuple(s) for s in d.stops], "fragile_stop": tuple(d.fragile_stop),
            "rival_type": d.rival_type, "rival_depth": d.rival_depth, "rival_max_stay": d.rival_max_stay,
            "max_nodes": 150_000, "max_seconds": 20, "seed": 0, "with_rival": True, "agent": "game agent (Alpha-Beta)", "memory": True}


def make_config(p):
    """Sidebar parameters -> the single Config. Slip, stops, twist flags, rival depth etc. all come from here."""
    stops = tuple(tuple(s) for s in p["stops"])
    fragile = tuple(p["fragile_stop"]) if tuple(p["fragile_stop"]) in stops else (stops[0] if stops else C.DEFAULT.fragile_stop)
    return C.Config(slip_probability=float(p["slip"]), start=tuple(p.get("start", C.DEFAULT.start)), stops=stops, fuel_capacity=int(p["capacity"]),
                    one_way_streets=bool(p["one_way"]), fuel_limit=bool(p["fuel"]), fragile_enabled=bool(p["fragile"]),
                    return_to_depot=bool(p["return_to_depot"]), fragile_stop=fragile, rival_type=p["rival_type"],
                    rival_depth=int(p["rival_depth"]), rival_max_stay=int(p["rival_max_stay"]))


def structural(cfg):
    """cfg with every non-structural field (slip, rival, weights ...) reset to the default: the cache key for anything the planner computes.
    Changing the slip probability then reuses the world AND the plan; only the simulation is redone."""
    from src.game.context import NON_STRUCTURAL
    base = C.Config()
    return cfg.with_(**{f: getattr(base, f) for f in NON_STRUCTURAL})


def free_cells():
    g = C.INSTANCE.grid
    return [(r, c) for r in range(g.shape[0]) for c in range(g.shape[1]) if g[r, c] != C.BLOCKED]


def param_problems(p):
    """Human-readable problems that make the settings unusable (empty list = fine). Cheap, no search."""
    out = []
    stops = [tuple(s) for s in p["stops"]]
    g = C.INSTANCE.grid
    start = tuple(p.get("start", C.DEFAULT.start))           # only the viva mode moves the depot
    inside = lambda c: 0 <= c[0] < g.shape[0] and 0 <= c[1] < g.shape[1]
    if not all(inside(c) for c in [start] + stops):
        return [f"Every cell must be inside the grid (rows and columns 0 to {g.shape[0] - 1})."]
    if g[start] == C.BLOCKED:
        out.append(f"The depot cell {start} is a blocked cell.")
    if not stops:
        out.append("Choose at least one delivery stop.")
    if len(set(stops)) != len(stops):
        out.append("A stop is listed twice.")
    if start in stops:
        out.append(f"A stop is on the depot cell {start}; pick a different cell.")
    if any(g[s] == C.BLOCKED for s in stops):
        out.append("A chosen stop is a blocked cell.")
    if len(stops) > 8:
        out.append("More than 8 stops: the exact state space (2^stops) is too large for the live UI; use 8 or fewer.")
    if not 0.0 <= p["slip"] <= 1.0:
        out.append("Slip probability must be between 0 and 1.")
    cheapest = min(C.INSTANCE.terrain_cost.values())
    if p["fuel"] and p["capacity"] < cheapest:
        out.append(f"Fuel capacity {p['capacity']} is below the cheapest terrain cost ({cheapest}): the vehicle could not make a single move.")
    return out


def get_context_safe(cfg):
    """Build (or fetch from the module cache) the world for `cfg`. Returns (ctx, None) or (None, message)."""
    try:
        return get_context(cfg), None
    except RuntimeError as e:                         # fuel twist: does not bind / no feasible station set / no delivery exists
        msg = str(e)
        if "would not bind" in msg:
            msg += ". The fuel twist only matters when the tank is smaller than the least fuel a tour needs; switch the fuel twist off or lower the capacity."
        elif "no feasible" in msg or "raise capacity" in msg:
            msg += ". With this tank no tour is possible: raise the capacity or the number of stations."
        return None, msg
    except (ValueError, KeyError, IndexError, ZeroDivisionError) as e:
        return None, f"These settings cannot be built: {type(e).__name__}: {e}"


# ------------------------------------------------------------------ searching
def heuristic_for(problem, name):
    if name.startswith("baseline 1"):
        return baseline_nearest(problem)
    if name.startswith("baseline 2"):
        return baseline_farthest(problem)
    return OwnHeuristic(problem)


MEMORY_PASS_MAX_SECONDS = 3.0      # the tracemalloc pass is ~4x slower; skip it (memory shown as "-") when the plain run already took longer


def _measure_if_fast(algo, problem, *args, **kwargs):
    """Like src.search.common.measure, but only repeats the run under tracemalloc when the first run was quick (keeps the UI responsive)."""
    result = algo(problem, *args, **kwargs)
    if result.runtime > MEMORY_PASS_MAX_SECONDS:
        return result
    import tracemalloc
    second = dict(kwargs)
    if result.status == "cap_time":
        second["max_nodes"], second["max_seconds"] = result.expanded, None
    tracemalloc.start()
    try:
        algo(problem, *args, **second)
        result.peak_memory_kb = tracemalloc.get_traced_memory()[1] / 1024
    finally:
        tracemalloc.stop()
    return result


def run_algorithm(problem, algorithm, heuristic=HEURISTICS[0], weight=1.5, dls_limit=60, max_nodes=150_000, max_seconds=20, memory=True):
    """One run of one algorithm with the node and time caps. Returns the SearchResult (status 'cap_nodes'/'cap_time' = did not finish)."""
    caps = {"max_nodes": int(max_nodes), "max_seconds": float(max_seconds)}
    run = _measure_if_fast if memory else (lambda f, *a, **k: f(*a, **k))
    h = heuristic_for(problem, heuristic) if algorithm in USES_HEURISTIC else None
    if algorithm == "BFS":
        return run(bfs, problem, **caps)
    if algorithm == "UCS":
        return run(ucs, problem, **caps)
    if algorithm == "DLS":
        return run(dls, problem, int(dls_limit), **caps)
    if algorithm == "IDS":
        return run(ids, problem, **caps)
    if algorithm == "Greedy":
        return run(greedy, problem, h, **caps)
    if algorithm == "A*":
        return run(astar, problem, h, **caps)
    if algorithm == "Weighted A*":
        return run(astar, problem, h, weight=float(weight), **caps)
    raise ValueError(f"unknown algorithm {algorithm!r}")


def status_text(res):
    """The sentence shown in the metrics table."""
    return {"solved": "solved", "cap_nodes": NOT_FINISHED + " (node cap)", "cap_time": NOT_FINISHED + " (time cap)",
            "cutoff": "depth limit reached, no goal inside it", "no_solution": "no solution exists",
            "max_depth": "gave up at maximum depth", "memory_limit": "memory limit"}.get(res.status, res.status)


def fuel_profile(problem, path):
    """[(cell, delivered_mask, fuel)] after every move of `path` (fuel None if the fuel twist is off)."""
    state = problem.initial_state()
    out = [state]
    for cell in path[1:]:
        for nxt, _ in problem.successors(state):
            if nxt[0] == tuple(cell):
                state = nxt
                break
        else:
            raise ValueError(f"route step to {tuple(cell)} is not a legal move")
        out.append(state)
    return out


def route_facts(problem, res):
    """Metrics that need the route itself: terrain burn, fuel low point, refuels, delivery order."""
    if not res.solved:
        return {}
    prof = fuel_profile(problem, res.path)
    burn = sum(problem.stack.terrain_cost(c) for c in res.path[1:])
    fuels = [s[2] for s in prof if s[2] is not None]
    refuels = sum(1 for a, b in zip(prof, prof[1:]) if a[2] is not None and b[2] is not None and b[2] > a[2])
    order = [problem.stops.index(c) + 1 for c in res.path if c in problem.stops]
    seen = []
    for s in order:
        if s not in seen:
            seen.append(s)
    return {"fuel_burned": burn, "min_fuel": min(fuels) if fuels else None, "refuels": refuels if fuels else None, "delivery_order": seen}


def heuristic_steps(problem, path):
    """Our own h taken apart at every turn of an OPTIMAL route: one dict per turn with nearest, tree links, farthest, h and the
    true cost left. The rest of an optimal route is itself optimal, so (total cost - cost so far) is the exact cost left."""
    h = OwnHeuristic(problem)
    name = {**{problem.start: "depot"}, **{s: f"stop {i}" for i, s in enumerate(problem.stops, start=1)}}
    frames = route_frames(problem, path)
    out = []
    for turn, (state, frame) in enumerate(zip(fuel_profile(problem, path), frames)):
        pos, mask, _ = state
        todo = [s for i, s in enumerate(problem.stops) if not mask >> i & 1]
        home = [problem.start] if problem.return_to_depot else []
        near = min(((h.d(pos, s), name[s]) for s in todo), default=None)
        far = max(((h.d(pos, s), name[s]) for s in todo + home), default=None)
        links = [(name[u], name[v], w) for u, v, w in mst_edges(todo + home, h._sym)] if todo else []
        out.append({"turn": turn, "cell": pos, "done": [name[s] for s in problem.stops if s not in todo], "todo": [name[s] for s in todo],
                    "nearest": near, "links": links, "tree": sum(w for _, _, w in links), "farthest": far,
                    "h": h(state), "left": frames[-1]["cost"] - frame["cost"]})
    return out


def metrics_row(problem, res, algorithm, heuristic=None, with_route=True):
    f = route_facts(problem, res) if with_route else {}
    return {"algorithm": algorithm, "heuristic": heuristic if algorithm in USES_HEURISTIC else "-", "status": status_text(res),
            "cost": None if res.cost is None else float(res.cost), "moves": res.moves, "nodes expanded": res.expanded,
            "time (s)": round(res.runtime, 3), "peak memory (KB)": None if res.peak_memory_kb is None else round(res.peak_memory_kb, 1),
            "fuel burned": f.get("fuel_burned"), "lowest fuel on route": f.get("min_fuel"), "refuels": f.get("refuels"),
            "delivery order": " > ".join(map(str, f["delivery_order"])) if f else "-"}


# ------------------------------------------------------------------ the LLM dispatcher in plain words
RULE_WORDS = {"stop_order": "the stop order", "avoid_terrains": "the ground to avoid", "max_fuel": "the fuel limit", "forbidden_cells": "the forbidden cell"}


def tool_sentence(name, obs):
    """What a tool answered (the Observation of one step), as one or two plain sentences with its real numbers."""
    status = obs.get("status")
    if status == "rejected_by_validator":
        return "The validator stopped this call, so the tool did not run. Reason: " + "; ".join(obs["issues"])
    if status == "infeasible":
        return f"Our planner says this is impossible: {obs.get('reason', 'no route exists')}."
    if status != "ok":
        return f"The tool answered: {status}. {obs.get('reason') or obs.get('error') or obs.get('message') or ''}".strip()
    if name == "plan_route":
        used = {k: v for k, v in obs["applied_constraints"].items() if v}
        rules = "; ".join(f"{RULE_WORDS.get(k, k)}: {v:g}" if isinstance(v, float) else f"{RULE_WORDS.get(k, k)}: {', '.join(map(str, v))}" for k, v in used.items())
        return (f"Our planner found route {obs['route_id']}: cost {obs['cost']:g}, fuel {obs['fuel_burn']:g}, {obs['moves']} moves, delivery order {', '.join(map(str, obs['delivery_order']))}. "
                + (f"Rules it followed: {rules}." if rules else "No special rules were given."))
    if name == "simulate":
        return (f"Test drive of route {obs['route_id']} with slip probability {obs['slip_probability']:g}: {obs['outcome']}, {obs['stops_delivered']} parcels delivered, "
                f"{obs['slips']} slips, real cost {obs['total_cost']:g} (planned {obs['planned_cost']:g}).")
    if name == "check_fragile_exposure":
        return f"The fragile parcel crosses {obs['rough_cells']} mud or water cells on route {obs['route_id']}. Extra cost: {obs['damage_cost']:g}."
    return "The tool finished."


def event_sentence(kind, detail):
    """One finding of src/llm/evaluate.py in plain words (unknown findings are shown as they are)."""
    if kind == "misreport":
        return ("Gemini printed a tool call as text and gave no real answer." if "written as text" in detail else
                "The route from our planner is correct, but Gemini's final answer wrongly says it is impossible or over the limit.")
    if kind == "wrong_tool" and "unneeded_tool" in detail:
        return f"Gemini also used `{detail.split(': ', 1)[1].split(' ')[0]}`, which nobody asked for. Extra work, but the answer is still right."
    if kind == "ignored_constraint" and "without the requested" in detail:
        rule = detail.rsplit(" ", 1)[1]
        return f"Gemini left out something from the request: {RULE_WORDS.get(rule, rule)}."
    if kind == "invented_argument" and "unknown_parameter" in detail:
        return f"Gemini sent an input name that does not exist ({detail.split(chr(39))[1]}) and then corrected it."
    return f"{kind.replace('_', ' ')}: {detail}"


# ------------------------------------------------------------------ the animated city map
CITY_TEMPLATE = C.ROOT / "app" / "city_map.html"
CITY_MARK = "/*CITY_DATA*/null/*END*/"


def route_frames(problem, path):
    """A planned route as playback frames: position, cost so far and fuel after every move (costs come from the search problem itself)."""
    state, cost = problem.initial_state(), 0
    frames = [{"p": state[0], "rival": None, "ev": "", "cost": 0, "fuel": state[2]}]
    for cell in path[1:]:
        for nxt, step in problem.successors(state):
            if nxt[0] == tuple(cell):
                state, cost = nxt, cost + step
                break
        else:
            raise ValueError(f"route step to {tuple(cell)} is not a legal move")
        frames.append({"p": state[0], "rival": None, "ev": "move", "cost": cost, "fuel": state[2]})
    return frames


def episode_frames(cfg, log, rival0):
    """A recorded game (EpisodeResult.trace) as playback frames. The trace stores the rival BEFORE its reply to a move,
    so the rival after turn i is the one stored with move i + 1."""
    n = len(log)
    frames = [{"p": cfg.start, "rival": log[0][1] if n else rival0, "ev": "", "cost": 0, "fuel": cfg.fuel_capacity if cfg.fuel_limit else None,
               "replans": 0, "wp": log[0][7] if n else None}]
    for i, (pos, _, outcome, cost, fuel, aim, replans, wp) in enumerate(log, start=1):
        frames.append({"p": pos, "rival": log[min(i, n - 1)][1], "ev": outcome, "cost": cost, "fuel": fuel, "replans": replans, "wp": wp,
                       "aim": aim if outcome == "slip" else None})
    return frames


def city_payload(cfg, problem, frames, title, route=None, game=False, outcome=None):
    """Everything app/city_map.html needs. outcome = (kind, sentence) shown on the last turn of a game."""
    ow, fuel = problem.stack.get("one_way_streets"), problem.stack.get(FUEL_NAME)
    streets = [] if ow is None else sorted((b, a) for a, b in ow.forbidden if (b, a) not in ow.forbidden)      # open only from b to a
    names = ["road", "grass", "mud", "ford"]
    return {"grid": C.INSTANCE.grid.tolist(), "names": names, "costs": [C.INSTANCE.terrain_cost[k] for k in names],
            "start": cfg.start, "stops": [{"p": s, "fragile": cfg.fragile_enabled and tuple(s) == tuple(cfg.fragile_stop)} for s in cfg.stops],
            "stations": [] if fuel is None else sorted(c for c in fuel.stations if c != tuple(cfg.start)),
            "one_way": streets, "capacity": cfg.fuel_capacity, "route": route, "frames": frames, "title": title, "game": game, "follow": game,
            "outcome": outcome and {"kind": outcome[0], "text": outcome[1]}, "stamp": C.stamp()}


def city_html(payload):
    """The page with the payload inside. '<' is escaped so that no text in the data can end the script tag."""
    text = json.dumps(payload, default=int, separators=(",", ":")).replace("<", "\\u003c")
    return CITY_TEMPLATE.read_text(encoding="utf-8").replace(CITY_MARK, text)


# ------------------------------------------------------------------ drawing
def _cmap():
    return ListedColormap([BLOCKED_COLOUR] + [TERRAIN_COLOURS[i] for i in range(4)])


def draw_grid(cfg, problem, route=None, agent=None, rival=None, trail=None, waypoint=None, title="", figsize=(8.4, 8.8)):
    """The map. route = planned path (blue line), trail = cells already driven (orange), agent/rival = current cells."""
    g = C.INSTANCE.grid
    n = g.shape[0]
    fig, ax = plt.subplots(figsize=figsize)
    ax.imshow(g + 1, cmap=_cmap(), vmin=0, vmax=4, interpolation="nearest")
    ow = problem.stack.get("one_way_streets")
    if ow is not None:                                          # forbidden (a, b) with (b, a) allowed: the street is open only b -> a
        arrows = [(a, b) for (a, b) in ow.forbidden if (b, a) not in ow.forbidden]
        if arrows:                                              # one quiver call (hundreds of ax.annotate calls take seconds)
            ax.quiver([b[1] * 0.8 + a[1] * 0.2 for a, b in arrows], [b[0] * 0.8 + a[0] * 0.2 for a, b in arrows],
                      [0.6 * (a[1] - b[1]) for a, b in arrows], [0.6 * (a[0] - b[0]) for a, b in arrows],
                      angles="xy", scale_units="xy", scale=1, color="#5b6470", alpha=0.75, width=0.0022, headwidth=3.5, headlength=3.5, zorder=3)
    fuel = problem.stack.get(FUEL_NAME)
    if fuel is not None:
        st_cells = [c for c in fuel.stations if c != tuple(cfg.start)]
        ax.scatter([c[1] for c in st_cells], [c[0] for c in st_cells], marker="P", s=110, c="#f1c40f", edgecolors="black", zorder=4)
    if route:
        ax.plot([c[1] for c in route], [c[0] for c in route], "-", color="#1f4e9c", lw=2.2, alpha=0.9, zorder=5)
    if trail:
        ax.plot([c[1] for c in trail], [c[0] for c in trail], "-", color="#e67e22", lw=2.6, zorder=6)
    ax.scatter([cfg.start[1]], [cfg.start[0]], marker="s", s=170, c="#2ecc71", edgecolors="black", zorder=7)
    for i, s in enumerate(cfg.stops, start=1):
        fr = cfg.fragile_enabled and tuple(s) == tuple(cfg.fragile_stop)
        ax.scatter([s[1]], [s[0]], marker="*", s=380, c="#e74c3c" if fr else "#8e44ad", edgecolors="black", zorder=8)
        ax.text(s[1] + 0.55, s[0] - 0.55, f"{i}{' FRAGILE' if fr else ''}", fontsize=8, weight="bold", zorder=9,
                bbox={"fc": "white", "ec": "none", "alpha": 0.8, "pad": 0.5})
    if waypoint:
        ax.scatter([waypoint[1]], [waypoint[0]], marker="x", s=90, c="black", zorder=8)
    if rival:
        ax.scatter([rival[1]], [rival[0]], marker="X", s=230, c="#c0392b", edgecolors="white", linewidths=1.2, zorder=10)
    if agent:
        ax.scatter([agent[1]], [agent[0]], marker="o", s=190, c="#3498db", edgecolors="black", linewidths=1.5, zorder=10)
    ax.set_xticks(range(0, n, 4))
    ax.set_yticks(range(0, n, 4))
    ax.tick_params(labelsize=7)
    ax.set_xlim(-0.5, n - 0.5)
    ax.set_ylim(n - 0.5, -0.5)
    ax.set_title(title or f"Instance {C.INSTANCE.instance_id}, {n}x{n}", fontsize=10)
    legend = [Line2D([], [], marker="s", ls="", color=TERRAIN_COLOURS[0], mec="grey", label=f"road ({C.INSTANCE.terrain_cost['road']})"),
              Line2D([], [], marker="s", ls="", color=TERRAIN_COLOURS[1], mec="grey", label=f"grass ({C.INSTANCE.terrain_cost['grass']})"),
              Line2D([], [], marker="s", ls="", color=TERRAIN_COLOURS[2], mec="grey", label=f"mud ({C.INSTANCE.terrain_cost['mud']})"),
              Line2D([], [], marker="s", ls="", color=TERRAIN_COLOURS[3], mec="grey", label=f"ford ({C.INSTANCE.terrain_cost['ford']})"),
              Line2D([], [], marker="s", ls="", color=BLOCKED_COLOUR, label="blocked"),
              Line2D([], [], marker="s", ls="", color="#2ecc71", mec="black", label="depot"),
              Line2D([], [], marker="*", ls="", color="#8e44ad", mec="black", ms=11, label="stop"),
              Line2D([], [], marker="*", ls="", color="#e74c3c", mec="black", ms=11, label="fragile stop"),
              Line2D([], [], marker="P", ls="", color="#f1c40f", mec="black", label="charging station"),
              Line2D([], [], marker=r"$\rightarrow$", ls="", color="#5b6470", ms=12, label="one-way street"),
              Line2D([], [], color="#1f4e9c", lw=2, label="planned route"),
              Line2D([], [], marker="X", ls="", color="#c0392b", label="rival"),
              Line2D([], [], marker="o", ls="", color="#3498db", mec="black", label="agent")]
    ax.legend(handles=legend, loc="upper left", bbox_to_anchor=(1.01, 1.0), fontsize=7, frameon=False)
    fig.text(0.5, 0.005, C.stamp(), ha="center", fontsize=7)
    fig.tight_layout(rect=(0, 0.02, 1, 1))
    return fig


def draw_fuel(problem, path, capacity, title="Fuel along the route"):
    prof = fuel_profile(problem, path)
    fuels = [s[2] for s in prof]
    fig, ax = plt.subplots(figsize=(8, 3))
    ax.fill_between(range(len(fuels)), fuels, color="#00664b", alpha=0.12)
    ax.plot(range(len(fuels)), fuels, color="#00664b", lw=2)
    ax.spines[["top", "right"]].set_visible(False)
    delivered = [i for i in range(1, len(prof)) if prof[i][1] != prof[i - 1][1]]
    ax.scatter(delivered, [fuels[i] for i in delivered], marker="*", s=140, c="#8e44ad", edgecolors="black", zorder=5, label="delivery")
    refuel = [i for i in range(1, len(prof)) if fuels[i] > fuels[i - 1]]
    ax.scatter(refuel, [fuels[i] for i in refuel], marker="P", s=70, c="#f1c40f", edgecolors="black", zorder=5, label="refuel")
    ax.axhline(0, color="red", lw=0.8)
    ax.set_ylim(-5, capacity * 1.05)
    ax.set_xlabel("move number")
    ax.set_ylabel("fuel in the tank")
    ax.set_title(title, fontsize=10)
    ax.legend(fontsize=7, loc="upper right")
    fig.text(0.5, 0.005, C.stamp(), ha="center", fontsize=7)
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    return fig


def draw_heuristic(steps, title="Our guess h never goes above the true cost left"):
    turns, h, left = [s["turn"] for s in steps], [s["h"] for s in steps], [s["left"] for s in steps]
    fig, ax = plt.subplots(figsize=(8, 3))
    ax.fill_between(turns, h, left, color="#00664b", alpha=0.10)
    ax.plot(turns, left, color="#37474f", lw=2, label="true cost left")
    ax.plot(turns, h, color="#00664b", lw=2, ls="--", label="our guess h")
    ax.spines[["top", "right"]].set_visible(False)
    ax.set_ylim(bottom=0)
    ax.set_xlabel("turn")
    ax.set_ylabel("cost")
    ax.set_title(title, fontsize=10)
    ax.legend(fontsize=8, loc="upper right")
    fig.text(0.5, 0.005, C.stamp(), ha="center", fontsize=7)
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    return fig


def draw_bars(rows, title="Nodes expanded per algorithm (log scale)"):
    # horizontal bars: long names such as "A* [own (nearest + MST, max farthest)]" stay readable, one row per run
    names = [r["algorithm"] for r in rows][::-1]
    rows_r = rows[::-1]
    vals = [max(1, r["nodes expanded"]) for r in rows_r]
    cols = ["#00664b" if r["status"] == "solved" else "#c8352b" for r in rows_r]
    fig, ax = plt.subplots(figsize=(8, max(2.6, 0.45 * len(rows) + 1.4)))
    ax.barh(names, vals, color=cols)
    ax.set_xscale("log")
    ax.spines[["top", "right"]].set_visible(False)
    ax.set_xlabel("nodes expanded (log scale)")
    ax.tick_params(axis="y", labelsize=8)
    for y, (v, r) in enumerate(zip(vals, rows_r)):             # the value at the end of each bar
        ax.text(v * 1.08, y, f"{v:,}" + ("" if r["status"] == "solved" else "  (capped)"), va="center", fontsize=7)
    ax.set_xlim(right=max(vals) * 8)
    ax.set_title(title.replace(" (log scale)", "") + "   (red = did not finish)", fontsize=10)
    fig.text(0.5, 0.005, C.stamp(), ha="center", fontsize=7)
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    return fig


def fig_png(fig, dpi=110):
    """Figure -> PNG bytes (the app caches the bytes, so a repeated setting is not redrawn)."""
    import io
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=dpi)
    plt.close(fig)
    return buf.getvalue()


def timed(fn, *a, **k):
    t0 = time.perf_counter()
    out = fn(*a, **k)
    return out, time.perf_counter() - t0

"""Verification helpers: a small from-scratch UCS over the full twisted state space.

State = (position, delivered_mask, extras)   extras = one entry per twist (fuel for the fuel twist).
This is used to PROVE the generated instance is solvable (and to measure the state space);
the real Part-B planners live in src/search/.

Run `python -m src.twists.verify` to print the stage-0 report (with the group stamp).
"""
import heapq
import itertools
import time

from src import config as C


def ucs_tour(stack, start, stops, return_to_depot=False, dead_fn=None, want_path=False,
             explore_all=False, max_expansions=None):
    """Uniform-cost search for 'visit every stop' (and return to start if asked).

    dead_fn(pos, mask, extras) -> True prunes a state that can never finish (stranded).
    explore_all=True ignores the goal and floods the whole reachable state space
    (used only to MEASURE how big it is). Returns a dict of results.
    """
    stops = list(stops)
    stop_bit = {s: 1 << i for i, s in enumerate(stops)}
    full = (1 << len(stops)) - 1
    init = (start, stop_bit.get(start, 0), stack.initial_extras())
    best = {init: 0}
    parent = {init: None}
    tie = itertools.count()
    heap = [(0, next(tie), init)]
    expanded = generated = pruned = 0
    goal = None
    t0 = time.perf_counter()
    while heap:
        g, _, state = heapq.heappop(heap)
        if g > best[state]:
            continue                        # stale heap entry
        pos, mask, extras = state
        if not explore_all and mask == full and (not return_to_depot or pos == start):
            goal = (g, state)
            break
        expanded += 1
        if max_expansions and expanded > max_expansions:
            break
        for nxt, cost, new_extras in stack.moves(pos, extras):
            ns = (nxt, mask | stop_bit.get(nxt, 0), new_extras)
            if dead_fn is not None and dead_fn(*ns):
                pruned += 1
                continue
            ng = g + cost
            if ng < best.get(ns, float("inf")):
                best[ns] = ng
                generated += 1
                if want_path:
                    parent[ns] = state
                heapq.heappush(heap, (ng, next(tie), ns))
    res = {"found": goal is not None, "cost": goal[0] if goal else None, "expanded": expanded,
           "generated": generated, "pruned": pruned, "distinct_states": len(best),
           "seconds": time.perf_counter() - t0}
    if goal and want_path:
        path, s = [], goal[1]
        while s is not None:
            path.append(s[0])
            s = parent[s]
        res["path"] = path[::-1]
    return res


def reverse_dists(stack, targets, cells):
    """For each target t: {cell: cheapest cost to reach t from cell} on the DIRECTED base graph
    (only the structural twists, e.g. one-way; extras ignored). Reverse Dijkstra from t.
    Cost of an edge = terrain cost of the cell entered (same as the real cost model)."""
    rev = {c: [] for c in cells}
    init = stack.initial_extras()
    for c in cells:
        for nxt, cost, _ in stack.moves(c, init):
            rev[nxt].append((c, cost))
    out = {}
    for t in targets:
        d = {t: 0}
        heap = [(0, t)]
        while heap:
            g, v = heapq.heappop(heap)
            if g > d[v]:
                continue
            for u, cost in rev[v]:
                if g + cost < d.get(u, float("inf")):
                    d[u] = g + cost
                    heapq.heappush(heap, (g + cost, u))
        out[t] = d
    return out


def stage0_report(cfg=None):
    """Build everything for cfg and return a dict of facts (also printed by __main__)."""
    from src.twists.build import build_stack
    cfg = cfg or C.DEFAULT
    full_stack = build_stack(cfg)
    base_stack = build_stack(cfg.with_(fuel_limit=False))
    rep = {"config": cfg}
    ow = full_stack.get("one_way_streets")
    if ow:
        rep["one_way"] = ow.info
    unc = ucs_tour(base_stack, cfg.start, cfg.stops, cfg.return_to_depot, want_path=True)
    rep["unconstrained"] = unc
    fu = full_stack.get("fuel_limit_with_charging_stations")
    if fu:
        from src.twists.fuel import make_dead_fn
        rep["fuel"] = fu.info
        rep["stations"] = sorted(fu.stations)
        dead = make_dead_fn(full_stack, base_stack, cfg)
        con = ucs_tour(full_stack, cfg.start, cfg.stops, cfg.return_to_depot, dead_fn=dead, want_path=True)
        rep["constrained"] = con
        flood = ucs_tour(full_stack, cfg.start, cfg.stops, cfg.return_to_depot, dead_fn=dead, explore_all=True)
        rep["flood"] = flood
        k = len(cfg.stops)
        n_cells = fu.info["component_cells"]
        rep["state_space_bound"] = n_cells * (2 ** k) * (cfg.fuel_capacity + 1)
    return rep


if __name__ == "__main__":
    r = stage0_report()
    print(C.stamp())
    print("instance", C.INSTANCE.instance_id, "| config", r["config"])
    for k, v in r.items():
        if k != "config":
            print(k, ":", {a: b for a, b in v.items() if a != "path"} if isinstance(v, dict) else v)

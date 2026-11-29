"""Verification helpers: a small from-scratch UCS over the full twisted state space.

State = (position, delivered_mask, extras)   extras = one entry per twist (fuel for the fuel twist).
This is used to PROVE the generated instance is solvable (and to measure the state space);
the real Part-B planners live in src/search/.

Run `python -m src.twists.verify` to print the twist-verification report (with the group stamp).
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
        for nxt, cost, new_extras in stack.moves(pos, extras, mask):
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


def reverse_dists(stack, targets, cells, metric="travel"):
    """For each target t: {cell: cheapest cost to reach t from cell} on the DIRECTED base graph
    (only the structural twists, e.g. one-way; extras ignored). Reverse Dijkstra from t.
    metric="travel": edge cost as the real cost model says (twist surcharges included, nothing
    delivered yet). metric="terrain": plain terrain cost of the entered cell = FUEL burned, which
    is what stranded-state pruning must use (e.g. fragile cargo changes cost but not fuel)."""
    rev = {c: [] for c in cells}
    init = stack.initial_extras()
    for c in cells:
        for nxt, cost, _ in stack.moves(c, init):
            rev[nxt].append((c, stack.terrain_cost(nxt) if metric == "terrain" else cost))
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


def delivery_order(path, stops):
    """Stops in the order the route first reaches them."""
    order = []
    for cell in path:
        if cell in stops and cell not in order:
            order.append(cell)
    return order


def solve_tour(cfg):
    """Optimal full delivery for cfg with whatever twists it enables (UCS, with stranded pruning)."""
    from src.twists.build import build_stack
    from src.twists.fuel import make_dead_fn
    stack = build_stack(cfg)
    dead = make_dead_fn(stack, build_stack(cfg.with_(fuel_limit=False)), cfg) if cfg.fuel_limit else None
    return ucs_tour(stack, cfg.start, cfg.stops, cfg.return_to_depot, dead_fn=dead, want_path=True)


def fragile_report(cfg=None, multipliers=(2, 3, 5)):
    """Third twist numbers: tour cost with the twist on vs off, delivery order, feasibility.

    headline     : the full problem as cfg defines it (fuel on if cfg.fuel_limit), twist off vs on
    sensitivity  : fuel-free tours for every choice of fragile stop and several multipliers
    fuel_by_stop : the same with fuel rules on at cfg.fragile_multiplier
    """
    from src.twists.third import check_fragile_exposure, resolve_fragile_stop
    cfg = cfg or C.DEFAULT
    stops = [tuple(s) for s in cfg.stops]
    fragile, source = resolve_fragile_stop(cfg)
    off = solve_tour(cfg.with_(fragile_enabled=False))
    on = solve_tour(cfg.with_(fragile_enabled=True))
    expo = check_fragile_exposure(on["path"], cfg.with_(fragile_enabled=True)) if on["found"] else None
    rep = {"fragile_stop": fragile, "source": source, "multiplier": cfg.fragile_multiplier,
           "rough_terrains": tuple(cfg.rough_terrains), "fuel_on": cfg.fuel_limit,
           "cost_off": off["cost"], "cost_on": on["cost"], "extra_cost": on["cost"] - off["cost"],
           "order_off": delivery_order(off["path"], stops), "order_on": delivery_order(on["path"], stops),
           "route_changed": on["path"] != off["path"], "feasible_with_fuel": on["found"],
           "exposure_on_optimal_route": expo, "sensitivity": [], "fuel_by_stop": []}
    rep["order_changed"] = rep["order_off"] != rep["order_on"]
    for fs in stops:                     # fuel-free grid: cheap, shows when the order flips
        base = cfg.with_(fuel_limit=False)
        o = solve_tour(base.with_(fragile_enabled=False))
        o_order = delivery_order(o["path"], stops)
        for m in multipliers:
            r = solve_tour(base.with_(fragile_enabled=True, fragile_stop=fs, fragile_multiplier=m))
            r_order = delivery_order(r["path"], stops)
            rep["sensitivity"].append({"fragile_stop": fs, "multiplier": m, "cost_off": o["cost"],
                                       "cost_on": r["cost"], "order_off": o_order, "order_on": r_order,
                                       "order_changed": o_order != r_order})
    if cfg.fuel_limit:                   # fuel on: show a fuel-feasible delivery exists for every choice
        for fs in stops:
            r = solve_tour(cfg.with_(fragile_enabled=True, fragile_stop=fs))
            r_order = delivery_order(r["path"], stops) if r["found"] else None
            rep["fuel_by_stop"].append({"fragile_stop": fs, "found": r["found"], "cost_on": r["cost"],
                                        "cost_off": off["cost"], "order_on": r_order,
                                        "order_changed": r_order != rep["order_off"]})
    return rep


def save_twist_tables(rep, path=None):
    """Write the twist-verification numbers (with the group stamp) to report/tables/A_twist_verification.md."""
    from pathlib import Path
    path = Path(path) if path else C.ROOT / "report" / "tables" / "A_twist_verification.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    L = [f"**{C.stamp()}**", "", f"Instance {C.INSTANCE.instance_id}", ""]
    if "one_way" in rep:
        o = rep["one_way"]
        L += ["## One-way streets", f"- pairs {o['pairs']}, oriented {o['oriented']}, rejected {o['rejected']}, "
              f"**actual fraction {o['actual_fraction']:.3f}** (target {o['target_fraction']})", ""]
    if "fuel" in rep:
        f = rep["fuel"]
        L += ["## Fuel", f"- capacity {f['capacity']}, stations {rep['stations']}",
              f"- least fuel any tour needs {f['min_fuel_needed']} (> capacity, so the twist binds)",
              f"- optimal tour cost with the twists enabled in the config: fuel-free {f['fuel_free_optimum']}, "
              f"with fuel rules {f['fuel_optimum']}",
              f"- state space: bound {rep['state_space_bound']}, reachable {rep['flood']['distinct_states']}, "
              f"UCS expanded {rep['constrained']['expanded']}", ""]
    fr = rep.get("fragile")
    if fr:
        L += ["## Fragile cargo (third twist)",
              f"- fragile stop {fr['fragile_stop']} ({fr['source']}), multiplier {fr['multiplier']}, "
              f"rough {fr['rough_terrains']}, fuel rules {'on' if fr['fuel_on'] else 'off'}",
              f"- optimal tour cost off {fr['cost_off']} -> on {fr['cost_on']} (+{fr['extra_cost']}); "
              f"order off {fr['order_off']} -> on {fr['order_on']} (changed: {fr['order_changed']})",
              f"- fuel-feasible full delivery exists: {fr['feasible_with_fuel']}", "",
              "Fuel-free sensitivity:", "",
              "| fragile stop | x | cost off | cost on | order off | order on | order changed |",
              "|---|---|---|---|---|---|---|"]
        for r in fr["sensitivity"]:
            L.append(f"| {r['fragile_stop']} | {r['multiplier']} | {r['cost_off']} | {r['cost_on']} | "
                     f"{r['order_off']} | {r['order_on']} | {r['order_changed']} |")
        if fr["fuel_by_stop"]:
            L += ["", "With fuel rules on:", "",
                  "| fragile stop | feasible | cost off | cost on | order on | order changed |",
                  "|---|---|---|---|---|---|"]
            for r in fr["fuel_by_stop"]:
                L.append(f"| {r['fragile_stop']} | {r['found']} | {r['cost_off']} | {r['cost_on']} | "
                         f"{r['order_on']} | {r['order_changed']} |")
    path.write_text("\n".join(L) + "\n", encoding="utf8")
    return path


def twist_report(cfg=None):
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
    rep["fragile"] = fragile_report(cfg)       # on/off comparison (twist is forced on inside)
    return rep


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true", help="writes to report/quick/ (the checks themselves are already fast)")
    quick = ap.parse_args(argv).quick
    r = twist_report()
    print(C.stamp())
    print("instance", C.INSTANCE.instance_id, "| config", r["config"])
    for k, v in r.items():
        if k not in ("config", "fragile"):
            print(k, ":", {a: b for a, b in v.items() if a != "path"} if isinstance(v, dict) else v)
    fr = r["fragile"]
    print("fragile :", {a: b for a, b in fr.items() if a not in ("sensitivity", "fuel_by_stop")})
    for row in fr["sensitivity"] + fr["fuel_by_stop"]:
        print("   ", row)
    path = C.ROOT / "report" / "quick" / "tables" / "A_twist_verification.md" if quick else None
    print("saved", save_twist_tables(r, path))
    print(C.stamp())


if __name__ == "__main__":
    main()

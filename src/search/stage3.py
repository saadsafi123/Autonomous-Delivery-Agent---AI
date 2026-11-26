"""Stage-3 experiments.  `python -m src.search.stage3`

  1. heuristic checks      exhaustive admissibility + consistency on the whole reachable state graph
  2. heuristic comparison  A* with our heuristic vs two baselines (and UCS), all three twists + fuel
  3. weighted A*           inadmissible-but-faster variant over real, seeded scenarios
  4. IDS vs A* under a memory budget (reduced problems)

All tables and figures carry the group stamp (report/tables, report/figures).
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from src import config as C
from src.heuristics import OwnHeuristic, baseline_farthest, baseline_nearest
from src.search.astar import astar
from src.search.bfs import bfs
from src.search.common import measure
from src.search.ids import ids
from src.search.problem import DeliveryProblem, reduced_problem
from src.search.state_graph import check_heuristic, cross_check_ucs, exact_cost_to_go, explore
from src.search.ucs import ucs
from src.twists.graph import component

ROOT = Path(__file__).resolve().parents[2]
WEIGHTS = (1.5, 2, 3, 5)
RANDOM_STOP_SEEDS = range(6)
MEMORY_DEPTHS = (4, 8, 12, 16, 20)
BUDGET_FACTOR = 4          # budget = 4 x (depth + 1): the b x depth envelope of a 4-neighbour grid
OPTIMUM = 418


def memory_budget(depth):
    return BUDGET_FACTOR * (depth + 1)


# ------------------------------------------------------------------ 1. exhaustive checks
def heuristic_checks(problem=None, n_cross=24):
    problem = problem or DeliveryProblem.from_config()
    graph = explore(problem)
    hstar = exact_cost_to_go(graph)
    heuristics = {"own (nearest+MST+farthest)": OwnHeuristic(problem),
                  "own + refuel term": OwnHeuristic(problem, refuel=True),
                  "baseline 1: 5 x Manhattan to nearest stop": baseline_nearest(problem),
                  "baseline 2: 5 x Manhattan to farthest stop": baseline_farthest(problem)}
    rows = []
    for name, h in heuristics.items():
        rep = check_heuristic(graph, h, hstar)
        rep["heuristic"] = name
        rows.append(rep)
    # trust check: forward UCS from a sample of states (some near stations, some low on fuel)
    rng = C.derived_rng("stage3:xcheck")
    fuel_twist = problem.stack.get("fuel_limit_with_charging_stations")
    stations = fuel_twist.stations if fuel_twist else frozenset()
    near = [i for i, s in enumerate(graph.states) if hstar[i] < float("inf") and 0 < hstar[i] <= 200
            and any(abs(s[0][0] - a) + abs(s[0][1] - b) <= 2 for a, b in stations)]
    low = [i for i, s in enumerate(graph.states) if hstar[i] < float("inf") and 0 < hstar[i] <= 200
           and s[2] is not None and s[2] < 20]
    anyi = [i for i in range(len(graph.states)) if 0 < hstar[i] <= 200]
    pick = []
    for pool, n in ((anyi, n_cross // 2), (near, n_cross // 4), (low, n_cross // 4)):
        if pool:
            pick += [pool[int(j)] for j in rng.choice(len(pool), min(n, len(pool)), replace=False)]
    bad = cross_check_ucs(problem, graph, hstar, pick)
    return pd.DataFrame(rows), {"cross_checked": len(pick), "cross_check_disagreements": len(bad),
                                "unfinishable_states": rows[0]["states_no_completion"]}


# ------------------------------------------------------------------ 2. comparison
def heuristic_comparison(problem=None):
    problem = problem or DeliveryProblem.from_config()
    caps = {"max_nodes": 300_000, "max_seconds": 60.0}
    variants = [("UCS (h = 0)", None),
                ("baseline 1: 5 x Manhattan, nearest stop", baseline_nearest(problem)),
                ("baseline 2: 5 x Manhattan, farthest stop", baseline_farthest(problem)),
                ("own: nearest + MST + farthest", OwnHeuristic(problem)),
                ("own + refuel term", OwnHeuristic(problem, refuel=True))]
    rows = []
    for name, h in variants:
        pre = h.precompute_seconds if isinstance(h, OwnHeuristic) else 0.0
        r = measure(ucs, problem, **caps) if h is None else measure(astar, problem, h, **caps)
        rows.append({"heuristic": name, "precompute_s": pre, "h_at_start": 0 if h is None else h(problem.initial_state()),
                     "status": r.status, "cost": r.cost, "moves": r.moves, "expanded": r.expanded,
                     "generated": r.generated, "search_s": r.runtime, "peak_mem_kb": r.peak_memory_kb,
                     "peak_stored": r.peak_stored})
    ablation = []
    for label, flags in (("nearest + MST + farthest (main)", {}), ("without farthest", {"farthest": False}),
                         ("without MST", {"mst": False}), ("without nearest", {"nearest": False}),
                         ("nearest only", {"mst": False, "farthest": False}),
                         ("MST only", {"nearest": False, "farthest": False}),
                         ("farthest only", {"nearest": False, "mst": False}),
                         ("main + refuel", {"refuel": True})):
        h = OwnHeuristic(problem, **flags)
        r = astar(problem, h, **caps)
        ablation.append({"variant": label, "h_at_start": h(problem.initial_state()), "cost": r.cost,
                         "expanded": r.expanded, "search_s": r.runtime})
    return pd.DataFrame(rows), pd.DataFrame(ablation)


# ------------------------------------------------------------------ 3. weighted A*
def scenario_configs():
    """Real scenarios, all deterministic: vary the fragile stop and multiplier, the fuel capacity, and
    pick random stop sets with derived seeds. Fuel stays on; the stations are re-derived each time."""
    base = C.DEFAULT
    comp = sorted(component(C.INSTANCE.grid, base.start))
    out = []
    for fs in base.stops:
        for mult in (2, 3, 5):
            tag = " (default)" if (fs == base.fragile_stop and mult == base.fragile_multiplier) else ""
            out.append((f"fragile stop {fs}, x{mult}{tag}", base.with_(fragile_stop=fs, fragile_multiplier=mult)))
    for cap in (120, 200):
        out.append((f"fuel capacity {cap}", base.with_(fuel_capacity=cap)))
    for i in RANDOM_STOP_SEEDS:
        rng = C.derived_rng(f"scenario:{i}")
        stops = tuple(comp[int(j)] for j in rng.choice(len(comp), 3, replace=False))
        out.append((f"random stops seed {i}: {stops}", base.with_(stops=stops, fragile_stop=(0, 0))))
    return out


def weighted_experiment(weights=WEIGHTS, scenarios=None):
    rows, skipped = [], []
    for name, cfg in (scenarios or scenario_configs()):
        try:
            problem = DeliveryProblem.from_config(cfg)
        except RuntimeError as e:                     # e.g. the fuel twist could not bind for this scenario
            skipped.append((name, str(e)[:80]))
            continue
        h = OwnHeuristic(problem)
        opt = astar(problem, h)
        for w in weights:
            r = astar(problem, h, weight=w)
            rows.append({"scenario": name, "weight": w, "optimal_cost": opt.cost, "cost": r.cost,
                         "gap_pct": 100 * (r.cost - opt.cost) / opt.cost,
                         "optimal_expanded": opt.expanded, "expanded": r.expanded,
                         "nodes_saved_pct": 100 * (opt.expanded - r.expanded) / opt.expanded,
                         "optimal_s": opt.runtime, "time_s": r.runtime})
    return pd.DataFrame(rows), skipped


# ------------------------------------------------------------------ 4. IDS vs A* under a memory budget
def memory_experiment(depths=MEMORY_DEPTHS):
    rows = []
    for n_stops in (1, 2):
        for k in depths:
            q = reduced_problem(n_moves=k, n_stops=n_stops)
            d = bfs(q).moves                              # fewest moves = the depth IDS has to reach
            budget = memory_budget(d)
            own, far = OwnHeuristic(q), baseline_farthest(q)
            algos = (("IDS", lambda **kw: ids(q, **kw)),
                     ("A* (own h)", lambda **kw: astar(q, own, **kw)),
                     ("A* (baseline 2)", lambda **kw: astar(q, far, **kw)),
                     ("UCS", lambda **kw: ucs(q, **kw)),
                     ("BFS", lambda **kw: bfs(q, **kw)))
            for name, run in algos:
                free = measure(lambda _p, **kw: run(**kw), q)          # unlimited: what it NEEDS
                capped = run(max_stored=budget)                        # with the budget
                rows.append({"stops": n_stops, "depth": d, "budget": budget, "algorithm": name,
                             "status_with_budget": capped.status, "stored_needed": free.peak_stored,
                             "within_budget": free.peak_stored <= budget, "cost": free.cost, "moves": free.moves,
                             "expanded": free.expanded, "time_s": free.runtime, "peak_mem_kb": free.peak_memory_kb})
    return pd.DataFrame(rows)


# ------------------------------------------------------------------ output
def _tbl(frame, cols, fmt):
    head = "| " + " | ".join(cols) + " |\n|" + "---|" * len(cols) + "\n"
    body = "".join("| " + " | ".join(fmt.get(c, str)(row[c]) for c in cols) + " |\n" for _, row in frame.iterrows())
    return head + body


def _num(spec):
    return lambda v: "-" if v is None or pd.isna(v) else format(v, spec)


def save_tables(checks, xinfo, comp, ablation, weighted, skipped, memory, out=None):
    out = Path(out) if out else ROOT / "report"
    (out / "tables").mkdir(parents=True, exist_ok=True)
    s = C.stamp()
    for name, frame in (("stage3_checks", checks), ("stage3_heuristics", comp), ("stage3_ablation_preview", ablation),
                        ("stage3_weighted", weighted), ("stage3_memory", memory)):
        with open(out / "tables" / f"{name}.csv", "w", encoding="utf8", newline="") as f:
            f.write(f"# {s}\n")
            frame.to_csv(f, index=False, float_format="%.4f")
    L = [f"**{s}**", "", f"Instance {C.INSTANCE.instance_id}, all three twists on, fuel on, true optimum {OPTIMUM}.", "",
         "## 1. Exhaustive admissibility and consistency (every reachable state, every edge)", ""]
    L.append(_tbl(checks, ["heuristic", "states", "edges", "admissibility_violations", "consistency_violations",
                           "max_consistency_violation", "h_start", "hstar_start", "mean_h_over_hstar"],
                  {"states": _num(","), "edges": _num(","), "mean_h_over_hstar": _num(".3f"),
                   "max_consistency_violation": _num(".2f")}))
    L += ["", f"States from which no delivery can be completed (not pruned by the stranded test): "
              f"{xinfo['unfinishable_states']:,}; they have h* = infinity and are skipped in the admissibility count. "
              f"Cross-check: {xinfo['cross_checked']} sampled states re-solved with a forward UCS, "
              f"{xinfo['cross_check_disagreements']} disagreements with the backward table.", "",
          "## 2. A* with each heuristic", ""]
    L.append(_tbl(comp, ["heuristic", "precompute_s", "h_at_start", "status", "cost", "moves", "expanded", "generated",
                         "search_s", "peak_mem_kb", "peak_stored"],
                  {"precompute_s": _num(".3f"), "search_s": _num(".2f"), "peak_mem_kb": _num(",.0f"),
                   "expanded": _num(","), "generated": _num(","), "peak_stored": _num(","), "cost": _num("g")}))
    L += ["", "Preview of the Stage 7 ablation (same A*, components switched off):", ""]
    L.append(_tbl(ablation, ["variant", "h_at_start", "cost", "expanded", "search_s"],
                  {"search_s": _num(".2f"), "expanded": _num(",")}))
    L += ["", "## 3. Weighted A* (f = g + w h) on real seeded scenarios", ""]
    L.append(_tbl(weighted, ["scenario", "weight", "optimal_cost", "cost", "gap_pct", "optimal_expanded", "expanded",
                             "nodes_saved_pct"],
                  {"gap_pct": _num("+.1f"), "nodes_saved_pct": _num(".0f"), "optimal_expanded": _num(","),
                   "expanded": _num(","), "weight": _num("g")}))
    if skipped:
        L += ["", "Skipped scenarios: " + "; ".join(f"{n} ({why})" for n, why in skipped)]
    L += ["", f"## 4. IDS vs A* under a memory budget of {BUDGET_FACTOR} x (depth + 1) stored nodes", "",
          "`stored_needed` = most nodes the algorithm holds at once when unrestricted; `status_with_budget` is the result "
          "when the budget is enforced (memory_limit = would not fit).", ""]
    L.append(_tbl(memory, ["stops", "depth", "budget", "algorithm", "status_with_budget", "stored_needed", "cost", "moves",
                           "expanded", "time_s"],
                  {"expanded": _num(","), "time_s": _num(".3f"), "cost": _num("g"), "moves": _num(".0f")}))
    (out / "tables" / "stage3_comparison.md").write_text("\n".join(L) + "\n", encoding="utf8")
    return out


def save_figures(comp, weighted, memory, out=None):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    out = Path(out) if out else ROOT / "report"
    (out / "figures").mkdir(parents=True, exist_ok=True)
    s = C.stamp()
    blue, orange, green, pink, grey = "#0072B2", "#D55E00", "#009E73", "#CC79A7", "#999999"

    # ---- heuristic comparison
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(12, 4.2))
    names = [n.replace("baseline", "base").replace(": ", ":\n") for n in comp["heuristic"]]
    colors = [grey, blue, blue, orange, pink][:len(comp)]
    a1.barh(names, comp["expanded"], color=colors)
    a1.set_xscale("log")
    a1.invert_yaxis()
    a1.set_xlabel("nodes expanded (log), every run returns cost 418")
    a1.set_title("Work done by A*", fontsize=10)
    for i, v in enumerate(comp["expanded"]):
        a1.text(v, i, f" {v:,}", va="center", fontsize=8)
    a1.set_xlim(right=comp["expanded"].max() * 12)
    a2.barh(names, comp["search_s"], color=colors)
    a2.barh(names, comp["precompute_s"], left=comp["search_s"], color="#E69F00", label="heuristic precompute")
    a2.invert_yaxis()
    a2.set_xlabel("seconds (search + precompute)")
    a2.set_title("Time (search, then one-off precompute)", fontsize=10)
    a2.legend(loc="lower right", fontsize=8)
    fig.suptitle(f"Instance {C.INSTANCE.instance_id}: A* heuristics, all three twists + fuel", fontsize=11)
    fig.text(0.5, 0.01, s, ha="center", fontsize=8)
    fig.tight_layout(rect=(0, 0.04, 1, 0.94))
    fig.savefig(out / "figures" / "stage3_heuristics.png", dpi=150)
    plt.close(fig)

    # ---- weighted A*
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(12, 4.6))
    palette = {1.5: blue, 2: green, 3: orange, 5: pink}
    for w, g in weighted.groupby("weight"):
        a1.scatter(g["nodes_saved_pct"], g["gap_pct"], s=36, color=palette.get(w, grey), label=f"w = {w:g}",
                   alpha=0.8, edgecolor="white", linewidth=0.5)
    a1.axhline(0, color="black", lw=0.8)
    a1.set_xlabel("nodes saved vs optimal A* (%)")
    a1.set_ylabel("cost gap vs optimal (%)")
    a1.set_title("Each dot = one scenario at one weight", fontsize=10)
    a1.legend(fontsize=8)
    a1.grid(alpha=0.3)
    agg = weighted.groupby("weight").apply(lambda g: pd.Series({"worse": (g["gap_pct"] > 1e-9).mean() * 100,
                                                                "mean_gap": g["gap_pct"].mean()}), include_groups=False)
    xs = range(len(agg))
    a2.bar(xs, agg["worse"], color=[palette.get(w, grey) for w in agg.index])
    a2.set_xticks(list(xs))
    a2.set_xticklabels([f"w = {w:g}" for w in agg.index])
    a2.set_ylabel("scenarios with a worse plan (%)")
    a2.set_title("How often the faster variant returns a worse plan", fontsize=10)
    for x, (w, r) in zip(xs, agg.iterrows()):
        a2.text(x, r["worse"], f"{r['worse']:.0f}%\nmean gap {r['mean_gap']:.1f}%", ha="center", va="bottom", fontsize=8)
    a2.set_ylim(0, max(agg["worse"].max() * 1.35, 10))
    fig.suptitle(f"Weighted A* (own heuristic, w > 1): faster, sometimes worse  ({weighted['scenario'].nunique()} scenarios)",
                 fontsize=11)
    fig.text(0.5, 0.01, s, ha="center", fontsize=8)
    fig.tight_layout(rect=(0, 0.04, 1, 0.94))
    fig.savefig(out / "figures" / "stage3_weighted.png", dpi=150)
    plt.close(fig)

    # ---- memory budget
    fig, axes = plt.subplots(1, 3, figsize=(15, 4.6))
    styles = {"IDS": (orange, "o"), "A* (own h)": (blue, "s"), "A* (baseline 2)": (pink, "D"), "UCS": (green, "^"), "BFS": (grey, "v")}
    for ax, n in zip(axes[:2], (1, 2)):
        g = memory[memory["stops"] == n]
        for name, (colr, mk) in styles.items():
            h = g[g["algorithm"] == name]
            ax.plot(h["depth"], h["stored_needed"], marker=mk, color=colr, label=name)
        b = g[g["algorithm"] == "IDS"]
        ax.plot(b["depth"], b["budget"], color="black", ls="--", label=f"budget {BUDGET_FACTOR} x (depth+1)")
        ax.set_yscale("log")
        ax.set_xlabel("solution depth (moves)")
        ax.set_ylabel("nodes held in memory at once")
        ax.set_title(f"{n} stop{'s' if n > 1 else ''}: memory an algorithm needs", fontsize=10)
        ax.grid(alpha=0.3, which="both")
        ax.legend(fontsize=7)
    ax = axes[2]
    for n, ls in ((1, "-"), (2, ":")):
        g = memory[memory["stops"] == n]
        for name in ("IDS", "A* (own h)"):
            h = g[g["algorithm"] == name]
            ax.plot(h["depth"], h["expanded"], ls=ls, marker=styles[name][1], color=styles[name][0],
                    label=f"{name}, {n} stop{'s' if n > 1 else ''}")
    ax.set_yscale("log")
    ax.set_xlabel("solution depth (moves)")
    ax.set_ylabel("nodes expanded")
    ax.set_title("What IDS pays in time", fontsize=10)
    ax.grid(alpha=0.3, which="both")
    ax.legend(fontsize=7)
    fig.suptitle("IDS (current-path check) vs A* and others, reduced problems, fuel rule off", fontsize=11)
    fig.text(0.5, 0.01, s, ha="center", fontsize=8)
    fig.tight_layout(rect=(0, 0.04, 1, 0.94))
    fig.savefig(out / "figures" / "stage3_memory.png", dpi=150)
    plt.close(fig)
    return out


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true", help="fewer weighted scenarios and memory depths; writes to report/quick/")
    a = ap.parse_args(argv)
    q = a.quick
    out = ROOT / "report" / "quick" if q else None
    print(C.stamp())
    checks, xinfo = heuristic_checks(n_cross=4 if q else 24)
    print(checks.drop(columns=["heuristic"]).to_string(float_format=lambda x: f"{x:.3f}"), xinfo)
    comp, ablation = heuristic_comparison()
    print(comp.to_string(float_format=lambda x: f"{x:.3f}"))
    print(ablation.to_string(float_format=lambda x: f"{x:.3f}"))
    weighted, skipped = weighted_experiment(WEIGHTS, scenario_configs()[:4] if q else None)
    print(weighted.to_string(float_format=lambda x: f"{x:.2f}"), skipped)
    memory = memory_experiment((4, 8) if q else MEMORY_DEPTHS)
    print(memory.to_string(float_format=lambda x: f"{x:.3f}"))
    print("saved", save_tables(checks, xinfo, comp, ablation, weighted, skipped, memory, out), save_figures(comp, weighted, memory, out))
    print(C.stamp())


if __name__ == "__main__":
    main()

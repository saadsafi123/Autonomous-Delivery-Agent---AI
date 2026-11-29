"""Part B over 30+ scenarios: UCS, A* (own h, own h + refuel term, baseline 1, baseline 2), Greedy, weighted A* (w = 1.5).
`python -m experiments.partb [--quick] [-n N]`

Per scenario and algorithm: nodes expanded, runtime, peak memory, cost, and the cost gap to the optimum (the cost of A* with our
admissible heuristic; UCS agrees where it finishes). Same caps for every algorithm; a run that hits a cap is "did not finish within cap"
(DNF): it is counted, and left out of the means (a DNF has no cost and its node count is only the cap).
Runtime of the own heuristic variants INCLUDES building its distance tables (precompute); the search-only time is in the CSV.
Peak memory = tracemalloc peak of a repeat run of the search (heuristic tables excluded); the repeat is skipped when the first run took
more than MEM_PASS_MAX_SECONDS (tracemalloc is ~4x slower), so `mem_n` says over how many runs it is averaged.
"""
from __future__ import annotations

import argparse
import time
import tracemalloc

import pandas as pd

from experiments.common import fmt_ci, md_table, out_dir, plt, save_fig, save_table
from experiments.scenarios import make_scenarios, summary_frame
from src import config as C
from src.heuristics import OwnHeuristic, baseline_farthest, baseline_nearest
from src.search.astar import astar
from src.search.greedy import greedy
from src.search.problem import DeliveryProblem
from src.search.ucs import ucs

CAPS_FULL = {"max_nodes": 150_000, "max_seconds": 25.0}
CAPS_QUICK = {"max_nodes": 40_000, "max_seconds": 8.0}
MEM_PASS_MAX_SECONDS = 6.0
ALGOS = ["UCS", "A* own h", "A* own h + refuel", "A* baseline 1", "A* baseline 2", "Greedy (own h)", "Weighted A* w=1.5 (own h)"]
ADMISSIBLE = ("UCS", "A* own h", "A* own h + refuel", "A* baseline 1", "A* baseline 2")


def timed_run(algo, problem, *args, caps, **kw):
    """Run once for time; repeat under tracemalloc for memory only if the first run was quick enough."""
    r = algo(problem, *args, **caps, **kw)
    if r.runtime <= MEM_PASS_MAX_SECONDS and r.status == "solved":
        tracemalloc.start()
        try:
            algo(problem, *args, **caps, **kw)
            r.peak_memory_kb = tracemalloc.get_traced_memory()[1] / 1024
        finally:
            tracemalloc.stop()
    return r


def run_scenario(s, caps):
    problem = DeliveryProblem.from_config(s.cfg)
    own, ownr = OwnHeuristic(problem), OwnHeuristic(problem, refuel=True)
    jobs = [("UCS", ucs, (), 0.0, {}),
            ("A* own h", astar, (own,), own.precompute_seconds, {}),
            ("A* own h + refuel", astar, (ownr,), ownr.precompute_seconds, {}),
            ("A* baseline 1", astar, (baseline_nearest(problem),), 0.0, {}),
            ("A* baseline 2", astar, (baseline_farthest(problem),), 0.0, {}),
            ("Greedy (own h)", greedy, (own,), own.precompute_seconds, {}),
            ("Weighted A* w=1.5 (own h)", astar, (own,), own.precompute_seconds, {"weight": 1.5})]
    rows = []
    for name, algo, args, pre, kw in jobs:
        r = timed_run(algo, problem, *args, caps=caps, **kw)
        rows.append({"scenario": s.index, "stops": s.n_stops, "algorithm": name, "status": r.status, "cost": r.cost,
                     "expanded": r.expanded, "search_s": r.runtime, "precompute_s": pre, "runtime_s": r.runtime + pre,
                     "peak_mem_kb": r.peak_memory_kb, "peak_stored": r.peak_stored})
    # optimum = the cost every ADMISSIBLE algorithm that finished agrees on (UCS, A* with own h / + refuel, baselines 1 and 2)
    adm = [x["cost"] for x in rows if x["algorithm"] in ADMISSIBLE and x["status"] == "solved"]
    if len(set(adm)) > 1:
        print(f"  WARNING scenario {s.index}: admissible algorithms disagree on the cost {sorted(set(adm))}", flush=True)
    opt = min(adm) if adm else None
    for x in rows:
        x["optimum"] = opt
        x["gap_pct"] = (100 * (x["cost"] - opt) / opt) if (x["cost"] is not None and opt is not None) else None
    return rows


def aggregate(df):
    rows = []
    for a in ALGOS:
        d = df[df.algorithm == a]
        ok = d[d.status == "solved"]
        gap = ok.gap_pct.dropna()
        mem = ok.peak_mem_kb.dropna()
        rows.append({"algorithm": a, "scenarios": len(d), "finished": len(ok), "DNF (cap)": len(d) - len(ok),
                     "expanded": fmt_ci(ok.expanded, ".0f"), "runtime_s": fmt_ci(ok.runtime_s, ".2f"),
                     "peak_mem_kb": fmt_ci(mem, ".0f"), "mem_n": len(mem),
                     "gap_pct": fmt_ci(gap, ".2f"), "worse_plans": int((gap > 1e-9).sum()), "max_gap_pct": f"{gap.max():.1f}" if len(gap) else "-"})
    return pd.DataFrame(rows)


def figure(df, out, title):
    p = plt()
    fig, axs = p.subplots(1, 3, figsize=(13, 4.2))
    import numpy as np
    for ax, col, lab, log in ((axs[0], "expanded", "nodes expanded (finished runs)", True),
                              (axs[1], "runtime_s", "runtime incl. precompute (s)", True),
                              (axs[2], "gap_pct", "cost gap to optimum (%)", False)):
        means, errs, names = [], [], []
        for a in ALGOS:
            v = df[(df.algorithm == a) & (df.status == "solved")][col].dropna().astype(float)
            if len(v) == 0:
                continue
            means.append(v.mean())
            errs.append(1.96 * v.std(ddof=1) / np.sqrt(len(v)) if len(v) > 1 else 0)
            names.append(a)
        y = np.arange(len(names))
        ax.barh(y, means, xerr=errs, color="#4c78a8", capsize=3)
        ax.set_yticks(y, names if ax is axs[0] else [""] * len(names), fontsize=7)
        if log:
            ax.set_xscale("log")
        ax.set_xlabel(lab, fontsize=8)
        ax.invert_yaxis()
    fig.suptitle(title, fontsize=9)
    save_fig(fig, out, "E_scenario_experiments.png")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("-n", type=int, default=None, help="number of scenarios (default 30; 4 with --quick)")
    a = ap.parse_args(argv)
    n = a.n or (4 if a.quick else 30)
    caps = CAPS_QUICK if a.quick else CAPS_FULL
    out = out_dir(a.quick)
    print(C.stamp())
    print(f"Part B scenario study: {n} scenarios, caps {caps}", flush=True)
    t0 = time.perf_counter()
    scs = make_scenarios(n)
    discards = sum(s.discarded for s in scs)
    print(f"scenarios built: {n}, candidates discarded {discards}  ({time.perf_counter() - t0:.0f} s)", flush=True)
    save_table(out, "E_scenarios", f"The {n} scenarios (scenario 0 = assigned instance; {discards} infeasible candidates discarded)", summary_frame(scs))
    rows = []
    for s in scs:
        rows += run_scenario(s, caps)
        print(f"  scenario {s.index:2d} ({s.n_stops} stops) done, {time.perf_counter() - t0:.0f} s", flush=True)
    df = pd.DataFrame(rows)
    save_table(out, "E_scenario_experiments_runs", "Part B: every run (scenario x algorithm)", df)
    agg = aggregate(df)
    note = (f"{n} scenarios, {discards} infeasible candidates discarded. Mean ± 95% CI (normal, 1.96 s/sqrt(n)) over runs that finished within the caps "
            f"({caps['max_nodes']} expansions / {caps['max_seconds']:g} s); a run that hit a cap is 'did not finish within cap' and is counted in DNF, "
            f"not averaged. Gap = (cost - optimum)/optimum, optimum = the cost all finished admissible algorithms (UCS and the four A* variants) agree on; a scenario where none finished has no gap.")
    save_table(out, "E_scenario_experiments", "Part B over scenarios: mean ± 95% CI", agg, note)
    figure(df, out, f"Part B: {n} scenarios, mean ± 95% CI (finished runs only)")
    print(md_table(agg))
    print(f"done in {time.perf_counter() - t0:.0f} s; tables/figures in {out}")
    print(C.stamp())


if __name__ == "__main__":
    main()

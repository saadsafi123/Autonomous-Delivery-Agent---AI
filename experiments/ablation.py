"""ABLATION of our heuristic (Part B / Part E).   `python -m experiments.ablation [--quick] [-n N]`

Variants of OwnHeuristic (src/heuristics.py), each run with A* on the same scenarios as experiments/partb.py:
  full               nearest leg + MST of the undelivered stops, max with the farthest leg, true-distance tables
  manhattan tables   the same formula but d(a, b) = 5 x Manhattan distance instead of the true one-way-aware shortest cost
  no nearest leg     MST + farthest only
  no MST             nearest + farthest only
  no farthest leg    nearest + MST only
  full + refuel term full + the refuel term
For every variant: nodes expanded, runtime (search + precompute) and cost, paired with `full` on the same scenario, DNF counts,
and ADMISSIBILITY:
  * exhaustive on scenario 0 (the assigned instance): h <= h* for every reachable state, and consistency on every edge;
  * on every scenario: h(s) <= (optimal cost - g(s)) for every state s on the optimal path (a necessary condition), and whether A*
    returned a worse plan than `full` (the witness that a variant is NOT admissible).
Reasoning (docs/heuristic.md): every term is a lower bound on the remaining cost and a max of lower bounds is a lower bound, so every
variant that only DROPS a term or replaces a true distance by a smaller one (Manhattan x min cost) stays admissible; the experiment checks it.
"""
from __future__ import annotations

import argparse
import time

import numpy as np
import pandas as pd

from experiments.common import fmt_ci, md_table, out_dir, plt, save_fig, save_table
from experiments.partb import CAPS_FULL, CAPS_QUICK, timed_run
from experiments.scenarios import make_scenarios
from src import config as C
from src.heuristics import OwnHeuristic
from src.search.astar import astar
from src.search.placeholder import MIN_TERRAIN_COST, manhattan
from src.search.problem import DeliveryProblem
from src.search.state_graph import check_heuristic, exact_cost_to_go, explore


class ManhattanOwn(OwnHeuristic):
    """Same formula as OwnHeuristic but every distance is 5 x Manhattan (no distance tables)."""

    def d(self, a, b):
        return MIN_TERRAIN_COST * manhattan(a, b)

    def __init__(self, problem, **kw):
        super().__init__(problem, **kw)
        t0 = time.perf_counter()
        self._mst = [self._tour_term(U) for U in self._undelivered]       # only this part is real work for this variant
        self.precompute_seconds = time.perf_counter() - t0
        self.to = {}                                                      # the true tables are not used


VARIANTS = {
    "full": lambda p: OwnHeuristic(p),
    "manhattan tables": lambda p: ManhattanOwn(p),
    "no nearest leg": lambda p: OwnHeuristic(p, nearest=False),
    "no MST": lambda p: OwnHeuristic(p, mst=False),
    "no farthest leg": lambda p: OwnHeuristic(p, farthest=False),
    "full + refuel term": lambda p: OwnHeuristic(p, refuel=True),
}


def path_states(problem, path):
    """[(state, g)] along `path`, re-walked through the twist rules."""
    state, g = problem.initial_state(), 0
    out = [(state, 0)]
    for cell in path[1:]:
        for nxt, c in problem.successors(state):
            if nxt[0] == tuple(cell):
                state, g = nxt, g + c
                break
        else:
            raise ValueError("path step not reproducible")
        out.append((state, g))
    return out


def on_path_violations(problem, h, path, optimum):
    return sum(h(st) > optimum - g + 1e-9 for st, g in path_states(problem, path))


def run_scenario(s, caps):
    problem = DeliveryProblem.from_config(s.cfg)
    heur = {k: f(problem) for k, f in VARIANTS.items()}
    res = {k: timed_run(astar, problem, h, caps=caps) for k, h in heur.items()}
    full = res["full"]
    rows = []
    for k, r in res.items():
        viol = on_path_violations(problem, heur[k], full.path, full.cost) if full.solved else None
        pre = heur[k].precompute_seconds
        rows.append({"scenario": s.index, "stops": s.n_stops, "variant": k, "status": r.status, "cost": r.cost, "optimum": full.cost,
                     "expanded": r.expanded, "runtime_s": r.runtime + pre, "search_s": r.runtime, "precompute_s": pre,
                     "peak_mem_kb": r.peak_memory_kb, "on_path_violations": viol})
    return rows


def exhaustive_default():
    """h <= h* on every reachable state and consistency on every edge, assigned instance, every variant."""
    problem = DeliveryProblem.from_config(C.DEFAULT)
    graph = explore(problem)
    hstar = exact_cost_to_go(graph)
    rows = []
    for k, f in VARIANTS.items():
        rep = check_heuristic(graph, f(problem), hstar)
        rows.append({"variant": k, "states": rep["states"], "admissibility_violations": rep["admissibility_violations"],
                     "max_admissibility_violation": rep["max_admissibility_violation"],
                     "consistency_violations": rep["consistency_violations"], "h_start": rep["h_start"], "hstar_start": rep["hstar_start"],
                     "mean_h_over_hstar": rep["mean_h_over_hstar"]})
    return pd.DataFrame(rows)


def aggregate(df, exhaustive):
    rows = []
    base = df[df.variant == "full"].set_index("scenario")
    base_ok = base[base.status == "solved"].index
    for k in VARIANTS:
        d = df[df.variant == k].set_index("scenario")
        ok = d[d.status == "solved"]
        both = ok.index.intersection(base_ok)
        ratio_n = (ok.loc[both, "expanded"] / base.loc[both, "expanded"]).astype(float)
        ratio_t = (ok.loc[both, "runtime_s"] / base.loc[both, "runtime_s"]).astype(float)
        worse = int(((ok.loc[both, "cost"] - base.loc[both, "cost"]) > 1e-9).sum())
        viol_sc = int((d.on_path_violations.fillna(0) > 0).sum())
        ex = exhaustive[exhaustive.variant == k].iloc[0]
        rows.append({"variant": k, "finished": f"{len(ok)}/{len(d)}", "expanded": fmt_ci(ok.expanded, ".0f"),
                     "expanded vs full (x)": fmt_ci(ratio_n, ".2f"), "runtime_s": fmt_ci(ok.runtime_s, ".2f"),
                     "runtime vs full (x)": fmt_ci(ratio_t, ".2f"), "worse plans": worse,
                     "scenarios with on-path violation": viol_sc,
                     "violations (exhaustive, scen. 0)": int(ex.admissibility_violations),
                     "consistency violations (scen. 0)": int(ex.consistency_violations),
                     "admissible?": "yes" if worse == 0 and viol_sc == 0 and ex.admissibility_violations == 0 else "NO"})
    return pd.DataFrame(rows)


def figure(df, out, n):
    p = plt()
    fig, axs = p.subplots(1, 2, figsize=(10, 4))
    base = df[(df.variant == "full") & (df.status == "solved")].set_index("scenario")
    names = list(VARIANTS)
    for ax, col, lab in ((axs[0], "expanded", "nodes expanded / nodes of full (x, log)"),
                         (axs[1], "runtime_s", "runtime / runtime of full (x, log)")):
        means, errs = [], []
        for k in names:
            d = df[(df.variant == k) & (df.status == "solved")].set_index("scenario")
            both = d.index.intersection(base.index)
            r = (d.loc[both, col] / base.loc[both, col]).astype(float)
            means.append(r.mean())
            errs.append(1.96 * r.std(ddof=1) / np.sqrt(len(r)) if len(r) > 1 else 0)
        y = np.arange(len(names))
        ax.barh(y, means, xerr=errs, color="#4c78a8", capsize=3)
        ax.axvline(1, color="k", lw=0.8)
        ax.set_yticks(y, names if ax is axs[0] else [""] * len(names), fontsize=8)
        ax.set_xscale("log")
        ax.set_xlabel(lab, fontsize=8)
        ax.invert_yaxis()
    fig.suptitle(f"Ablation of our heuristic over {n} scenarios (mean ± 95% CI, paired with full)", fontsize=9)
    save_fig(fig, out, "stage7_ablation.png")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("-n", type=int, default=None)
    a = ap.parse_args(argv)
    n = a.n or (4 if a.quick else 30)
    caps = CAPS_QUICK if a.quick else CAPS_FULL
    out = out_dir(a.quick)
    print(C.stamp())
    print(f"Ablation: {n} scenarios, caps {caps}", flush=True)
    t0 = time.perf_counter()
    scs = make_scenarios(n)
    rows = []
    for s in scs:
        rows += run_scenario(s, caps)
        print(f"  scenario {s.index:2d} done, {time.perf_counter() - t0:.0f} s", flush=True)
    df = pd.DataFrame(rows)
    print("exhaustive admissibility / consistency on the assigned instance", flush=True)
    ex = exhaustive_default()
    save_table(out, "stage7_ablation_runs", "Ablation: every run (scenario x variant)", df)
    save_table(out, "stage7_ablation_exhaustive",
               "Ablation: exhaustive admissibility and consistency check on the assigned instance (all reachable states)", ex)
    agg = aggregate(df, ex)
    note = ("Mean ± 95% CI over scenarios where the variant finished within the caps; ratios are paired with full on the same scenario. "
            "'worse plans' = A* with this variant returned a costlier plan than full (witness of inadmissibility). "
            "'on-path violation' = h(s) > optimal cost-to-go on a state of the optimal path.")
    save_table(out, "stage7_ablation", f"Ablation of the heuristic over {n} scenarios", agg, note)
    figure(df, out, n)
    print(md_table(agg))
    print(f"done in {time.perf_counter() - t0:.0f} s; tables/figures in {out}")
    print(C.stamp())


if __name__ == "__main__":
    main()

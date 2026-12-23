"""Task 1 experiments (stamped): the rival game on the project's fleet drives.

    python -m src.project.rival.experiments [--quick]

One GAME = one seeded drive (depot, station or parcel -> parcel, slip-free plan of at least MIN_PLAN) with the blocker starting on the planned
route. Its result is paired with the same drive and slip seed WITHOUT the rival (the OEL's paired outcome):
    win  cost <= 1.25 x the no-rival cost      draw  <= 2.0 x      loss  above that (or not arrived)
Tables   T1_node_counts, T1_weight_tuning, T1_games, T1_why_losses, T1_replanning     Figures  T1_node_counts.png, T1_games.png
"""
from __future__ import annotations

import argparse
import itertools
import os
import time
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd
from scipy import stats

from src import config as C
from src.project import api, parcels
from src.project.output import banner, fmt_ci, fmt_rate, out_dir, plt, save_fig, save_table
from src.project.rival.drive import HELP_TIME, play_drive

MIN_PLAN = 100
GRID = {"w_rival": (0.0, 1.0, 3.0, 6.0), "w_fuel": (0.0, 0.5), "w_mobility": (0.0, 3.0)}      # w_heuristic = 1 fixes the scale, w_fragile = 1 (OEL)
SLIPS = (0.0, 0.05, 0.10, 0.20, 0.30)


def make_game(tag: str, g: int):
    """(start, goal, rival cell, cost model) of game g. A quarter of the drives carry a fragile parcel."""
    rng = C.derived_rng(f"project:rival:{tag}:{g}")
    pool, st = parcels.destination_pool(), sorted(api.city().stations)
    while True:
        a = st[int(rng.integers(len(st)))] if rng.random() < 0.5 else pool[int(rng.integers(len(pool)))]
        b = pool[int(rng.integers(len(pool)))]
        m = api.CostModel(fragile=bool(rng.random() < 0.25))
        lg = api.leg(a, b, None, m)
        if a != b and lg.ok and lg.burn >= MIN_PLAN:
            cells = lg.cells(a, b, m)
            return a, b, cells[int(rng.integers(4, len(cells) - 1))], m


def one_game(job):
    """job = (tag, g, kind, weights, slip). kind: none (no rival) | follow | game."""
    tag, g, kind, weights, slip = job
    a, b, rival, model = make_game(tag, g)
    cfg = C.DEFAULT.with_(**dict(weights))
    van, drv = play_drive(cfg, a, b, None if kind == "none" else rival, C.derived_rng(f"project:rival:slip:{tag}:{g}"),
                          use_game=kind == "game", model=model, slip=slip)
    return {"g": g, "kind": kind, "weights": weights, "slip": slip, "plan": api.leg(a, b, None, model).cost, "time_plan": api.leg(a, b, None, model).burn,
            "cost": van.cost, "clock": van.clock, "arrived": van.pos == van.target, "turns": van.turns, "slips": van.slips, "waits": van.waits,
            "replans": drv.replans, "plan_changes": drv.plan_changes, "helps": van.helps, "hits": van.interceptions, "nodes": drv.nodes}


def run_games(jobs, workers=None):
    """All games in parallel processes (each game is seeded, so the order does not matter)."""
    with ProcessPoolExecutor(workers or max(1, (os.cpu_count() or 2) - 1)) as ex:
        return pd.DataFrame(ex.map(one_game, jobs, chunksize=8))


def outcome(cost, base, arrived):
    return "loss" if not arrived or cost > 2.0 * base else "win" if cost <= 1.25 * base else "draw"


def tuning(n):
    """Grid search on TUNING drives. Objective = mean cost / no-rival cost (lower is better); the same games for every weight set.

    Choice (D-31): the drives cannot separate sets whose paired difference to the best one has a 95 % interval that includes 0. Among those we take
    the set that uses the MOST features, then the lowest objective: a weight of 0 switches a feature off, and we only want that if the data demand it."""
    sets = [tuple(zip(GRID, v)) for v in itertools.product(*GRID.values())]
    df = run_games([("tune", g, "none", (), None) for g in range(n)] + [("tune", g, "game", w, None) for w in sets for g in range(n)])
    base = df[df.kind == "none"].set_index("g").cost
    ratio = {w: (lambda d: d.cost / base[d.index])(df[(df.kind == "game") & (df.weights == w)].set_index("g").sort_index()) for w in sets}
    best = min(sets, key=lambda w: (ratio[w].mean(), sets.index(w)))
    rows = []
    for w in sets:
        d = df[(df.kind == "game") & (df.weights == w)].set_index("g").sort_index()
        res = [outcome(c, base[g], ok) for g, c, ok in zip(d.index, d.cost, d.arrived)]
        gap = (ratio[w] - ratio[best]).to_numpy()
        half = 0.0 if w == best else float(stats.t.ppf(0.975, n - 1) * gap.std(ddof=1) / np.sqrt(n))
        rows.append({**dict(w), "mean cost ratio": round(ratio[w].mean(), 4), "difference to best": "best" if w == best else f"{gap.mean():+.3f} ± {half:.3f}",
                     "features used": 2 + sum(v > 0 for _, v in w), "win": res.count("win"), "draw": res.count("draw"), "loss": res.count("loss"),
                     "waits per game": round(d.waits.mean(), 1), "_ok": gap.mean() - half <= 0})
    out = pd.DataFrame(rows)
    pick = out[out._ok].sort_values(["features used", "mean cost ratio"], ascending=[False, True], kind="stable").index[0]
    out["chosen"] = ["yes" if i == pick else "" for i in out.index]
    return out.drop(columns="_ok").sort_values(["mean cost ratio", "loss"], kind="stable").reset_index(drop=True)


def games(n, tuned):
    agents = [("follower (waits when blocked)", "follow", ()), ("Alpha-Beta, OEL weights", "game", ()), ("Alpha-Beta, tuned weights", "game", tuned)]
    df = run_games([("eval", g, "none", (), None) for g in range(n)] + [("eval", g, k, w, None) for _, k, w in agents for g in range(n)])
    base, rows, ratios = df[df.kind == "none"].set_index("g"), [], {}
    for name, k, w in agents:
        d = df[(df.kind == k) & (df.weights == w)].set_index("g").sort_index()
        d = d[~d.index.duplicated()]
        res = [outcome(c, base.cost[g], ok) for g, c, ok in zip(d.index, d.cost, d.arrived)]
        ratios[name] = d.cost / base.cost[d.index]
        rows.append({"agent": name, "games": n, **{r: fmt_rate(res.count(r), n) for r in ("win", "draw", "loss")}, "cost / no-rival cost": fmt_ci(list(ratios[name]), ".2f"),
                     "interceptions": fmt_ci(list(d.hits), ".1f"), "waits": fmt_ci(list(d.waits), ".1f"), "replans per game": fmt_ci(list(d.replans), ".1f"),
                     "games with a replan": fmt_rate(int((d.replans > 0).sum()), n)})
    f, g = ratios[agents[0][0]], ratios[agents[2][0]]
    diff = fmt_ci(list(g - f), ".2f")
    return pd.DataFrame(rows), f"Paired difference in cost ratio, tuned Alpha-Beta minus follower: {diff} (negative = the game search helps); better in {int((g < f).sum())}, worse in {int((g > f).sum())} of {n} games."


def why_losses(n, tuned):
    """Where the losses come from: the same evaluation drives with the tank and without the fuel twist (then dodging is free)."""
    rows = []
    for lab, extra in (("with the tank", ()), ("without the fuel twist", (("fuel_limit", False),))):
        df = run_games([("eval", g, k, (tuned if k == "game" else ()) + extra, None) for k in ("none", "follow", "game") for g in range(n)])
        base = df[df.kind == "none"].set_index("g").cost
        for k, name in (("follow", "follower"), ("game", "Alpha-Beta, tuned")):
            d = df[df.kind == k].set_index("g")
            res = pd.Series([outcome(c, base[g], ok) for g, c, ok in zip(d.index, d.cost, d.arrived)], index=d.index)
            lost = d[res == "loss"]
            rows.append({"city": lab, "driver": name, "games": n, "win": int((res == "win").sum()), "draw": int((res == "draw").sum()), "loss": len(lost),
                         "losses with roadside help": int((lost.helps > 0).sum()), "waiting cost per game": f"{(8 * d.waits).mean():.0f}",
                         "driving cost per game": f"{(d.cost - 8 * d.waits - HELP_TIME * d.helps).mean():.0f}", "cost / no-rival cost": fmt_ci(list(d.cost / base[d.index]), ".2f")})
    return pd.DataFrame(rows)


def replanning(n):
    """Slips only (no rival): how often the van must replan, and how much longer a drive takes than its plan."""
    df = run_games([("slip", g, "none", (), s) for s in SLIPS for g in range(n)])
    rows = []
    for s in SLIPS:
        d = df[df.slip == s]
        rows.append({"slip": s, "drives": n, "slips per drive": fmt_ci(list(d.slips), ".1f"), "drives with a replan": fmt_rate(int((d.replans > 0).sum()), n),
                     "replans that change the waypoints": f"{100 * d.plan_changes.sum() / max(1, d.replans.sum()):.0f}%", "roadside helps per drive": f"{d.helps.mean():.2f}",
                     "driving time / plan (total)": f"{d.clock.sum() / d.time_plan.sum():.2f}"})
    return pd.DataFrame(rows)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    a = ap.parse_args(argv)
    banner("Task 1: rival agent")
    out, t0 = out_dir(a.quick), time.perf_counter()
    from src.game.game_experiments import node_counts
    nd = node_counts(C.DEFAULT, 8 if a.quick else 24, depths=list(range(1, C.DEFAULT.rival_depth + 1)))
    nt = pd.DataFrame({"depth": nd.depth, "Minimax": nd.minimax, "Alpha-Beta": nd.ab_default, "Alpha-Beta + our ordering": nd.ab_own,
                       "saved %": nd.saved_default_pct.round(1), "saved % (our ordering)": nd.saved_own_pct.round(1), "same value": nd.same_value})
    save_table(out, "T1_node_counts", f"Nodes searched, summed over {int(nd.positions[0])} positions (depth in plies, rival depth {C.DEFAULT.rival_depth})", nt)
    print(nt.to_string(index=False), flush=True)
    tn = tuning(8 if a.quick else 40)
    save_table(out, "T1_weight_tuning", f"Evaluation weights on {8 if a.quick else 40} tuning drives (heuristic and fragile weights fixed at 1)", tn,
               "Chosen: of all sets that are statistically no worse than the best (95 % interval of the paired difference includes 0), the one that uses the most features.")
    chosen = tn[tn.chosen == "yes"].iloc[0]
    tuned = tuple((k, float(chosen[k])) for k in GRID)
    print(tn.to_string(index=False), "\nchosen:", tuned, flush=True)
    gt, note = games(16 if a.quick else 120, tuned)
    save_table(out, "T1_games", f"{C.INSTANCE.adversary} rival, slip {C.DEFAULT.slip_probability}: results with 95 % confidence intervals", gt, note)
    print(gt.to_string(index=False), "\n" + note, flush=True)
    wl = why_losses(16 if a.quick else 120, tuned)
    save_table(out, "T1_why_losses", "Where Alpha-Beta loses: the same drives with and without the fuel twist", wl)
    print(wl.to_string(index=False), flush=True)
    rp = replanning(20 if a.quick else 150)
    save_table(out, "T1_replanning", "How often slips force a new plan (no rival)", rp)
    print(rp.to_string(index=False))
    p = plt()
    fig, ax = p.subplots(figsize=(6.5, 3.6))
    for c in ("Minimax", "Alpha-Beta", "Alpha-Beta + our ordering"):
        ax.plot(nt.depth, nt[c], "-o", label=c)
    ax.set_yscale("log")
    ax.set_xticks(list(nt.depth))
    ax.set_xlabel("depth (plies)")
    ax.set_ylabel("nodes (log)")
    ax.legend(fontsize=8)
    ax.set_title("Nodes searched per depth", fontsize=10)
    save_fig(fig, out, "T1_node_counts.png")
    print(f"Task 1 done in {time.perf_counter() - t0:.0f} s -> {out}")
    print(C.stamp())


if __name__ == "__main__":
    main()

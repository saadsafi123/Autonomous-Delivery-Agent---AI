"""Part C diagnosis:  python -m src.game.diagnose [--quick] [--tag before|after]

For slip in {0, .05, .10, .20} x rival_max_stay in {0, 2} x capacity in {160, 240}: 30 seeded games and a loss-cause table.

Loss categories (fixed BEFORE looking at the data; each loss gets exactly one, checked in this order):
  fuel      stranded: the tank cannot reach any station or undelivered stop
  limit     the hard turn limit Config.max_turns was hit (reason "timeout")
  standoff  waiting turns >= STANDOFF_SHARE of all turns (the agent mostly stood still)
  budget    delivered or not, but cost went over B2 x optimum
  other     anything else (should be empty; kept so that a bug cannot hide)

It also audits the simulator: every step of every trace is replayed against the twist rules, so cost or fuel counted
twice (or not at all) on a slip, a wait or a refuel shows up as a mismatch. Traces of losing games go to report/traces/.
Every table, trace and console line carries the group stamp.
"""
from __future__ import annotations

import argparse
import csv
import time
from pathlib import Path

import pandas as pd

from src import config as C
from src.game.context import get_context
from src.game.game_experiments import _write, mean_ci, play, to_md, wilson
from src.sim import STANDOFF_SHARE, GameAgent, NaiveAgent, loss_cause

ROOT = Path(__file__).resolve().parents[2]
CATEGORIES = ("fuel", "limit", "standoff", "budget", "other")
GRID_SLIPS, GRID_STAYS, GRID_CAPS = (0.0, 0.05, 0.10, 0.20), (0, 2), (160, 240)


categorize = loss_cause      # one definition, in src/sim.py


def audit_trace(ctx, cfg, trace, slip):
    """Replay a trace (needs trace=True) and return the list of mismatches (empty = consistent).
    For every step: a wait adds exactly wait_cost and no fuel burn; any other step must be a legal move of the twist
    stack whose cost is added ONCE and whose terrain cost is burned ONCE (or the tank is refilled at a station)."""
    problems = []
    pos, mask, fuel = ctx.problem.initial_state()
    cost = 0.0
    for i, t in enumerate(trace):
        new_pos, outcome, new_cost, new_fuel = t[0], t[2], t[3], t[4]
        if outcome == "wait":
            exp_cost, exp_fuel, new_mask = cost + cfg.wait_cost, fuel, mask
            ok_cell = new_pos == pos
        else:
            moves = {m[0]: m for m in ctx.moves0(pos, mask)}
            ok_cell = new_pos in moves
            if not ok_cell:
                problems.append((i, "illegal move", pos, new_pos))
                break
            _, step, terr = moves[new_pos]
            exp_cost = cost + step
            exp_fuel = None if fuel is None else (ctx.capacity if new_pos in ctx.stations else fuel - terr)
            new_mask = mask | ctx.bit.get(new_pos, 0)
        if not ok_cell:
            problems.append((i, "wait moved", pos, new_pos))
        if abs(new_cost - exp_cost) > 1e-9:
            problems.append((i, f"cost {new_cost} != {exp_cost}", outcome))
        if new_fuel != exp_fuel:
            problems.append((i, f"fuel {new_fuel} != {exp_fuel}", outcome))
        pos, mask, fuel, cost = new_pos, new_mask, new_fuel, new_cost
    return problems


def diagnose_cell(cfg, n, tag="eval"):
    """30 games of one setting -> one row (counts per outcome and per loss category, plus audit numbers)."""
    ctx = get_context(cfg)
    res = _play_with_traces(cfg, n, tag)
    cats = [categorize(r) for r in res]
    outs = [r.outcome for r in res]
    mism = sum(len(audit_trace(ctx, cfg, r.trace, cfg.slip_probability)) for r in res)
    steps = sum(len(r.trace) for r in res)
    moves = sum(r.turns - r.waits for r in res)
    row = {"n": n, "win": outs.count("win"), "draw": outs.count("draw"), "loss": outs.count("loss"),
           **{c: cats.count(c) for c in CATEGORIES},
           "timeouts": sum(r.reason == "timeout" for r in res),
           "max_turns_used": max(r.turns for r in res), "max_turns": cfg.max_turns,
           "slip_rate_observed": sum(r.slips for r in res) / max(1, moves),
           "audit_steps": steps, "audit_mismatches": mism,
           "mean_cost": sum(r.cost for r in res) / n,
           "wait_cost_share": sum(r.waits * cfg.wait_cost for r in res) / max(1.0, sum(r.cost for r in res)),
           "mean_longest_wait_run": sum(_longest_wait_run(r.trace) for r in res) / n,
           "waits_total": sum(r.waits for r in res),
           "waits_rival_adjacent_share": sum(r.waits_rival_adjacent for r in res) / max(1, sum(r.waits for r in res)),
           "mean_turns": sum(r.turns for r in res) / n,
           "stall_commits_per_game": sum(r.standoffs for r in res) / n}
    return row, res


def _longest_wait_run(trace):
    best = cur = 0
    for t in trace:
        cur = cur + 1 if t[2] == "wait" else 0
        best = max(best, cur)
    return best


def _play_with_traces(cfg, n, tag, agent_cls=GameAgent):
    from src.sim import rival_start_for, run_episode
    return [run_episode(cfg, agent_cls, rival_start_for(cfg, f"{tag}:{g}"), None, f"{tag}:{g}", True, trace=True)
            for g in range(n)]


def diagnose_grid(cfg, n=30, slips=GRID_SLIPS, stays=GRID_STAYS, caps=GRID_CAPS):
    rows, kept = [], {}
    for cap in caps:
        for stay in stays:
            for slip in slips:
                c = cfg.with_(fuel_capacity=cap, rival_max_stay=stay, slip_probability=slip)
                t0 = time.perf_counter()
                row, res = diagnose_cell(c, n)
                rows.append({"capacity": cap, "rival_max_stay": stay, "slip": slip, **row,
                             "seconds": time.perf_counter() - t0})
                kept[(cap, stay, slip)] = res
                print(f"  cap {cap} stay {stay} slip {slip}: W{row['win']} D{row['draw']} L{row['loss']} "
                      + " ".join(f"{k}={row[k]}" for k in CATEGORIES) + f" audit_mismatch={row['audit_mismatches']}", flush=True)
    return pd.DataFrame(rows), kept


_TAG_TEXT = {"before": "before the fixes", "after": "after the fixes", "after_pass1": "after the first fix pass"}


def save_diagnosis(df, out, tag):
    cols = [("capacity", "tank"), ("rival_max_stay", "rival stay"), ("slip", "slip"), ("win", "win"), ("draw", "draw"),
            ("loss", "loss"), ("fuel", "fuel"), ("limit", "turn limit"), ("standoff", "standoff"), ("budget", "budget"),
            ("other", "other"), ("mean_cost", "mean cost"), ("wait_cost_share", "wait share of cost"),
            ("mean_longest_wait_run", "longest wait run"), ("waits_rival_adjacent_share", "waits next to rival"), ("slip_rate_observed", "slip rate"), ("audit_mismatches", "audit mismatches")]
    fmt = {"mean_cost": "{:.0f}", "wait_cost_share": "{:.2f}", "mean_longest_wait_run": "{:.1f}",
           "slip_rate_observed": "{:.3f}", "slip": "{:.2f}", "waits_rival_adjacent_share": "{:.2f}"}
    _write(out, f"C_diagnosis_{tag}_fixes", f"Loss causes, {int(df.n[0])} seeded games per cell ({_TAG_TEXT.get(tag, tag + " the fixes")}). "
           f"Counts of games. standoff = waits >= {int(STANDOFF_SHARE*100)}% of turns", df, to_md(df, cols, fmt))


def save_traces(kept, out, cfg, want=3, tag="before"):
    """Step-by-step traces of losing games (position, intended move, slip?, fuel, rival position, replans)."""
    d = out / "traces"
    d.mkdir(parents=True, exist_ok=True)
    ctx = get_context(cfg)
    picks = []
    for key, res in kept.items():
        for g, r in enumerate(res):
            if r.outcome == "loss" and not any(p[0] == key and p[1] == categorize(r) for p in picks):
                picks.append((key, categorize(r), g, r))
    index = []
    for key, cat, g, r in picks[:8]:
        cap, stay, slip = key
        name = f"C_failure_trace_{tag}_fixes_cap{cap}_stay{stay}_slip{slip:g}_game{g}_{cat}.csv"
        with open(d / name, "w", newline="", encoding="utf-8") as f:
            f.write(f"# {C.stamp()}\n# {tag} fixes; capacity {cap}, rival_max_stay {stay}, slip {slip}, game eval:{g}, "
                    f"outcome {r.outcome}/{r.reason}, cause {cat}, cost {r.cost}, delivered {r.delivered}\n")
            w = csv.writer(f)
            w.writerow(["turn", "pos", "intended", "result", "cost", "fuel", "rival_before_reply", "replans", "waypoint"])
            for i, t in enumerate(r.trace):
                w.writerow([i, t[0], t[5], t[2], t[3], t[4], t[1], t[6], t[7]])
        index.append((name, cap, stay, slip, g, cat, r.reason, r.cost, r.delivered))
    (d / f"C_failure_traces_{tag}_fixes.md").write_text(
        f"{C.stamp()}\n\nStep-by-step traces of losing games ({tag} the fixes). Columns: turn, cell after the move, intended cell, "
        "result (ok / slip / wait), cumulative cost, fuel, rival cell before its reply, replans so far, current waypoint.\n\n"
        + "\n".join(f"* `{n}`: tank {c}, stay {s}, slip {p:g}, game {g}, cause **{cat}**, {why}, cost {cost:.0f}, {dl} stops delivered"
                    for n, c, s, p, g, cat, why, cost, dl in index) + "\n", encoding="utf-8")
    return index


def pure_slip_baseline(cfg, n=30, slips=(0.05, 0.10, 0.20)):
    """The best any agent could do without fuel limits and without a rival: how many games fit B1 / B2 at all?"""
    from src.sim import run_episode
    c = cfg.with_(fuel_limit=False, fuel_reserve=0.0, b2_factor=1e6, max_turns=3000)
    ctx = get_context(c)
    rows = []
    for p in slips:
        res = [run_episode(c, GameAgent, None, p, f"eval:{g}", False) for g in range(n)]
        costs = sorted(r.cost for r in res if r.reason == "delivered")
        m, ci = mean_ci(costs)
        rows.append({"slip": p, "optimum": ctx.optimal_cost, "delivered": len(costs) / n, "median_cost": costs[len(costs) // 2],
                     "mean_cost": m, "within_B1": sum(x <= cfg.b1_factor * ctx.optimal_cost for x in costs) / n,
                     "within_B2": sum(x <= cfg.b2_factor * ctx.optimal_cost for x in costs) / n})
    return pd.DataFrame(rows)


def wait_cost_sensitivity(cfg, n=30, wait_costs=(8.0, 4.0, 0.0), slips=(0.0, 0.05), stay=2):
    """SENSITIVITY (declared before the data): how much of the stay-2 losses is the PRICE of waiting?
    Waiting is charged wait_cost per turn to the cost that B1/B2 are measured on; with wait_cost 0 time is free
    (turns are still limited by max_turns) and only the route cost counts."""
    rows = []
    for wc in wait_costs:
        for slip in slips:
            c = cfg.with_(wait_cost=wc, rival_max_stay=stay, slip_probability=slip)
            row, _ = diagnose_cell(c, n)
            rows.append({"wait_cost": wc, "slip": slip, **row})
            print(f"  wait_cost {wc} slip {slip}: W{row['win']} D{row['draw']} L{row['loss']} turns {row['mean_turns']:.0f} "
                  + " ".join(f"{k}={row[k]}" for k in CATEGORIES), flush=True)
    return pd.DataFrame(rows)


def before_after(out):
    """One table: the same 16 cells before the fixes, after the first fix pass, and after the final fixes."""
    import pandas as pd
    t = out / "tables"
    parts = {}
    for tag in ("before", "after_pass1", "after"):
        f = t / f"C_diagnosis_{tag}_fixes.csv"
        if f.exists():
            parts[tag] = pd.read_csv(f)
    base = parts["before"][["capacity", "rival_max_stay", "slip"]].copy()
    cols = []
    for tag, d in parts.items():
        for k in ("win", "draw", "loss", "fuel", "standoff", "budget"):
            base[f"{tag}_{k}"] = d[k].values
            cols.append((f"{tag}_{k}", f"{tag}: {k}"))
    _write(out, "C_diagnosis_before_vs_after", "Before / after the fixes, same 30 seeded games per cell (counts of games)",
           base, to_md(base, [("capacity", "tank"), ("rival_max_stay", "stay"), ("slip", "slip")] + cols, {"slip": "{:.2f}"}))
    return base


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--tag", default="before")
    a = ap.parse_args(argv)
    out = ROOT / "report" / ("quick" if a.quick else "")
    cfg = C.DEFAULT
    print(C.stamp())
    print(f"Part C diagnosis ({a.tag} the fixes), reserve {cfg.fuel_reserve}, standoff_waits {getattr(cfg, 'standoff_waits', 'n/a')}", flush=True)
    n = 3 if a.quick else 30
    df, kept = diagnose_grid(cfg, n, (0.0, 0.2) if a.quick else GRID_SLIPS, GRID_STAYS, (160,) if a.quick else GRID_CAPS)
    save_diagnosis(df, out, a.tag)
    idx = save_traces(kept, out, cfg, tag=a.tag)
    print(f"{len(idx)} traces written to {out / 'traces'}")
    base = pure_slip_baseline(cfg, 3 if a.quick else 30)
    _write(out, "C_pure_slip_no_rival", "No fuel limit, no rival: the best case under slips (budgets are multiples of the slip-free optimum)",
           base, to_md(base, [(c, c) for c in base.columns], {c: "{:.2f}" for c in base.columns if c not in ("slip",)}))
    print(base.round(2).to_string(index=False))
    if a.tag == "after":
        print("wait-cost sensitivity", flush=True)
        ws = wait_cost_sensitivity(cfg, n)
        cols = [("wait_cost", "wait cost"), ("slip", "slip"), ("win", "win"), ("draw", "draw"), ("loss", "loss"), ("fuel", "fuel"),
                ("limit", "turn limit"), ("standoff", "standoff"), ("budget", "budget"), ("mean_cost", "mean cost"), ("mean_turns", "mean turns"),
                ("waits_rival_adjacent_share", "waits next to rival")]
        _write(out, "C_wait_cost_study", "SENSITIVITY: price of waiting (rival patience 2, tank 160, counts of 30 games)", ws,
               to_md(ws, cols, {"mean_cost": "{:.0f}", "mean_turns": "{:.0f}", "slip": "{:.2f}", "waits_rival_adjacent_share": "{:.2f}"}))
        if a.quick:
            # the before / after table compares the 16 full-grid cells with the saved 'before the fixes' run (old code, kept in
            # report/tables); the quick grid has fewer cells and no 'before' file, so it is only built in full mode
            print("quick mode: before/after table skipped (full mode builds it from the saved 'before' run)")
        else:
            before_after(out)
    print(C.stamp())


if __name__ == "__main__":
    main()

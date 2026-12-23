"""Live-viva mode of run_all.py:  python run_all.py --viva --slip 0.5 ...

Reruns ONLY the essentials for one changed parameter set, so it finishes in well under 5 minutes:
  1. the plan   : optimal route with A* (our heuristic) and its map
  2. comparison : BFS, UCS, DLS, IDS, Greedy, A* (own / baseline 1 / baseline 2), weighted A*, same caps for all
  3. game batch : a short paired batch (game agent and naive follower, with and without the rival) at the new slip / patience / depth
Outputs (stamped) go to report/viva/.  The measured runtime is printed; a time guard stops the game batch early (and says so) if the
budget is nearly used, so the 5 minute limit holds even for a heavy override.
"""
from __future__ import annotations

import time
from pathlib import Path

from src import config as C
from src.game import context as game_context
from src.game.paired import AGENTS, baselines, play_paired
from src.game.game_experiments import wilson
from src.ui_backend import (HEURISTICS, default_params, draw_grid, get_context_safe, make_config, metrics_row, param_problems, route_facts,
                            run_algorithm)

OUT = C.ROOT / "report" / "viva"
BUDGET_SECONDS = 290          # the viva limit is "about five minutes"; stop the game batch before it
CAPS = {"max_nodes": 60_000, "max_seconds": 8.0}


def _cell(text):
    r, c = text.replace(" ", "").split(",")
    return int(r), int(c)


def params_from_args(a):
    p = default_params()
    if a.slip is not None:
        p["slip"] = a.slip
    if a.stops:
        p["stops"] = [_cell(t) for t in a.stops.split(";") if t.strip()]
    if a.start:
        p["start"] = _cell(a.start)
    if a.fragile_stop:
        p["fragile_stop"] = _cell(a.fragile_stop)
    if a.capacity is not None:
        p["capacity"] = a.capacity
    if a.no_fuel:
        p["fuel"] = False
    if a.no_one_way:
        p["one_way"] = False
    if a.no_fragile:
        p["fragile"] = False
    if a.rival_depth is not None:
        p["rival_depth"] = a.rival_depth
    if a.stay is not None:
        p["rival_max_stay"] = a.stay
    return p


def _diff(cfg):
    base = C.DEFAULT
    return {k: getattr(cfg, k) for k in ("slip_probability", "stops", "start", "fragile_stop", "fuel_capacity", "fuel_limit", "one_way_streets",
                                         "fragile_enabled", "rival_depth", "rival_max_stay") if getattr(cfg, k) != getattr(base, k)}


def _md(rows, cols):
    head = "| " + " | ".join(cols) + " |\n|" + "---|" * len(cols) + "\n"
    return head + "".join("| " + " | ".join("-" if r.get(c) is None else str(r.get(c)) for c in cols) + " |\n" for r in rows)


def _save(name, title, rows, cols):
    import csv
    OUT.mkdir(parents=True, exist_ok=True)
    with open(OUT / f"{name}.csv", "w", encoding="utf8", newline="") as f:
        f.write(f"# {C.stamp()}\n")
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    (OUT / f"{name}.md").write_text(f"{C.stamp()}\n\n**{title}**\n\n{_md(rows, cols)}", encoding="utf-8")


def run_viva(a):
    t0 = time.perf_counter()
    print(C.stamp())
    p = params_from_args(a)
    problems = param_problems(p)
    if problems:
        print("These settings cannot be used:\n  - " + "\n  - ".join(problems))
        return 2
    cfg = make_config(p)
    print(f"VIVA MODE, instance {C.INSTANCE.instance_id}; changed from the assigned instance: {_diff(cfg) or 'nothing'}")
    print(f"slip {cfg.slip_probability}, rival {cfg.rival_type} depth {cfg.rival_depth} stay {cfg.rival_max_stay}, start {cfg.start}, stops {list(cfg.stops)}, "
          f"fragile {cfg.fragile_stop}, fuel {'on, tank ' + str(cfg.fuel_capacity) if cfg.fuel_limit else 'off'}, "
          f"one-way {'on' if cfg.one_way_streets else 'off'}, fragile cargo {'on' if cfg.fragile_enabled else 'off'}", flush=True)

    # ---- 1. plan ----
    ctx, err = get_context_safe(cfg)
    if err:
        print("INFEASIBLE: " + err)
        return 2
    problem = ctx.problem
    res = run_algorithm(problem, "A*", HEURISTICS[0], **CAPS)
    t_plan = time.perf_counter() - t0
    print(f"\n1. PLAN (A*, own heuristic): {res.status}, cost {res.cost}, {res.moves} moves, {res.expanded} nodes expanded, "
          f"{res.runtime:.2f} s search; world + plan ready after {t_plan:.1f} s")
    facts = route_facts(problem, res)
    if facts:
        print(f"   delivery order {facts['delivery_order']}, fuel burned {facts['fuel_burned']}, lowest fuel {facts['min_fuel']}, refuels {facts['refuels']}")
        OUT.mkdir(parents=True, exist_ok=True)
        fig = draw_grid(cfg, problem, route=res.path, title=f"Viva plan: cost {res.cost}")
        fig.savefig(OUT / "plan.png", dpi=110)
        import matplotlib.pyplot as plt
        plt.close(fig)
        print(f"   map saved to {OUT / 'plan.png'}")

    # ---- 2. comparison ----
    print("\n2. ALGORITHM COMPARISON (same caps for all: %d expansions, %g s)" % (CAPS["max_nodes"], CAPS["max_seconds"]))
    bfs_moves = run_algorithm(problem, "BFS", **CAPS).moves or 54
    runs = [("BFS", None), ("UCS", None), ("DLS", None), ("IDS", None), ("Greedy", HEURISTICS[0]), ("A*", HEURISTICS[0]),
            ("A*", HEURISTICS[1]), ("A*", HEURISTICS[2]), ("Weighted A*", HEURISTICS[0])]
    rows = []
    for name, h in runs:
        r = run_algorithm(problem, name, h or HEURISTICS[0], weight=1.5, dls_limit=bfs_moves, **CAPS)
        row = metrics_row(problem, r, name, h, with_route=False)
        if name in ("A*", "Greedy", "Weighted A*"):
            row["algorithm"] = f"{name} ({h.split(' (')[0]})"
        rows.append(row)
    cols = ["algorithm", "status", "cost", "moves", "nodes expanded", "time (s)", "peak memory (KB)"]
    print(_md(rows, cols))
    _save("viva_comparison", f"Viva: algorithm comparison (caps {CAPS['max_nodes']} expansions / {CAPS['max_seconds']:g} s)", rows, cols)

    # ---- 3. game batch ----
    n = a.games
    print(f"3. GAME BATCH: up to {n} paired games per agent, slip {cfg.slip_probability}, rival depth {cfg.rival_depth}, stay {cfg.rival_max_stay}")
    out_rows, done = [], 0
    for agent_name, cls in AGENTS:
        recs = []
        for g in range(n):
            if time.perf_counter() - t0 > BUDGET_SECONDS:
                print(f"   time guard: stopped {agent_name} after {g} games ({BUDGET_SECONDS} s budget)")
                break
            base = baselines(cfg, cls, cfg.slip_probability, 1, tag=f"viva{g}")
            recs += play_paired(cfg, cls, cfg.slip_probability, 1, base=base, tag=f"viva{g}")
        k = len(recs)
        done += k
        if not k:
            continue
        cnt = {x: sum(r["paired"] == x for r in recs) for x in ("win", "draw", "loss")}
        ci = {x: wilson(cnt[x], k) for x in cnt}
        out_rows.append({"agent": agent_name, "games": k, **{x: f"{cnt[x]} ({100 * ci[x][0]:.0f}-{100 * ci[x][1]:.0f}%)" for x in cnt},
                         "baseline failed": sum(not r["base_ok"] for r in recs)})
    gcols = ["agent", "games", "win", "draw", "loss", "baseline failed"]
    print(_md(out_rows, gcols))
    print("   (win/draw/loss = paired definition of Part C; ranges are Wilson 95% intervals; a batch this short is only a sanity check;")
    print("    'baseline failed' = the same agent already stranded without the rival, a fuel loss in both definitions)")
    if out_rows:
        _save("viva_games", "Viva: short paired game batch", out_rows, gcols)
    game_context._CACHE.clear()
    total = time.perf_counter() - t0
    print(f"\nVIVA RERUN FINISHED in {total:.0f} s ({total / 60:.1f} min){'' if total < 300 else '  -- OVER THE 5 MINUTE LIMIT'}; outputs in {OUT}")
    print(C.stamp())
    return 0

"""Live viva change for the project:   python run_all.py --viva --slip 0.1        (or any option below)

Reruns a short version of every task for ONE changed parameter set, in well under 5 minutes: the schedule, the risk routes, the rival games and
three simulated days in C0 / C1 / C2. Results go to the console and to report/viva/.

How a change reaches every module: `launch` starts a new Python process with the changed defaults in two environment variables
(TOWER_CITY for the OEL city config, TOWER_PROJECT for the project config). They are read once, before anything else is built.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time

BUDGET = 290


def _cell(t):
    r, c = t.split(",")
    return [int(r), int(c)]


def parser():
    ap = argparse.ArgumentParser(prog="run_all.py --viva")
    city, proj = ap.add_argument_group("city"), ap.add_argument_group("project")
    city.add_argument("--slip", type=float, help="slip probability")
    city.add_argument("--rival-depth", type=int, help="search depth of rival and van")
    city.add_argument("--stay", type=int, help="turns the rival may stand still")
    city.add_argument("--tank", type=int, help="fuel tank")
    city.add_argument("--depot", type=_cell, metavar="R,C", help="depot cell")
    city.add_argument("--no-fuel", action="store_true")
    city.add_argument("--no-one-way", action="store_true")
    proj.add_argument("--risk-lambda", type=float)
    proj.add_argument("--bays", type=int, help="vehicles that may use the depot per slot")
    proj.add_argument("--capacity", type=int, help="parcels per vehicle")
    proj.add_argument("--parcels", type=int, help="parcels per day")
    proj.add_argument("--window", type=int, help="time window width in slots")
    proj.add_argument("--breakdown", type=int, metavar="V", help="which vehicle breaks down")
    proj.add_argument("--closure", type=int, metavar="S", help="which road segment closes (0-3)")
    proj.add_argument("--days", type=int, default=3, help="simulated days per configuration")
    return ap


def overrides(a):
    city = {"slip_probability": a.slip, "rival_depth": a.rival_depth, "rival_max_stay": a.stay, "fuel_capacity": a.tank, "start": a.depot,
            "fuel_limit": False if a.no_fuel else None, "one_way_streets": False if a.no_one_way else None}
    proj = {"risk_lambda": a.risk_lambda, "charging_bays": a.bays, "vehicle_capacity": a.capacity, "parcels_per_day": a.parcels, "window_width": a.window}
    if a.breakdown is not None or a.closure is not None:
        from src.project.instance import EXTENSION
        new = {"vehicle_breakdown": a.breakdown, "road_closure": a.closure}
        proj["disruptions"] = [[e["slot"], e["type"], e["target"] if new.get(e["type"]) is None else new[e["type"]]] for e in EXTENSION["disruptions"]]
    return {k: v for k, v in city.items() if v is not None}, {k: v for k, v in proj.items() if v is not None}


def launch(argv):
    a = parser().parse_args(argv)
    city, proj = overrides(a)
    env = dict(os.environ, TOWER_CITY=json.dumps(city), TOWER_PROJECT=json.dumps(proj), PYTHONUTF8="1", PYTHONWARNINGS="ignore")
    return subprocess.run([sys.executable, "-m", "src.project.viva", "--days", str(a.days)], env=env).returncode


def rerun(days):
    import pandas as pd
    from src import config as C
    t0 = time.perf_counter()
    changed = {**json.loads(os.environ.get("TOWER_CITY", "{}")), **json.loads(os.environ.get("TOWER_PROJECT", "{}"))}
    print(C.stamp())
    print(f"PROJECT VIVA, instance {C.INSTANCE.instance_id}; changed: {changed or 'nothing'}", flush=True)
    from src.project.instance import PROJECT
    bad = PROJECT.validate()
    if bad:
        print("These settings cannot be used:\n  - " + "\n  - ".join(bad))
        return 2
    r, c = C.DEFAULT.start
    n = C.INSTANCE.n
    if not (0 <= r < n and 0 <= c < n) or C.INSTANCE.grid[r, c] < 0:
        free = sorted((abs(i - r) + abs(j - c), i, j) for i in range(n) for j in range(n) if C.INSTANCE.grid[i, j] >= 0)[:3]
        print(f"The depot cannot be at {(r, c)}: that cell is {'blocked' if 0 <= r < n and 0 <= c < n else 'outside the city'}. Closest free cells: {[(i, j) for _, i, j in free]}")
        return 2
    from src.project import api, parcels
    try:
        ct = api.city()
    except RuntimeError as e:
        print(f"INFEASIBLE city: {e}")
        return 2
    pool = parcels.destination_pool()
    if len(pool) < 20:
        print(f"With these settings the vans can serve only {len(pool)} places of the city (too few for a delivery company). Try a larger tank or another depot.")
        return 2
    from concurrent.futures import ProcessPoolExecutor

    from src.project.csp import backtracking as BT, experiments as CX, min_conflicts as MC
    from src.project.csp.checker import replay
    from src.project.csp.model import daily_instance
    from src.project.fleet.compare import METRICS, _job, t_ci
    from src.project.fleet.day_sim import SETUPS
    from src.project.output import fmt_ci, fmt_rate, out_dir, save_fig, save_table
    from src.project.risk.experiments import query_table, route_changes
    from src.project.rival.drive import TUNED
    from src.project.rival.experiments import outcome, run_games
    out = out_dir(viva=True)

    def section(n, text):
        print(f"\n{n}. {text}   [{time.perf_counter() - t0:.0f} s]", flush=True)

    section(0, "CITY")
    f = parcels.facts()
    print(f"depot {ct.depot}, tank {ct.capacity}, stations {sorted(ct.stations)}; {f['fuel_serviceable_cells']} of {f['city_cells']} cells can be served; slot length L = {f['slot_length']:g}")
    section(1, "SCHEDULE (Task 2)")
    inst = daily_instance(0)
    r = BT.solve(inst, near=True, max_assignments=20_000, max_seconds=40)
    if r.assignment is None:
        print(f"backtracking: {r.stats.status} after {r.stats.assignments} assignments; min-conflicts builds the best schedule it can")
        inst = daily_instance(0, allow_defer=True)
        r = MC.solve(inst, max_steps=5000, max_seconds=40)
    print(f"{r.method}: {r.stats.status}, {r.check.scheduled}/{len(inst.parcels)} parcels in {r.check.trips} trips, rules broken {r.check.by_rule() or 'none'}, {r.stats.seconds:.1f} s; "
          f"replay {'ok' if not replay(inst, r.assignment) else 'PROBLEMS'}")
    if not r.check.violations:
        save_table(out, "schedule", "Viva: day-0 schedule", CX.schedule_table(inst, r.assignment))
        save_fig(CX.gantt_figure(inst, r.assignment, "Viva: day-0 schedule"), out, "schedule.png")
    section(2, f"RISK (Task 3), lambda {PROJECT.risk_lambda}")
    print(query_table().to_string(index=False))
    print(route_changes(2)[0].to_string(index=False))
    section(3, f"RIVAL (Task 1), slip {C.DEFAULT.slip_probability}, depth {C.DEFAULT.rival_depth}, 24 games per driver")
    w = tuple(TUNED.items())
    g = run_games([("viva", i, k, x, None) for i in range(24) for k, x in (("none", ()), ("follow", ()), ("game", w))])
    base = g[g.kind == "none"].set_index("g").cost
    for k, lab in (("follow", "follower"), ("game", "Alpha-Beta")):
        d = g[g.kind == k].set_index("g")
        res = [outcome(c, base[i], ok) for i, c, ok in zip(d.index, d.cost, d.arrived)]
        print(f"  {lab:<11}" + "  ".join(f"{x} {fmt_rate(res.count(x), 24)}" for x in ("win", "draw", "loss")) + f"  cost ratio {fmt_ci(list(d.cost / base[d.index]), '.2f')}")
    section(4, f"SIMULATED DAYS (Task 4), {days} per configuration, with the disruptions")
    with ProcessPoolExecutor(max(1, (os.cpu_count() or 2) - 1)) as ex:
        jobs, rows = [(d, n, True) for d in range(days) for n in SETUPS], []
        for fut in [ex.submit(_job, j) for j in jobs]:
            left = BUDGET - (time.perf_counter() - t0)
            try:
                rows.append(fut.result(timeout=max(1, left)))
            except TimeoutError:
                print("  time guard: the remaining days are skipped")
                ex.shutdown(wait=False, cancel_futures=True)
                break
    df = pd.DataFrame(rows)
    tab = pd.DataFrame([{"configuration": n, "days": int((df.config == n).sum()), **{lab: ("{:.1f} ± {:.1f}" if days > 1 else "{:.1f}").format(*t_ci(k * df[df.config == n][m])) for m, lab, k in METRICS[:4]}} for n in SETUPS])
    save_table(out, "configurations", f"Viva: C0 / C1 / C2 over {days} days; changed: {changed or 'nothing'}", tab, "A few days only: a check that the system reruns, not a measurement.")
    print(tab.to_string(index=False))
    print(f"independent check of every move of these {len(df)} days: {int(df.audit_problems.sum())} problems")
    total = time.perf_counter() - t0
    print(f"\nPROJECT VIVA FINISHED in {total:.0f} s{'' if total < 300 else '  -- OVER THE 5 MINUTE LIMIT'}; outputs in {out}")
    print(C.stamp())
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=3)
    sys.exit(rerun(ap.parse_args().days))

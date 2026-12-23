"""Task 2 experiments: every table and figure of the CSP section (stamped).

    python -m src.project.csp.experiments            full  -> report/project/{tables,figures}   (~5 min)
    python -m src.project.csp.experiments --quick    quick -> report/project/quick/...          (~1 min)

Tables
  T2_constraints          the constraint table (a)-(f) with type and when it is decidable
  T2_csp_methods          the spec table: assignments tried + run time, each method on both instances
  T2_backtracking_ablation plain BT -> +MRV -> +FC -> +LCV, over several seeded daily instances (mean +- 95 % CI)
  T2_min_conflicts_seeds  min-conflicts over seeds (daily: steps to solve; stress: parcels served vs the counting bound)
  T2_stress_days          all 149 stress parcels over several days (postponed parcels continue tomorrow)
  T2_daily_schedule       the day-0 schedule found by BT+MRV+FC (trips, slots, times, costs)
Figures
  T2_schedule_gantt.png   vehicles x slots, trips and reload slots
  T2_daily_routes.png     the day-0 trips on the map
  T2_min_conflicts_curves.png  hard violations (and deferred parcels) per step
"""
from __future__ import annotations

import argparse
import time

import numpy as np
import pandas as pd

from src import config as C
from src.project import api
from src.project.csp import backtracking as BT
from src.project.csp import min_conflicts as MC
from src.project import parcels as P
from src.project.csp.checker import replay
from src.project.csp.model import DEFER, RULES, daily_instance, evaluate_vehicle, items_by_vehicle, make_instance, stress_instance
from src.project.instance import PROJECT
from src.project.output import banner, fmt_ci, out_dir, plt, save_fig, save_table
from src.project.plots import VEHICLE_COLOURS, base_map, draw_parcels

VARIANTS = [("BT", dict(mrv=False, fc=False, lcv=False)), ("BT+MRV", dict(mrv=True, fc=False, lcv=False)),
            ("BT+MRV+FC", dict(mrv=True, fc=True, lcv=False)), ("BT+MRV+FC+LCV", dict(mrv=True, fc=True, lcv=True))]


def constraints_table() -> pd.DataFrame:
    rows = [("a", RULES["a"], "first_p <= slot_p <= last_p", "unary", "always (domain filter)"),
            ("b", RULES["b"], "class_p in capabilities(vehicle_p); cold chain -> V0 only", "unary", "always (domain filter)"),
            ("c", RULES["c"], "every trip (run of consecutive slots) of a vehicle holds <= 4 parcels", "global / vehicle", "always (a trip only grows)"),
            ("d", RULES["d"], "trip schedule with OEL leg times meets every slot deadline and the return deadline", "global / trip",
             "when no further parcel can join the trip (or it is full)"),
            ("e", RULES["e"], "per slot: vehicles reloading at the depot <= 1 bay", "global", "uses that can no longer disappear"),
            ("f", "fuel twist: " + RULES["f"], "every leg drivable on the 160 tank via stations, reserve kept, trips leave full",
             "global / trip", "as (d)")]
    return pd.DataFrame(rows, columns=["rule", "meaning", "formula", "type", "decidable on a partial assignment"])


def _row(inst_name, method, r, bound=None):
    ch = r.check
    return {"instance": inst_name, "method": method, "result": r.stats.status,
            "assignments tried": r.stats.assignments, "consistency checks": r.stats.checks,
            "backtracks / steps": getattr(r, "steps", r.stats.backtracks), "run time s": round(r.stats.seconds, 2),
            "parcels scheduled": ch.scheduled if ch else 0, "deferred": ch.deferred if ch else "-",
            "counting bound": bound if bound is not None else "-", "trips": ch.trips if ch else "-",
            "checker": ("valid" if ch.valid else ("valid (partial)" if not ch.violations else f"violations {ch.by_rule()}")) if ch else "-"}


def methods_table(quick):
    daily, stress, stress_strict = daily_instance(0), stress_instance(), stress_instance(allow_defer=False)
    rows, results = [], {}
    r = BT.solve(daily, max_seconds=120)
    rows.append(_row("daily (31 parcels)", "backtracking + MRV + FC", r))
    results["daily_bt"] = r
    m = MC.solve(daily, max_steps=5000, seed=0)
    rows.append(_row("daily (31 parcels)", "min-conflicts (seed 0)", m))
    results["daily_mc"] = m
    r = BT.solve(stress_strict, max_assignments=50_000 if quick else 200_000, max_seconds=60 if quick else 300)
    rows.append(_row("stress (149 parcels)", "backtracking + MRV + FC (all parcels today)", r, stress.max_parcels_bound()))
    m = MC.solve(stress, max_steps=10_000, max_seconds=300, seed=0)
    rows.append(_row("stress (149 parcels)", "min-conflicts, max-CSP (defer allowed, seed 0)", m, stress.max_parcels_bound()))
    results["stress_mc"] = m
    return pd.DataFrame(rows), results


def ablation_table(days):
    rows, raw = [], []
    for name, kw in VARIANTS:
        solved, assigns, secs = 0, [], []
        for d in days:
            cap = 100_000 if name == "BT" else 200_000
            r = BT.solve(daily_instance(d), max_assignments=cap, max_seconds=60, **kw)
            ok = r.stats.status == "solved" and r.check is not None and r.check.valid
            solved += ok
            assigns.append(r.stats.assignments)
            secs.append(r.stats.seconds)
            raw.append({"variant": name, "day": d, "status": r.stats.status, "assignments": r.stats.assignments,
                        "checks": r.stats.checks, "backtracks": r.stats.backtracks, "seconds": round(r.stats.seconds, 3)})
        rows.append({"variant": name, "days solved": f"{solved}/{len(days)}", "assignments tried (mean ± 95% CI)": fmt_ci(assigns, ".0f"),
                     "run time s (mean ± 95% CI)": fmt_ci(secs, ".2f"), "max assignments": max(assigns)})
    return pd.DataFrame(rows), pd.DataFrame(raw)


def min_conflicts_table(daily_seeds, stress_seeds, stress_steps):
    rows, curves = [], {}
    inst = daily_instance(0)
    for s in daily_seeds:
        m = MC.solve(inst, max_steps=5000, seed=s)
        rows.append({"instance": "daily", "seed": s, "result": m.stats.status, "steps": m.steps, "value evaluations": m.stats.assignments,
                     "run time s": round(m.stats.seconds, 2), "scheduled": m.check.scheduled, "deferred": m.check.deferred,
                     "valid": not m.check.violations})
        curves.setdefault("daily", m.curve)
    st = stress_instance()
    for s in stress_seeds:
        m = MC.solve(st, max_steps=stress_steps, max_seconds=600, seed=s)
        rows.append({"instance": "stress", "seed": s, "result": m.stats.status, "steps": m.steps, "value evaluations": m.stats.assignments,
                     "run time s": round(m.stats.seconds, 2), "scheduled": m.check.scheduled, "deferred": m.check.deferred,
                     "valid": not m.check.violations})
        curves.setdefault("stress", m.curve)
    return pd.DataFrame(rows), curves, st.max_parcels_bound()


def stress_days_table(steps=10_000):
    """All 149 stress parcels: what min-conflicts postpones today is scheduled again tomorrow, until nothing is left. Every day is replayed."""
    pcfg = PROJECT
    left, rows, day = list(P.generate("stress", 0)), [], 0
    while left:
        inst = make_instance(left, pcfg, name=f"stress day {day}", allow_defer=True)
        m = MC.solve(inst, max_steps=steps, max_seconds=600, seed=0)
        served = {p for p, v in m.assignment.items() if v != DEFER}
        rows.append({"day": day + 1, "open parcels": len(left), "served": len(served), "of them cold chain": sum(p.cls == "cold_chain" for p in left if p.pid in served),
                     "trips": m.check.trips, "rules broken": len(m.check.violations), "replay": "ok" if not replay(inst, m.assignment) else "PROBLEMS",
                     "value evaluations": m.stats.assignments, "run time s": round(m.stats.seconds, 1)})
        if not served:
            raise RuntimeError("no progress: some stress parcel cannot be served on any day")
        left = [p for p in left if p.pid not in served]
        day += 1
    return pd.DataFrame(rows)


def schedule_table(inst, assignment):
    rows = []
    for vid, items in sorted(items_by_vehicle(assignment).items()):
        ve = evaluate_vehicle(inst, vid, items)
        for k, r in enumerate(ve.runs):
            t = r.trip
            rows.append({"vehicle": f"V{vid}", "trip": k + 1, "slots": f"{r.first}-{r.last}",
                         "reload slot": "-" if r.bay_slot is None else str(r.bay_slot),
                         "parcels (visit order)": " ".join(f"{p}({inst.by_pid[p].cls[0]})@{inst.by_pid[p].dest}" for p in t.order),
                         "depart": f"{r.depart:g}", "back": f"{t.back:g}", "deadline": f"{r.deadline:g}", "route cost": f"{t.cost:g}"})
    return pd.DataFrame(rows)


def gantt_figure(inst, assignment, title):
    p = plt()
    fig, ax = p.subplots(figsize=(10, 3.6))
    L = inst.slot_len
    for vid, items in sorted(items_by_vehicle(assignment).items()):
        ve = evaluate_vehicle(inst, vid, items)
        y = vid
        for r in ve.runs:
            ax.barh(y, (r.last - r.first + 1), left=r.first, height=0.55, color=VEHICLE_COLOURS[vid], alpha=0.35, edgecolor=VEHICLE_COLOURS[vid])
            ax.text(r.first + 0.05, y + 0.32, f"back {r.trip.back / L:.2f}", fontsize=6)
            for s, pid in r.items:
                same = [q for t, q in r.items if t == s]
                ax.text(s + 0.08 + 0.22 * same.index(pid), y - 0.05, str(pid), fontsize=7, weight="bold",
                        color="#c0392b" if inst.by_pid[pid].cls == "fragile" else "#1f4e9c" if inst.by_pid[pid].cls == "cold_chain" else "black")
            if r.bay_slot is not None:
                ax.barh(y, 1, left=r.bay_slot, height=0.55, color="white", hatch="///", edgecolor="#555555")
                ax.text(r.bay_slot + 0.1, y - 0.05, "reload", fontsize=6)
    ax.set_yticks([v.vid for v in inst.vehicles])
    ax.set_yticklabels([f"V{v.vid} {'+'.join(c for c in inst.capabilities[v.vid] if c != 'standard')}" for v in inst.vehicles], fontsize=8)
    ax.set_xticks(range(inst.horizon + 1))
    ax.set_xlim(0, inst.horizon)
    ax.set_xlabel(f"slot (1 slot = {L:g} cost units); parcel ids: black standard, red fragile, blue cold chain", fontsize=8)
    ax.invert_yaxis()
    ax.grid(axis="x", alpha=0.3)
    ax.set_title(title, fontsize=9)
    return fig


def routes_figure(inst, assignment, title):
    p = plt()
    fig, ax = p.subplots(figsize=(8.4, 8.2))
    base_map(ax, show_segments=False)
    for vid, items in sorted(items_by_vehicle(assignment).items()):
        ve = evaluate_vehicle(inst, vid, items)
        for k, r in enumerate(ve.runs):
            pts, fuel, cells = list(r.trip.route_points), None, [r.trip.route_points[0]]
            fragile = {q for q in r.trip.order if inst.by_pid[q].cls == "fragile"}
            for i, (a, b) in enumerate(zip(pts, pts[1:])):
                model = inst.model.with_(fragile=True) if fragile else inst.model
                lg = api.leg(a, b, fuel, model)
                cells += lg.cells(a, b, model)[1:]
                fuel = lg.arrive_fuel
                if i < len(r.trip.order):
                    fragile.discard(r.trip.order[i])
            off = (vid - 1) * 0.12
            ax.plot([c[1] + off for c in cells], [c[0] + off for c in cells], "-", color=VEHICLE_COLOURS[vid], lw=1.6, alpha=0.75, zorder=5)
    draw_parcels(ax, inst.parcels, label_ids=True)
    from matplotlib.lines import Line2D
    ax.legend(handles=[Line2D([], [], color=VEHICLE_COLOURS[v.vid], lw=2, label=f"V{v.vid} trips") for v in inst.vehicles],
              loc="upper left", bbox_to_anchor=(1.01, 1.0), fontsize=7, frameon=False)
    ax.set_title(title, fontsize=9)
    return fig


def curves_figure(curves, bound, n_stress):
    p = plt()
    fig, axes = p.subplots(1, 2, figsize=(10, 3.4))
    d = np.array(curves["daily"])
    axes[0].plot(d[:, 0], d[:, 1], "-o", ms=3)
    axes[0].set_title("daily: weighted hard violations per step", fontsize=9)
    axes[0].set_xlabel("step")
    s = np.array(curves["stress"])
    axes[1].plot(s[:, 0], s[:, 1], "-", lw=0.8, label="weighted hard violations")
    axes[1].plot(s[:, 0], n_stress - s[:, 2], "-", lw=0.8, label="parcels scheduled")
    axes[1].axhline(bound, color="red", ls="--", lw=0.8, label=f"counting bound {bound}")
    axes[1].set_title("stress (max-CSP): violations and parcels scheduled", fontsize=9)
    axes[1].set_xlabel("step")
    axes[1].legend(fontsize=7)
    return fig


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    a = ap.parse_args(argv)
    banner("Task 2: fleet scheduling CSP")
    out = out_dir(a.quick)
    t0 = time.perf_counter()
    save_table(out, "T2_constraints", "CSP constraints (variables X_p = (vehicle, slot); docs/project/task2_csp_model.md)", constraints_table())
    df, res = methods_table(a.quick)
    save_table(out, "T2_csp_methods", "Each method on both instances: assignments tried and run time", df,
               "Assignments tried = values tried for a variable (backtracking) or values evaluated (min-conflicts). The stress instance "
               "exceeds the counting bound, so backtracking can only prove it unsolvable and min-conflicts schedules as many parcels as it can "
               "with no rule broken (the rest is deferred).")
    print(df.to_string(index=False))
    days = list(range(3)) if a.quick else list(range(10))
    abl, raw = ablation_table(days)
    save_table(out, "T2_backtracking_ablation", f"Backtracking ablation over {len(days)} seeded daily instances", abl,
               "Plain BT is capped at 100,000 assignments per day. FC = forward checking, LCV = least-constraining value.")
    save_table(out, "T2_backtracking_ablation_runs", "Backtracking ablation, every run", raw)
    print(abl.to_string(index=False))
    mct, curves, bound = min_conflicts_table(range(3) if a.quick else range(10), range(1) if a.quick else range(5),
                                             10_000)
    save_table(out, "T2_min_conflicts_seeds", "Min-conflicts over seeds (daily: steps to a valid schedule; stress: parcels served)", mct,
               f"Stress counting bound: at most {bound} of 149 parcels can be served in one day (14 trips x 4).")
    sd = stress_days_table(3000 if a.quick else 10_000)
    bound = stress_instance().max_parcels_bound()
    save_table(out, "T2_stress_days", "The whole stress instance with min-conflicts: postponed parcels continue on the next day", sd,
               f"All {sd['served'].sum()} parcels are delivered in {len(sd)} days. No schedule can need fewer than {-(-sd['served'].sum() // bound)} days (at most {bound} parcels per day).")
    print(sd.to_string(index=False))
    daily = daily_instance(0)
    sol = res["daily_bt"].assignment
    save_table(out, "T2_daily_schedule", "Day-0 schedule (backtracking + MRV + FC), checked by csp/checker.py", schedule_table(daily, sol))
    save_fig(gantt_figure(daily, sol, "Day-0 schedule: trips per vehicle (hatched = reload slot at the single depot bay)"), out, "T2_schedule_gantt.png")
    save_fig(routes_figure(daily, sol, "Day-0 trips on the map (fuel-aware legs via charging stations)"), out, "T2_daily_routes.png")
    save_fig(curves_figure(curves, bound, len(stress_instance().parcels)), out, "T2_min_conflicts_curves.png")
    print(f"Task 2 done in {time.perf_counter() - t0:.0f} s -> {out}")
    print(C.stamp())


if __name__ == "__main__":
    main()

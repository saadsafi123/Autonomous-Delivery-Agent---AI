"""Task 4 experiment (stamped): C0 (OEL planner only), C1 (+ CSP schedule), C2 (+ risk-aware costs) over many simulated days.

    python -m src.project.fleet.compare [--quick] [--days N]        full: 30 days, each with and without the three disruptions

Every configuration plays the same days: same parcels, hidden conditions, delay luck, rival start and slip seeds, so differences are paired.
Tables   T4_config_comparison, T4_config_differences, T4_config_runs, T4_risk_isolated, T4_by_district, T4_planned_routes, T4_day_log      Figure  T4_config_comparison.png
"""
from __future__ import annotations

import argparse
import os
import time
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd
from scipy import stats

from src import config as C
from src.project.city import DISTRICTS
from src.project.fleet.audit import audit
from src.project.fleet.day_sim import C2, SETUPS, Setup, run_day
from src.project.output import banner, out_dir, plt, save_fig, save_table

METRICS = [("on_time", "on-time rate %", 100), ("delivered", "delivered %", 100), ("route_cost", "total route cost", 1), ("interceptions", "rival interceptions", 1),
           ("helps", "roadside helps", 1), ("replans", "replans after slips", 1), ("delay_time", "time lost in delays", 1)]

BATCH = 60                  # 10 days x 3 configurations x with / without disruptions


def t_ci(xs):
    """(mean, half-width of the 95 % Student-t interval)."""
    xs = np.asarray(xs, float)
    return float(xs.mean()), float(stats.t.ppf(0.975, len(xs) - 1) * xs.std(ddof=1) / np.sqrt(len(xs))) if len(xs) > 1 else float("nan")


def _job(args):
    day, name, disruptions = args
    s = run_day(day, SETUPS[name].__class__(**{**SETUPS[name].__dict__, "disruptions": disruptions}), trace=True)
    return {**s.summary(), "disruptions": disruptions, "audit_problems": len(audit(s))}


def play(days, workers=None):
    jobs = [(d, n, x) for d in days for x in (True, False) for n in SETUPS]
    # A fresh pool for every BATCH jobs: cached maps and trips would otherwise grow without limit. (max_tasks_per_child, the built-in way,
    # hung after the first replacement of a worker.)
    rows = []
    for i in range(0, len(jobs), BATCH):
        with ProcessPoolExecutor(workers or max(1, (os.cpu_count() or 2) - 1)) as ex:
            rows += list(ex.map(_job, jobs[i:i + BATCH]))
        print(f"  {len(rows)}/{len(jobs)} simulated days", flush=True)
    return pd.DataFrame(rows)


def tables(df):
    rows, diffs = [], []
    for x in (True, False):
        kind = "3 disruptions" if x else "normal day"
        d = {n: df[(df.config == n) & (df.disruptions == x)].sort_values("day") for n in SETUPS}
        for n in SETUPS:
            rows.append({"days": kind, "configuration": n, **{lab: "{:.1f} ± {:.1f}".format(*t_ci(k * d[n][m])) for m, lab, k in METRICS}})
        for a, b in (("C0", "C1"), ("C1", "C2"), ("C0", "C2")):
            row = {"days": kind, "difference": f"{b} - {a}"}
            for m, lab, k in [*METRICS[:4], METRICS[-1]]:
                mean, h = t_ci(k * (d[b][m].to_numpy() - d[a][m].to_numpy()))
                row[lab] = f"{mean:+.1f} ± {h:.1f}" + (" *" if abs(mean) > h else "")
            diffs.append(row)
    return pd.DataFrame(rows), pd.DataFrame(diffs)


def by_district(df) -> pd.DataFrame:
    """Fairness check: does the risk model (C2 against C1) make the deliveries of some district less punctual? Days with the disruptions."""
    rows = []
    d = {n: df[(df.config == n) & df.disruptions].sort_values("day") for n in SETUPS}
    for name in DISTRICTS:
        x = {n: 100 * d[n][f"on_time_{name}"].to_numpy(float) for n in SETUPS}
        ok = ~np.isnan(x["C1"])
        m, h = t_ci(x["C2"][ok] - x["C1"][ok])
        rows.append({"district": name, **{f"{n} on-time %": "{:.1f} ± {:.1f}".format(*t_ci(x[n][ok])) for n in SETUPS}, "C2 - C1 (points)": f"{m:+.1f} ± {h:.1f}" + (" *" if abs(m) > h else ""), "days": int(ok.sum())})
    return pd.DataFrame(rows)


def _isolated(args):
    day, risk = args
    r = run_day(day, Setup("isolated", risk=risk, rival=False, slips=False, disruptions=False))
    return {"day": day, "risk": risk, "delay_time": r.delay_time, "route_cost": r.route_cost, "on_time": r.on_time_rate}


def risk_isolated(days, workers=None):
    """Does risk-aware routing do anything at all? C1 against C2 with slips, rival and disruptions switched off (added to explain C2 - C1)."""
    with ProcessPoolExecutor(workers or max(1, (os.cpu_count() or 2) - 1)) as ex:
        df = pd.DataFrame(ex.map(_isolated, [(d, x) for d in days for x in (False, True)]))
    a, b = (df[df.risk == x].sort_values("day") for x in (False, True))
    rows = []
    for m, lab, k in (("delay_time", "time lost in delays", 1), ("route_cost", "route cost", 1), ("on_time", "on-time rate %", 100)):
        d = k * (b[m].to_numpy() - a[m].to_numpy())
        rows.append({"measure": lab, "plain routes (C1)": "{:.1f} ± {:.1f}".format(*t_ci(k * a[m])), "risk-aware routes (C2)": "{:.1f} ± {:.1f}".format(*t_ci(k * b[m])),
                     "paired difference": "{:+.1f} ± {:.1f}".format(*t_ci(d)), "days lower / higher": f"{int((d < 0).sum())} / {int((d > 0).sum())}"})
    return pd.DataFrame(rows)


def planned_routes(days) -> pd.DataFrame:
    """What the morning plans of C0 and C1 would cost if nothing random happened. Shows where the extra route cost of C1 does NOT come from."""
    from src.project import api, parcels
    from src.project.csp import backtracking as BT
    from src.project.csp.model import daily_instance
    from src.project.fleet.baseline import round_robin
    from src.project.instance import PROJECT
    a, b = [], []
    for d in days:
        ps = parcels.generate("daily", d)
        by, cost, trips = {p.pid: p for p in ps}, 0.0, 0
        for loads in round_robin(ps, PROJECT, range(PROJECT.fleet_size)).values():
            for load in loads:
                trips, pos, fuel = trips + 1, PROJECT.depot, None
                for i, q in enumerate([*load, None]):
                    dest = PROJECT.depot if q is None else by[q].dest
                    lg = api.leg(pos, dest, fuel, api.CostModel(fragile=any(by[x].cls == "fragile" for x in load[i:])))
                    cost, pos, fuel = cost + lg.cost, dest, lg.arrive_fuel
        a.append((trips, cost))
        r = BT.solve(daily_instance(d), near=True, max_assignments=2000)
        if r.check is None:                                  # no complete schedule within the cap: leave the day out for both
            a.pop()
            continue
        b.append((r.check.trips, r.check.route_cost))
    a, b = np.array(a, float), np.array(b, float)
    return pd.DataFrame([{"measure": m, "C0 round-robin": "{:.1f} ± {:.1f}".format(*t_ci(a[:, i])), "C1 CSP": "{:.1f} ± {:.1f}".format(*t_ci(b[:, i])),
                          "paired difference": "{:+.1f} ± {:.1f}".format(*t_ci(b[:, i] - a[:, i])), "days": len(a)} for i, m in enumerate(("trips", "planned route cost"))])


def figure(df):
    fig, axes = plt().subplots(1, 3, figsize=(7, 3.1))
    for ax, (m, lab, k) in zip(axes, [METRICS[0], METRICS[2], METRICS[3]]):
        top = 0
        for i, x in enumerate((False, True)):
            ms = [t_ci(k * df[(df.config == n) & (df.disruptions == x)][m]) for n in SETUPS]
            top = max(top, *(a + b for a, b in ms))
            ax.bar(np.arange(3) + .4 * i, [v[0] for v in ms], .37, yerr=[v[1] for v in ms], capsize=3, color=("#1f9d78", "#e8710a")[i], error_kw={"elinewidth": 1.2, "ecolor": "#17262b"},
                   label=("normal day", "day with 3 disruptions")[i])
            for q, (a, b) in enumerate(ms):
                ax.text(q + .4 * i, .04 * top, f"{a:,.0f}" if a > 100 else f"{a:.1f}", ha="center", va="bottom", rotation=90, fontsize=8.5, weight="bold", color="white")
        ax.set_xticks(np.arange(3) + .2, list(SETUPS), fontsize=10)
        ax.set_ylim(0, 1.05 * top)
        ax.tick_params(axis="y", labelsize=8)
        ax.spines[["top", "right"]].set_visible(False)
        ax.set_title(lab, fontsize=10)
    axes[1].legend(loc="upper center", bbox_to_anchor=(.5, -.1), ncol=2, fontsize=9, frameon=False)
    return fig


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--days", type=int)
    a = ap.parse_args(argv)
    n = a.days or (3 if a.quick else 30)
    banner(f"Task 4: configurations C0, C1, C2 over {n} days")
    out, t0 = out_dir(a.quick), time.perf_counter()
    df = play(range(n))
    comp, diff = tables(df)
    save_table(out, "T4_config_comparison", f"C0 / C1 / C2 over {n} simulated days: mean ± 95 % CI (Student t)", comp,
               "C0 = OEL planner only (round-robin), C1 = C0 + CSP schedule, C2 = C1 + risk-aware costs. Route cost at the same prices for all (terrain, fragile surcharge, waiting, roadside help).")
    save_table(out, "T4_config_differences", "Paired differences between the configurations (same days); * = the 95 % interval excludes 0", diff,
               "`time lost in delays` was added after the first run, to explain the C2 - C1 result; the simulation itself did not change.")
    save_table(out, "T4_config_runs", "Every simulated day", df.round(3),
               f"Every day was rechecked move by move by an independent audit (src/project/fleet/audit.py): {int(df.audit_problems.sum())} problems in {len(df)} days.")
    print(f"independent audit: {int(df.audit_problems.sum())} problems in {len(df)} simulated days")
    save_fig(figure(df), out, "T4_config_comparison.png")
    fair = by_district(df)
    save_table(out, "T4_by_district", "On-time rate per district: does the risk model disadvantage a neighbourhood?", fair, "Days with the three disruptions. * = the 95 % interval of the paired difference excludes 0.")
    print(fair.to_string(index=False))
    iso = risk_isolated(range(n))
    save_table(out, "T4_risk_isolated", f"The effect of risk-aware routes alone: {n} days without slips, rival and disruptions", iso)
    save_table(out, "T4_planned_routes", "Morning plans without anything random: trips and route cost", planned_routes(range(n)))
    r = run_day(0, C2)
    save_table(out, "T4_day_log", "Log of day 0 in configuration C2 (time in slots)", pd.DataFrame([{"slot": f"{c / r.slot:.2f}", "event": e} for c, e in r.events]))
    print(comp.to_string(index=False))
    print(diff.to_string(index=False))
    print(iso.to_string(index=False))
    print(f"Task 4 comparison done in {time.perf_counter() - t0:.0f} s -> {out}")
    print(C.stamp())


if __name__ == "__main__":
    main()

"""Task 3 experiments: every table and figure of the risk section (stamped).

    python -m src.project.risk.experiments [--quick]     quick = the same analysis with fewer repetitions

Tables   T3_cpts, T3_cpt_error, T3_queries, T3_sampling_vs_exact, T3_route_changes
Figures  T3_network.png, T3_sampling_error.png, T3_route_change.png
"""
from __future__ import annotations

import argparse
import time

import numpy as np
import pandas as pd

from src import config as C
from src.project import api, city, parcels
from src.project.instance import PROJECT
from src.project.output import banner, fmt_ci, out_dir, plt, save_fig, save_table
from src.project.plots import base_map
from src.project.risk import exact, risk_costs
from src.project.risk import world_sim as W
from src.project.risk.network import N_RUNS, PARENTS, learned
from src.project.risk.rejection import rejection_sample

# (label, target, state, evidence)
QUERIES = [
    ("Q1 delay on a rainy rush-hour day", "delay", "yes", {"weather": "rain", "rush_hour": "yes"}),
    ("Q2 delay with an event, weather unknown", "delay", "yes", {"public_event": "yes"}),
    ("Q3 was there an event, given a delay (diagnosis)", "public_event", "yes", {"delay": "yes"}),
    ("Q4a event, given high congestion", "public_event", "yes", {"congestion": "high"}),
    ("Q4b ... and it is also rush hour (explaining away)", "public_event", "yes", {"congestion": "high", "rush_hour": "yes"}),
    ("Q5 delay in a storm, tired driver, jam", "delay", "yes", {"weather": "storm", "driver_fatigue": "yes", "congestion": "high"}),
]


def given(ev):
    return ", ".join(f"{k}={v}" for k, v in ev.items())


def cpt_table(net):
    rows = []
    for node in W.NODES:
        for ps, k, p in net.rows(node):
            rows.append({"node": node, "given": ", ".join(f"{a}={b}" for a, b in zip(PARENTS[node], ps)) or "-", "runs": int(k.sum()),
                         "probabilities": ", ".join(f"{s} {x:.3f}" for s, x in zip(W.STATES[node], p))})
    return pd.DataFrame(rows)


def cpt_error_table(reps):
    rows = []
    for n in (500, 2000, N_RUNS, 20_000):
        nets = [learned(n, "main" if r == 0 else f"rep{r}") for r in range(reps)]
        rows.append({"simulated runs": n, **{node: fmt_ci([float(np.abs(net.cpt[node] - W.true_cpt(node)).mean()) for net in nets], ".4f")
                                             for node in W.NODES}})
    return pd.DataFrame(rows)


def query_table():
    return pd.DataFrame([{"question": q, "query": f"P({t}={s} given {given(ev)})", "exact answer": f"{exact.engine().query(t, ev)[s]:.4f}"}
                         for q, t, s, ev in QUERIES])


def sampling_table(reps):
    net, rows, raw = learned(), [], {}
    for q, t, s, ev in QUERIES:
        truth = exact.engine().query(t, ev)[s]
        for n in (1000, 100_000):
            rng = C.derived_rng(f"project:risk:rejection:{q[:3]}:{n}")
            es = [rejection_sample(net, t, s, ev, n, rng) for _ in range(reps)]
            err = [abs(e.p - truth) for e in es if e.accepted]
            raw[q, n] = err
            rows.append({"question": q.split(" ")[0], "samples": n, "exact": f"{truth:.4f}", "first estimate": f"{es[0].p:.4f}",
                         "mean absolute error (95 % CI)": fmt_ci(err, ".4f"), "accepted samples (mean)": f"{np.mean([e.accepted for e in es]):.0f}",
                         "accepted %": f"{100 * np.mean([e.accepted for e in es]) / n:.1f}", "time ms": f"{1000 * np.mean([e.seconds for e in es]):.1f}"})
    return pd.DataFrame(rows), raw


def route_changes(days):
    """Every depot -> parcel drive of the first days, planned in the first slot of its window with plain and with risk-aware costs."""
    rows, best = [], None
    depot = api.city().depot
    for day in range(days):
        cond, changed, saved, longer = risk_costs.day_conditions(day), 0, [], []
        ps = parcels.generate("daily", day)
        for p in ps:
            m = api.CostModel(risk=risk_costs.risk_layer(cond, p.first))
            plain, aware = api.leg(depot, p.dest), api.leg(depot, p.dest, model=m)
            if not (plain.ok and aware.ok):
                continue
            a, b = plain.cells(depot, p.dest), aware.cells(depot, p.dest, m)
            if a == b:
                continue
            ra, rb = api.route_cost(a, m), api.route_cost(b, m)
            if rb < ra - 1e-9:                                         # really cheaper once risk is priced in (not a tie)
                changed += 1
                saved.append(100 * (ra - rb) / ra)
                longer.append(aware.burn - plain.burn)
                if best is None or saved[-1] > best["saved"]:
                    best = {"saved": saved[-1], "day": day, "p": p, "cond": cond, "a": a, "b": b, "ra": ra, "rb": rb, "ta": plain.burn, "tb": aware.burn}
        rows.append({"day": day, "weather": W.STATES["weather"][cond.weather], "zones with an event": sum(cond.event.values()),
                     "drives": len(ps), "routes changed by risk": changed, "risk-weighted cost saved % (mean)": f"{np.mean(saved):.1f}" if saved else "-",
                     "extra travel (mean)": f"{np.mean(longer):.1f}" if longer else "-"})
    return pd.DataFrame(rows), best


def network_figure(net):
    p = plt()
    fig, ax = p.subplots(figsize=(8, 4.4))
    pos = {"rush_hour": (0, 2.2), "public_event": (0, 1.1), "weather": (0, 0), "congestion": (2.4, 1.6), "driver_fatigue": (2.4, -0.2), "delay": (4.8, 0.8)}
    for n in W.NODES:
        for q in PARENTS[n]:
            ax.annotate("", xy=pos[n], xytext=pos[q], arrowprops=dict(arrowstyle="-|>", lw=1.4, color="#444444", shrinkA=44, shrinkB=46))
    for n, (x, y) in pos.items():
        root = not PARENTS[n]
        sub = ", ".join(f"{s} {v:.2f}" for s, v in zip(W.STATES[n], net.cpt[n])) if root else f"{net.cpt[n].size // len(W.STATES[n])} parent rows"
        ax.text(x, y, f"{n}\n{sub}", ha="center", va="center", fontsize=8,
                bbox=dict(boxstyle="round,pad=0.5", fc="#dbe9f6" if root else "#fde2c8" if n != "delay" else "#f6c9c9", ec="#444444"))
    ax.set_xlim(-1.1, 5.7)
    ax.set_ylim(-0.7, 2.8)
    ax.axis("off")
    ax.set_title(f"Delivery-risk network (tables counted from {net.n_runs} simulated runs)", fontsize=10)
    return fig


def sampling_figure(raw):
    p = plt()
    fig, ax = p.subplots(figsize=(7.5, 3.4))
    qs = [q for q, *_ in QUERIES]
    for k, n in enumerate((1000, 100_000)):
        ax.bar(np.arange(len(qs)) + 0.4 * k, [np.mean(raw[q, n]) for q in qs], 0.38, label=f"{n:,} samples", color=("#ff7f0e", "#1f77b4")[k])
    ax.set_yscale("log")
    ax.set_xticks(np.arange(len(qs)) + 0.2)
    ax.set_xticklabels([q.split(" ")[0] for q in qs])
    ax.set_ylabel("mean absolute error (log scale)", fontsize=8)
    ax.set_title("Rejection sampling against the exact answer", fontsize=10)
    ax.legend(fontsize=8)
    return fig


def route_figure(b):
    p = plt()
    fig, ax = p.subplots(figsize=(8.6, 8.2))
    base_map(ax, show_segments=False)
    s, size = b["p"].first, city.ZONE_SIZE
    for z in city.zones():
        q = b["cond"].p_delay(z, s)
        ax.add_patch(p.Rectangle((z[1] * size - 0.5, z[0] * size - 0.5), size, size, fc="red", ec="black", lw=0.6, alpha=0.05 + 0.4 * q, zorder=3))
        ax.text(z[1] * size, z[0] * size + 0.4, f"{q:.2f}", fontsize=7, weight="bold", zorder=9)
    for cells, col, lab in ((b["a"], "#1f4e9c", f"plain route: travel {b['ta']:g}, risk-weighted {b['ra']:.0f}"),
                            (b["b"], "#d62728", f"risk-aware route: travel {b['tb']:g}, risk-weighted {b['rb']:.0f}")):
        ax.plot([c[1] for c in cells], [c[0] for c in cells], "-", color=col, lw=3, alpha=0.8, label=lab, zorder=6)
    ax.scatter([b["p"].dest[1]], [b["p"].dest[0]], marker="*", s=300, c="#8e44ad", edgecolors="black", zorder=8)
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.04), ncol=2, fontsize=8)
    ax.set_title(f"Day {b['day']}, slot {s}, parcel {b['p'].pid}: risk changes the route\n(red = P(delay) of each 7x7 zone given what the tower knows)", fontsize=9)
    return fig


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    a = ap.parse_args(argv)
    banner("Task 3: delivery risk (Bayesian network)")
    out, t0, net = out_dir(a.quick), time.perf_counter(), learned()
    save_table(out, "T3_cpts", f"Probability tables counted from {net.n_runs} simulated runs (Laplace +1)", cpt_table(net),
               "`runs` = simulated runs with that parent combination.")
    save_table(out, "T3_cpt_error", "Mean absolute error of the counted tables against the simulator's hidden probabilities", cpt_error_table(3 if a.quick else 10),
               f"The project uses {N_RUNS} runs (the task asks for at least 2,000).")
    q = query_table()
    save_table(out, "T3_queries", "Exact answers (pgmpy, variable elimination, our tables)", q,
               "Q4a -> Q4b is explaining away: rush hour already explains the jam, so an event becomes less likely.")
    print(q.to_string(index=False))
    s, raw = sampling_table(5 if a.quick else 30)
    save_table(out, "T3_sampling_vs_exact", f"Our rejection sampling against exact inference ({5 if a.quick else 30} repetitions)", s)
    print(s.to_string(index=False))
    r, best = route_changes(3 if a.quick else 10)
    note = ("No route changed on these days." if best is None else
            f"Example in figure T3_route_change: day {best['day']}, parcel {best['p'].pid} at {best['p'].dest}, slot {best['p'].first}. The plain route travels {best['ta']:g} "
            f"(risk-weighted {best['ra']:.0f}); the risk-aware route travels {best['tb']:g} (risk-weighted {best['rb']:.0f}).")
    save_table(out, "T3_route_changes", f"Depot-to-parcel drives whose route changes with cost c(1 + {PROJECT.risk_lambda} P(delay))", r, note)
    print(r.to_string(index=False), "\n" + note)
    save_fig(network_figure(net), out, "T3_network.png")
    save_fig(sampling_figure(raw), out, "T3_sampling_error.png")
    if best:
        save_fig(route_figure(best), out, "T3_route_change.png")
    print(f"Task 3 done in {time.perf_counter() - t0:.0f} s -> {out}")
    print(C.stamp())


if __name__ == "__main__":
    main()

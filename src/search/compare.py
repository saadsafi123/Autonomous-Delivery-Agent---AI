"""Part B comparison of all six algorithms.  `python -m src.search.compare`

Two problems, always named in the output:
  FULL     3 stops + all three twists + fuel   (the real instance)
  REDUCED  1 stop, start N moves away, fuel rule off (so DLS / IDS can finish)
ONE cap setting is used for every algorithm; a run that hits it is reported as
"did not finish within cap", the cap is never tuned per algorithm.

Writes report/tables/B_algorithm_comparison.{csv,md}, B_ids_scaling.{csv,md} and
report/figures/B_algorithm_comparison.png, B_ids_scaling.png, all carrying the group stamp.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from src import config as C
from src.search.astar import astar
from src.search.bfs import bfs
from src.search.common import measure
from src.search.dfs_dls import dls
from src.search.greedy import greedy
from src.search.ids import ids
from src.search.placeholder import manhattan_min_cost
from src.search.problem import DeliveryProblem, reduced_problem
from src.search.ucs import ucs

CAP_NODES = 300_000
CAP_SECONDS = 60.0
REDUCED_MOVES = 10
SCALING_MOVES = (4, 6, 8, 10, 12, 14, 16, 18, 20)
ROOT = Path(__file__).resolve().parents[2]
ORDER = ["BFS", "DLS", "IDS", "UCS", "Greedy", "A*"]


def run_all_algorithms(problem, dls_limit, caps=None):
    """Run the six algorithms on one problem. Returns {name: SearchResult} (with peak memory)."""
    caps = caps or {"max_nodes": CAP_NODES, "max_seconds": CAP_SECONDS}
    h = manhattan_min_cost(problem)
    return {
        "BFS": measure(bfs, problem, **caps),
        "DLS": measure(dls, problem, dls_limit, **caps),
        "IDS": measure(ids, problem, **caps),
        "UCS": measure(ucs, problem, **caps),
        "Greedy": measure(greedy, problem, h, **caps),
        "A*": measure(astar, problem, h, **caps),
    }


def _rows(label, results, dls_limit):
    best = results["UCS"].cost if results["UCS"].solved else None
    rows = []
    for name in ORDER:
        r = results[name]
        note = ""
        if name == "DLS":
            note = f"depth limit {dls_limit}"
        if r.hit_cap:
            note = (note + "; " if note else "") + f"did not finish within cap ({CAP_NODES:,} nodes / {CAP_SECONDS:.0f} s)"
        if name == "IDS" and r.solved:
            note = f"found at depth {r.extra['depth']}, {len(r.extra['iterations'])} iterations"
        if name == "IDS" and r.hit_cap:
            note += f"; stopped while searching depth {r.extra['depth']} (a solution needs {dls_limit} moves)"
        rows.append({
            "problem": label, "algorithm": name, "status": r.status, "cost": r.cost, "moves": r.moves,
            "cost_gap_pct": None if (best is None or r.cost is None) else 100 * (r.cost - best) / best,
            "expanded": r.expanded, "generated": r.generated, "time_s": r.runtime,
            "peak_mem_kb": r.peak_memory_kb, "peak_stored_nodes": r.peak_stored, "note": note,
        })
    return rows


def run_comparison():
    full = DeliveryProblem.from_config()
    full_bfs = bfs(full)                                   # DLS limit = fewest moves that can work
    full_limit = full_bfs.moves
    full_res = run_all_algorithms(full, full_limit)
    red = reduced_problem(n_moves=REDUCED_MOVES)
    red_res = run_all_algorithms(red, REDUCED_MOVES)
    df = pd.DataFrame(_rows("FULL: 3 stops, 3 twists + fuel", full_res, full_limit) +
                      _rows(f"REDUCED: 1 stop, start {REDUCED_MOVES} moves away, no fuel rule", red_res, REDUCED_MOVES))
    return df, {"full": full_res, "reduced": red_res, "reduced_problem": red}


def run_scaling():
    """IDS vs BFS vs UCS vs A* on reduced problems of growing solution depth."""
    rows = []
    for k in SCALING_MOVES:
        try:
            q = reduced_problem(n_moves=k)
        except ValueError:
            continue
        h = manhattan_min_cost(q)
        caps = {"max_nodes": CAP_NODES, "max_seconds": CAP_SECONDS}
        for name, r in (("IDS", measure(ids, q, **caps)), ("BFS", measure(bfs, q, **caps)),
                        ("UCS", measure(ucs, q, **caps)), ("A*", measure(astar, q, h, **caps))):
            rows.append({"moves_to_stop": k, "algorithm": name, "status": r.status, "cost": r.cost,
                         "moves": r.moves, "expanded": r.expanded, "time_s": r.runtime,
                         "peak_mem_kb": r.peak_memory_kb, "peak_stored_nodes": r.peak_stored})
    return pd.DataFrame(rows)


# ------------------------------------------------------------------------------ output
def _fmt(v, spec=""):
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return "-"
    return format(v, spec)


def save_tables(df, scaling, out=None):
    out = Path(out) if out else ROOT / "report"
    (out / "tables").mkdir(parents=True, exist_ok=True)
    s = C.stamp()
    for name, frame in (("B_algorithm_comparison", df), ("B_ids_scaling", scaling)):
        with open(out / "tables" / f"{name}.csv", "w", encoding="utf8", newline="") as f:
            f.write(f"# {s}\n")
            frame.to_csv(f, index=False, float_format="%.4f")
    L = [f"**{s}**", "", f"Instance {C.INSTANCE.instance_id}. One cap for every algorithm: {CAP_NODES:,} node expansions "
         f"or {CAP_SECONDS:.0f} s. Simple heuristic for A*/Greedy: 5 x Manhattan distance to the farthest "
         "undelivered stop (= baseline 2; our own heuristic is in the table B_heuristic_comparison). Peak memory = tracemalloc peak of a second identical run.", ""]
    for prob, g in df.groupby("problem", sort=False):
        L += [f"### {prob}", "",
              "| algorithm | status | cost | gap vs UCS | moves | expanded | generated | time (s) | peak mem (KB) | peak stored | note |",
              "|---|---|---|---|---|---|---|---|---|---|---|"]
        for r in g.itertuples():
            gap = "-" if pd.isna(r.cost_gap_pct) else f"{r.cost_gap_pct:+.1f}%"
            status = "did not finish (cap)" if r.status in ("cap_nodes", "cap_time") else r.status
            L.append(f"| {r.algorithm} | {status} | {_fmt(r.cost, 'g')} | {gap} | {_fmt(r.moves, '.0f')} | {r.expanded:,} | "
                     f"{r.generated:,} | {r.time_s:.2f} | {_fmt(r.peak_mem_kb, ',.0f')} | {r.peak_stored_nodes:,} | {r.note} |")
        L.append("")
    L += ["### Scaling on reduced problems (1 stop, fuel rule off)", "",
          "| moves to stop | algorithm | status | cost | moves | expanded | time (s) | peak mem (KB) | peak stored |",
          "|---|---|---|---|---|---|---|---|---|"]
    for r in scaling.itertuples():
        status = "did not finish (cap)" if r.status in ("cap_nodes", "cap_time") else r.status
        L.append(f"| {r.moves_to_stop} | {r.algorithm} | {status} | {_fmt(r.cost, 'g')} | {_fmt(r.moves, '.0f')} | "
                 f"{r.expanded:,} | {r.time_s:.3f} | {_fmt(r.peak_mem_kb, ',.0f')} | {r.peak_stored_nodes:,} |")
    (out / "tables" / "B_algorithm_comparison.md").write_text("\n".join(L) + "\n", encoding="utf8")
    return out


def save_figures(df, scaling, out=None):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    out = Path(out) if out else ROOT / "report"
    (out / "figures").mkdir(parents=True, exist_ok=True)
    s = C.stamp()
    blue, orange, grey = "#0072B2", "#D55E00", "#999999"

    probs = list(df["problem"].unique())
    fig, axes = plt.subplots(len(probs), 2, figsize=(12, 3.6 * len(probs)), squeeze=False)
    for row, prob in enumerate(probs):
        g = df[df["problem"] == prob].set_index("algorithm").loc[ORDER]
        capped = g["status"].isin(["cap_nodes", "cap_time"])
        colors = [orange if c else blue for c in capped]
        ax = axes[row][0]
        ax.barh(ORDER, g["expanded"], color=colors)
        ax.set_xscale("log")
        ax.invert_yaxis()
        ax.set_xlabel("nodes expanded (log)")
        ax.set_title(prob.split(":")[0] + " problem: work done", fontsize=10)
        for i, (name, rr) in enumerate(g.iterrows()):
            tag = "  did not finish (cap)" if capped[name] else ""
            ax.text(rr["expanded"], i, f" {int(rr['expanded']):,}{tag}", va="center", fontsize=8)
        ax.set_xlim(right=g["expanded"].max() * 40)
        ax2 = axes[row][1]
        costs = [None if pd.isna(c) else c for c in g["cost"]]
        ax2.barh(ORDER, [c or 0 for c in costs], color=[grey if c is None else blue for c in costs])
        ax2.invert_yaxis()
        ax2.set_xlabel("solution cost (all twists included)")
        ax2.set_title(prob.split(":")[0] + " problem: solution quality", fontsize=10)
        best = g.loc["UCS", "cost"]
        if not pd.isna(best):
            ax2.axvline(best, color="black", ls="--", lw=1)
        for i, name in enumerate(ORDER):
            c, m = g.loc[name, "cost"], g.loc[name, "moves"]
            txt = (" did not finish (cap)" if capped[name] else " no solution") if pd.isna(c)                 else f" cost {c:g}, {int(m)} moves"
            ax2.text(0 if pd.isna(c) else c, i, txt, va="center", fontsize=8)
        ax2.set_xlim(right=(0 if pd.isna(best) else best) * 1.6)
    fig.suptitle(f"Instance {C.INSTANCE.instance_id}: six search algorithms "
                 "(orange = did not finish within cap; dashed = optimal cost)", fontsize=11)
    fig.text(0.5, 0.005, s, ha="center", fontsize=8)
    fig.tight_layout(rect=(0, 0.02, 1, 0.96))
    fig.savefig(out / "figures" / "B_algorithm_comparison.png", dpi=150)
    plt.close(fig)

    fig, (a1, a2) = plt.subplots(1, 2, figsize=(11, 4.6))
    styles = {"IDS": (orange, "o"), "BFS": (blue, "s"), "UCS": ("#009E73", "^"), "A*": ("#CC79A7", "D")}
    for name, (colr, mk) in styles.items():
        g = scaling[(scaling["algorithm"] == name) & (scaling["status"] == "solved")]
        a1.plot(g["moves_to_stop"], g["expanded"], marker=mk, color=colr, label=name)
        a2.plot(g["moves_to_stop"], g["peak_stored_nodes"], marker=mk, color=colr, label=name)
    for a, ylabel, title in ((a1, "nodes expanded", "Time: IDS re-expands shallow levels"),
                             (a2, "peak nodes held in memory", "Memory: IDS grows with depth, not with the space")):
        a.set_yscale("log")
        a.set_xlabel("solution depth (moves)")
        a.set_ylabel(ylabel)
        a.set_title(title, fontsize=10)
        a.grid(alpha=0.3, which="both")
        a.legend()
    fig.suptitle("Reduced problems (1 stop, fuel rule off): IDS vs BFS, UCS, A*", fontsize=11)
    fig.text(0.5, 0.01, s, ha="center", fontsize=8)
    fig.tight_layout(rect=(0, 0.04, 1, 0.95))
    fig.savefig(out / "figures" / "B_ids_scaling.png", dpi=150)
    plt.close(fig)
    return out


def main(argv=None):
    import argparse
    global CAP_NODES, CAP_SECONDS, SCALING_MOVES
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true", help="lower caps and fewer scaling depths; writes to report/quick/")
    a = ap.parse_args(argv)
    out = ROOT / "report" / "quick" if a.quick else None
    if a.quick:
        CAP_NODES, CAP_SECONDS, SCALING_MOVES = 60_000, 10.0, (4, 8, 12)
    print(C.stamp())
    table, extras = run_comparison()
    print(table.drop(columns=["note"]).to_string(index=False, float_format=lambda x: f"{x:.2f}"))
    scale = run_scaling()
    print(scale.to_string(index=False, float_format=lambda x: f"{x:.3f}"))
    print("saved", save_tables(table, scale, out), save_figures(table, scale, out))
    print(C.stamp())


if __name__ == "__main__":
    main()

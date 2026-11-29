"""World model: the grid as a NumPy array and the terrain cost map (Part A).

cost_map[r, c] = cost of ENTERING cell (r, c); blocked cells are np.inf (impassable).
Two implementations that must give identical arrays:
  cost_map_vec   - vectorised NumPy, no Python loops
  cost_map_loop  - pure-Python double loop (the "naive" version used for the benchmark)

`python -m src.world` runs the benchmark and writes a stamped table + plot.
"""
from __future__ import annotations

import statistics
import time
from pathlib import Path

import numpy as np

from src import config as C

IMPASSABLE = np.inf
ROOT = Path(__file__).resolve().parents[1]


def load_grid() -> np.ndarray:
    """The instance grid (codes 0=road 1=grass 2=mud 3=ford, -1=blocked), from load_instance."""
    return C.load_instance().grid


def cost_table(terrain_cost: dict | None = None) -> np.ndarray:
    """Lookup array: index = terrain code, value = cost. e.g. [5, 7, 8, 9]."""
    tc = terrain_cost or C.INSTANCE.terrain_cost
    return np.array([tc[C.TERRAIN_NAMES[code]] for code in sorted(C.TERRAIN_NAMES)], dtype=np.float64)


def cost_map_vec(grid: np.ndarray, table: np.ndarray | None = None) -> np.ndarray:
    """Vectorised: one fancy-indexing lookup + one np.where, no loops.

    The index is clipped to 0 for blocked cells ONLY to keep the lookup legal
    (-1 would silently pick the last table entry); np.where then overwrites them with inf.
    """
    table = cost_table() if table is None else table
    free = grid >= 0
    return np.where(free, table[np.where(free, grid, 0)], IMPASSABLE)


def cost_map_loop(grid, table=None) -> np.ndarray:
    """Pure-Python double loop producing exactly the same array as cost_map_vec."""
    table = cost_table() if table is None else table
    table = [float(x) for x in table]
    rows, cols = len(grid), len(grid[0])
    out = []
    for r in range(rows):
        row = []
        for c in range(cols):
            code = int(grid[r][c])
            row.append(IMPASSABLE if code < 0 else table[code])
        out.append(row)
    return np.array(out, dtype=np.float64)


def passable_mask(grid: np.ndarray) -> np.ndarray:
    return grid >= 0


def synthetic_grid(n: int, seed_tag: str | None = None, density: float = 0.256) -> np.ndarray:
    """n x n grid with the same terrain mix as the real one, seeded from the CMS IDs."""
    rng = C.derived_rng(seed_tag or f"bench_grid:{n}")
    g = rng.choice(4, size=(n, n), p=[0.4, 0.3, 0.2, 0.1]).astype(np.int8)
    g[rng.random((n, n)) < density] = -1
    return g


# ------------------------------- benchmark ---------------------------------------------
def _time_per_call(fn, arg, target_seconds=0.02, repeats=15, max_inner=2000):
    """Median/spread of seconds per call. A sample times `inner` calls (so tiny functions
    are measurable), `inner` chosen so one sample takes about `target_seconds`."""
    t0 = time.perf_counter()
    fn(arg)
    one = max(time.perf_counter() - t0, 1e-9)
    inner = int(min(max_inner, max(1, target_seconds / one)))
    samples = []
    for _ in range(repeats):
        t = time.perf_counter()
        for _ in range(inner):
            fn(arg)
        samples.append((time.perf_counter() - t) / inner)
    samples.sort()
    q = statistics.quantiles(samples, n=4)
    return {"median": statistics.median(samples), "min": samples[0], "max": samples[-1],
            "q1": q[0], "q3": q[2], "inner": inner}


def run_benchmark(sizes=(34, 64, 128, 256, 512, 1024), repeats=15) -> "pd.DataFrame":
    """Time both builders. Size 34 is the REAL instance grid; the others are synthetic.
    Every row first checks both versions return the identical array."""
    import pandas as pd
    table = cost_table()
    rows = []
    for n in sizes:
        grid = load_grid() if n == C.INSTANCE.n else synthetic_grid(n)
        py_grid = grid.tolist()                      # the loop version gets plain lists
        assert np.array_equal(cost_map_vec(grid, table), cost_map_loop(py_grid, table))
        vec = _time_per_call(lambda g: cost_map_vec(g, table), grid, repeats=repeats)
        # fewer repeats for the huge slow loop case, it is already very stable there
        loop = _time_per_call(lambda g: cost_map_loop(g, table), py_grid,
                              repeats=repeats if n <= 256 else 5)
        rows.append({
            "grid": f"{n}x{n}" + (" (real)" if n == C.INSTANCE.n else ""), "cells": n * n,
            "loop_ms_median": loop["median"] * 1e3, "loop_ms_iqr": (loop["q3"] - loop["q1"]) * 1e3,
            "vec_ms_median": vec["median"] * 1e3, "vec_ms_iqr": (vec["q3"] - vec["q1"]) * 1e3,
            "speedup_median": loop["median"] / vec["median"],
            "speedup_range": f"{loop['min'] / vec['max']:.0f}-{loop['max'] / vec['min']:.0f}",
        })
    return pd.DataFrame(rows)


def save_benchmark(df, out_dir: Path | None = None):
    """Write report/tables/A_world_benchmark.{csv,md} and report/figures/A_world_benchmark.png.
    Every file carries the group stamp."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    out = Path(out_dir) if out_dir else ROOT / "report"
    (out / "tables").mkdir(parents=True, exist_ok=True)
    (out / "figures").mkdir(parents=True, exist_ok=True)
    s = C.stamp()

    with open(out / "tables" / "A_world_benchmark.csv", "w", encoding="utf8", newline="") as f:
        f.write(f"# {s}\n")
        df.to_csv(f, index=False, float_format="%.4f")
    lines = [f"**{s}**", "", "Cost-map build time, median of repeated runs (IQR = spread), ms.", "",
             "| grid | cells | loop ms (IQR) | vectorised ms (IQR) | speed-up (median) | speed-up range |",
             "|---|---|---|---|---|---|"]
    for r in df.itertuples():
        lines.append(f"| {r.grid} | {r.cells} | {r.loop_ms_median:.3f} ({r.loop_ms_iqr:.3f}) | "
                     f"{r.vec_ms_median:.4f} ({r.vec_ms_iqr:.4f}) | {r.speedup_median:.0f}x | {r.speedup_range} |")
    (out / "tables" / "A_world_benchmark.md").write_text("\n".join(lines) + "\n", encoding="utf8")

    fig, (a1, a2) = plt.subplots(1, 2, figsize=(11, 4.6))
    blue, orange = "#0072B2", "#D55E00"           # colour-blind safe pair
    for col, lab, colr in (("loop_ms", "pure-Python loop", orange), ("vec_ms", "vectorised NumPy", blue)):
        med, iqr = df[col + "_median"], df[col + "_iqr"]
        a1.errorbar(df["cells"], med, yerr=iqr / 2, marker="o", label=lab, color=colr, capsize=3)
    a1.set(xscale="log", yscale="log", xlabel="grid cells", ylabel="time per build (ms)",
           title="Cost-map build time (median, IQR bars)")
    a1.legend()
    a1.grid(alpha=0.3, which="both")
    a2.plot(df["cells"], df["speedup_median"], marker="o", color=blue)
    for x, y in zip(df["cells"], df["speedup_median"]):
        a2.annotate(f"{y:.0f}x", (x, y), textcoords="offset points", xytext=(0, 7), ha="center", fontsize=8)
    a2.set(xscale="log", xlabel="grid cells", ylabel="speed-up (loop / vectorised)", title="Speed-up")
    a2.set_ylim(bottom=0)
    a2.grid(alpha=0.3)
    fig.suptitle(f"Instance {C.INSTANCE.instance_id}: cost-map benchmark (34x34 is the real grid)", fontsize=11)
    fig.text(0.5, 0.01, s, ha="center", fontsize=8)
    fig.tight_layout(rect=(0, 0.04, 1, 0.95))
    fig.savefig(out / "figures" / "A_world_benchmark.png", dpi=150)
    plt.close(fig)
    return out


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true", help="three sizes, fewer repeats; writes to report/quick/")
    a = ap.parse_args(argv)
    print(C.stamp())
    result = run_benchmark((34, 64, 128), 5) if a.quick else run_benchmark()
    print(result.to_string(index=False, float_format=lambda x: f"{x:.4f}"))
    print("saved to", save_benchmark(result, ROOT / "report" / "quick" if a.quick else None))
    print(C.stamp())


if __name__ == "__main__":
    main()

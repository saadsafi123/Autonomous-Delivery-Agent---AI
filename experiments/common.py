"""Small shared helpers for the experiment scripts: statistics, stamped tables and figures."""
from __future__ import annotations

import math
from pathlib import Path

import pandas as pd

from src import config as C
from src.game.game_experiments import mean_ci, wilson          # same CI code as every earlier Part (do not duplicate)

ROOT = Path(__file__).resolve().parents[1]


def out_dir(quick):
    return ROOT / "report" / ("quick" if quick else "")


def fmt_ci(xs, spec=".1f"):
    """'mean ± half-width' for a list of numbers; '-' if empty."""
    xs = [x for x in xs if x is not None and not (isinstance(x, float) and math.isnan(x))]
    if not xs:
        return "-"
    m, h = mean_ci(xs)
    return f"{m:{spec}}" if math.isnan(h) else f"{m:{spec}} ± {h:{spec}}"


def fmt_rate(k, n):
    lo, hi = wilson(k, n)
    return f"{k}/{n} = {100 * k / n:.0f}% [{100 * lo:.0f}, {100 * hi:.0f}]" if n else "-"


def md_table(frame):
    cols = list(frame.columns)
    head = "| " + " | ".join(map(str, cols)) + " |\n|" + "---|" * len(cols) + "\n"
    return head + "".join("| " + " | ".join(str(v) for v in r) + " |\n" for r in frame.itertuples(index=False))


def save_table(out, name, title, frame, note=""):
    """CSV (first line = stamp) and Markdown (stamp on top) in <out>/tables."""
    (out / "tables").mkdir(parents=True, exist_ok=True)
    with open(out / "tables" / f"{name}.csv", "w", encoding="utf8", newline="") as f:
        f.write(f"# {C.stamp()}\n")
        frame.to_csv(f, index=False, float_format="%.4f")
    (out / "tables" / f"{name}.md").write_text(f"{C.stamp()}\n\n**{title}**\n\n{md_table(frame)}\n{note}\n", encoding="utf-8")


def save_fig(fig, out, name):
    import matplotlib.pyplot as plt
    (out / "figures").mkdir(parents=True, exist_ok=True)
    fig.text(0.5, 0.005, C.stamp(), ha="center", fontsize=6)
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    fig.savefig(out / "figures" / name, dpi=150)
    plt.close(fig)


def plt():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as p
    return p

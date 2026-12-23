"""Where the outputs go, and the stamped writers for tables and figures (taken over from the OEL).

    report/tables/T<task>_<content>.{csv,md}     full runs
    report/figures/T<task>_<content>.png
    report/quick/...                             --quick runs (smaller, for development)
    report/viva/...                              --viva runs (live parameter change)
Task prefixes: T0 = shared foundation (city, parcels), T1 rival, T2 CSP, T3 risk, T4 integrated system.
"""
from __future__ import annotations

import math

from src import config as C
from src.game.game_experiments import mean_ci, wilson          # the confidence intervals of the OEL

ROOT = C.ROOT
REPORT = ROOT / "report"


def out_dir(quick: bool = False, viva: bool = False):
    d = REPORT / ("viva" if viva else "quick" if quick else "")
    (d / "tables").mkdir(parents=True, exist_ok=True)
    (d / "figures").mkdir(parents=True, exist_ok=True)
    return d


def banner(title: str):
    """Console header: the stamp is printed on every console output (spec §3.3)."""
    print(C.stamp())
    print(f"== {title}")


# ------------------------------------------------------------------ numbers with intervals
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


# ------------------------------------------------------------------ stamped tables and figures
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


def plt():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as p
    return p


def save_fig(fig, out, name):
    (out / "figures").mkdir(parents=True, exist_ok=True)
    fig.text(0.5, 0.005, C.stamp(), ha="center", fontsize=6)
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    fig.savefig(out / "figures" / name, dpi=150)
    plt().close(fig)

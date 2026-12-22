"""Where project outputs go, and the stamped writers (reused from the OEL's experiments/common.py, not duplicated).

    report/project/tables/T<task>_<content>.{csv,md}     full runs
    report/project/figures/T<task>_<content>.png
    report/project/quick/...                             --quick runs (smaller, for development)
    report/project/viva/...                              --viva runs (live parameter change)
Task prefixes: T0 = shared foundation (city, parcels), T1 rival, T2 CSP, T3 risk, T4 integrated system.
"""
from __future__ import annotations

from experiments.common import fmt_ci, fmt_rate, md_table, plt, save_fig, save_table  # noqa: F401  (re-exported)
from src import config as C

ROOT = C.ROOT
PROJECT_REPORT = ROOT / "report" / "project"


def out_dir(quick: bool = False, viva: bool = False):
    d = PROJECT_REPORT / ("viva" if viva else "quick" if quick else "")
    (d / "tables").mkdir(parents=True, exist_ok=True)
    (d / "figures").mkdir(parents=True, exist_ok=True)
    return d


def banner(title: str):
    """Console header: the stamp is printed on every console output (spec §3.3)."""
    print(C.stamp())
    print(f"== {title}")

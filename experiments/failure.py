"""Failure-analysis summary table (Part E).   `python -m experiments.failure [--quick]`

Counts, from the tables the other sections wrote, how often each known failure mode happened:
  fuel stranding, rival standoffs, IDS / DLS hitting the caps, weighted A* returning a worse plan, LLM wrong-tool and invented-argument
  runs, ignored constraints, and validator misses (fault injection).
It only READS tables (report/tables or report/quick/tables) and writes report/tables/E_failure_summary.{csv,md}; the
explanations (why, what would fix it, what the experiments do not show) are in docs/oel/part_e_failure_analysis.md.
Missing inputs are reported as 'not available' (for example in a --only run).
"""
from __future__ import annotations

import argparse

import pandas as pd

from experiments.common import out_dir, save_table
from src import config as C


def _read(out, name):
    p = out / "tables" / f"{name}.csv"
    return pd.read_csv(p, comment="#") if p.exists() else None


def _frac(a, b):
    return f"{a} of {b}"


def rows_for(out):
    rows = []

    def add(mode, source, text):
        rows.append({"failure mode": mode, "how often": text, "source table": source})

    # fuel stranding and standoffs: Part C scenario games
    g = _read(out, "E_game_scenarios_games")
    if g is not None:
        for slip in sorted(g.slip.unique()):
            d = g[(g.slip == slip) & (g.agent == "game agent")]
            nf = int(d.paired_cause.eq("fuel").sum())
            nb = int((~d.base_ok).sum())
            add(f"fuel stranding, slip {slip} (game agent, {len(d)} games over 2 patience values)", "E_game_scenarios_games",
                f"{_frac(nf, len(d))} paired losses are fuel; {nb} of them already strand without the rival")
        st = g[g.paired_cause == "standoff"]
        add("rival standoff (waits >= 30% of turns)", "E_game_scenarios_games", f"{len(st)} of {len(g)} games (stay 0: {int((st.stay == 0).sum())}, stay 2: {int((st.stay == 2).sum())})")
    else:
        add("fuel stranding / standoff", "E_game_scenarios_games", "not available")
    p = _read(out, "C_paired_outcomes")
    if p is not None:
        d = p[(p.agent == "game agent") & (p.rival_max_stay == 2)]
        add("fuel stranding in the baseline (no rival), assigned instance, 30 seeds", "C_paired_outcomes",
            "; ".join(f"slip {r.slip:g}: {int(r.baseline_failed)}/30" for r in d.itertuples()))

    # IDS / DLS caps
    c = _read(out, "B_algorithm_comparison")
    if c is not None:
        for algo in ("DLS", "IDS"):
            d = c[c.algorithm == algo]
            capped = d[d.status.str.startswith("cap")]
            add(f"{algo} hits the cap", "B_algorithm_comparison", f"{len(capped)} of {len(d)} problems ({', '.join(capped.problem.str.split(':').str[0])})")
    b = _read(out, "E_scenario_experiments_runs")
    if b is not None:
        for algo in ("UCS", "A* baseline 1", "A* baseline 2", "Greedy (own h)"):
            d = b[b.algorithm == algo]
            add(f"{algo} did not finish within cap (scenario study)", "E_scenario_experiments_runs", f"{int((d.status != 'solved').sum())} of {len(d)} scenarios")
        w = b[b.algorithm == "Weighted A* w=1.5 (own h)"]
        gap = w.gap_pct.dropna()
        add("weighted A* (w = 1.5) returns a worse plan (scenario study)", "E_scenario_experiments_runs",
            f"{int((gap > 1e-9).sum())} of {len(w)} scenarios; mean gap over all {gap.mean():.2f}%, max {gap.max():.1f}%")
        gr = b[b.algorithm == "Greedy (own h)"].gap_pct.dropna()
        add("Greedy returns a worse plan (scenario study)", "E_scenario_experiments_runs", f"{int((gr > 1e-9).sum())} of {len(gr)} finished scenarios; max {gr.max():.1f}%")
    w3 = _read(out, "B_weighted_astar_gap")
    if w3 is not None:
        sc = w3.groupby("scenario").gap_pct.max()
        add("weighted A* worse plan, hand-picked scenarios (w in 1.5/2/3/5)", "B_weighted_astar_gap",
            f"{int((sc > 1e-9).sum())} of {len(sc)} scenarios for some w; largest gap {w3.gap_pct.max():.1f}%")

    # LLM
    v = _read(out, "D_validator_on_vs_off")
    if v is not None:
        for r in v.itertuples():
            add(f"LLM dispatcher, validator {r.validator}: wrong tool / invented argument / ignored constraint", "D_validator_on_vs_off",
                f"{r._5} / {r._3} / {r._4} runs of 20 (success {r.success})")
    f = _read(out, "D_validator_fault_injection")
    if f is not None:
        tot = f.injected.sum()
        caught = sum(int(str(x).split("/")[0]) for x in f["caught by validator"] if "/" in str(x))
        add("validator misses (fault injection, controlled)", "D_validator_fault_injection", f"{tot - caught} of {tot} injected faults not caught ({caught} caught)")
    return rows


DOC = C.ROOT / "docs" / "oel" / "part_e_failure_analysis.md"
BEGIN, END = "<!-- BEGIN GENERATED (experiments/failure.py rewrites this block) -->", "<!-- END GENERATED -->"


def write_doc_block(df):
    """Put the current counts into the marked block at the end of docs/oel/part_e_failure_analysis.md (full runs only)."""
    from experiments.common import md_table
    text = DOC.read_text(encoding="utf-8")
    block = "\n".join([BEGIN, "## Current counts (generated by `python run_all.py`, section `failure`)", "", md_table(df), END])
    i, j = text.index(BEGIN), text.index(END) + len(END)
    DOC.write_text(text[:i] + block + text[j:], encoding="utf-8")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    a = ap.parse_args(argv)
    out = out_dir(a.quick)
    print(C.stamp())
    rows = rows_for(out)
    df = pd.DataFrame(rows)
    if not a.quick:
        write_doc_block(df)
    save_table(out, "E_failure_summary", "Failure modes and how often they happened", df,
               "Counts come from the other sections' tables; why they happen and what would fix them: docs/oel/part_e_failure_analysis.md.")
    print(df.to_string(index=False))
    print(C.stamp())


if __name__ == "__main__":
    main()

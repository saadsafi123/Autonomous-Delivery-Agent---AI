"""ONE command that reproduces every table and figure of the report, seeded from the four CMS IDs.

  python run_all.py                       full run (every Part's generator, 30+ scenarios)      -> report/tables, report/figures
  python run_all.py --quick               reduced seeds / scenarios / caps, a few minutes         -> report/quick/...
  python run_all.py --project-only [--quick]  only the semester project (t0_ ... t5_ sections)            -> report/project/... (15-30 min)
  python run_all.py --viva-project [changes]  rerun the project for ONE changed parameter in under 5 minutes (see src/project/viva.py)
  python run_all.py --only b_search,c_game    only some sections (comma separated; --list shows the names)
  python run_all.py --viva [overrides]    the live-viva mode: plan + algorithm comparison + a short game batch for ONE changed
                                          parameter set; must finish in under 5 minutes, the runtime is measured and printed.
      overrides: --slip 0.5  --stops "27,23;14,24;21,24"  --fragile-stop "21,24"  --start "29,15"  --capacity 120
                 --no-fuel  --no-one-way  --no-fragile  --rival-depth 3  --stay 0  --games 6

Each section runs that Part's own generator in a separate process (python -m <module>), so one failing section does not hide the others.
The Part D (LLM) sections REPLAY the committed cache and need no API key. The group stamp is printed at the start and the end,
and a run log with the timings is written next to the tables (report/run_log.txt, or report/quick/run_log.txt; a partial --only run writes run_log_partial.txt).
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from src import config as C          # noqa: E402

# name, module, extra args (full), what it makes, rough full minutes (measured on the development machine)
SECTIONS = [
    ("a_world", "src.world", [], "Part A: vectorised vs loop cost map benchmark", 1),
    ("a_twists", "src.twists.verify", [], "twist verification: one-way, fuel, fragile (twist verification tables)", 1),
    ("b_search", "src.search.compare", [], "Part B: the six algorithms, full + reduced problem, IDS scaling", 5),
    ("b_heuristic", "src.search.heuristic_experiments", [], "Part B: heuristic proof checks, A* comparison, weighted A*, IDS vs A* under a memory budget", 12),
    ("c_game", "src.game.game_experiments", [], "Part C: node counts, tuning, paired outcomes, patience, robustness, budgets, capacity, slip study", 75),
    ("c_diagnose", "src.game.diagnose", ["--tag", "after"], "Part C: the loss-diagnosis grid (slip x patience x tank)", 7),
    ("d_llm", "src.llm.run", [], "Part D: 20 requests, REPLAY from the committed cache (no key)", 1),
    ("d_fault", "src.llm.fault_injection", [], "Part D: validator fault-injection experiment", 2),
    ("e_scenarios", "experiments.partb", [], "Part E: 30 scenarios x 7 algorithms, mean +- 95% CI", 40),
    ("e_ablation", "experiments.ablation", [], "Part E: ablation of the heuristic, same scenarios, admissibility checks", 40),
    ("e_game", "experiments.partc", [], "Part E: game agent vs naive follower, 30 scenarios, Wilson CIs", 30),
    ("e_failure", "experiments.failure", [], "Part E: failure-analysis summary table built from the tables above", 1),
    # ---- semester project (docs/project/) ----
    ("t0_city", "src.project.foundation", [], "Project: city facts, map, parcels, slot length", 1),
    ("t1_rival", "src.project.rival.experiments", [], "Task 1: node counts, weight tuning, 120 games with CIs, replanning", 2),
    ("t2_csp", "src.project.csp.experiments", [], "Task 2: constraints, both methods on both instances, ablation, schedule", 3),
    ("t3_risk", "src.project.risk.experiments", [], "Task 3: network, tables, queries, sampling, routes changed by risk", 1),
    ("t4_days", "src.project.fleet.compare", [], "Task 4: C0 / C1 / C2 over 30 simulated days, with and without disruptions", 8),
    ("t4_dispatcher", "src.project.dispatcher.run", [], "Task 4: dispatcher, 10 requests + 6 probes, REPLAY from the committed cache (no key)", 1),
    ("t5_report", "report.project.build_project_report", [], "Report: rebuilt from the tables above (docx; PDF if Word is installed)", 1),
]
NAMES = [s[0] for s in SECTIONS]


def run_section(name, module, args, quick, log, out_dir):
    cmd = [sys.executable, "-u", "-m", module, *args] + (["--quick"] if quick else [])
    env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
    t0 = time.perf_counter()
    log.write(f"\n===== {name}: {' '.join(cmd[2:])}\n")
    proc = subprocess.Popen(cmd, cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    tail = []
    for line in proc.stdout:
        log.write(line)
        tail.append(line.rstrip())
        tail = tail[-15:]
    code = proc.wait()
    dt = time.perf_counter() - t0
    log.write(f"===== {name} finished with exit code {code} in {dt:.1f} s\n")
    log.flush()
    return code, dt, tail


def full_or_quick(args):
    chosen = [x.strip() for x in args.only.split(",") if x.strip()] or ([n for n in NAMES if n[0] == "t"] if args.project_only else NAMES)
    bad = [x for x in chosen if x not in NAMES]
    if bad:
        sys.exit(f"unknown section(s) {bad}; choose from {NAMES}")
    base = ROOT / "report" / "project" if args.project_only else ROOT / "report"      # the project keeps its own log
    out = base / ("quick" if args.quick else "")
    out.mkdir(parents=True, exist_ok=True)
    # a partial run must not overwrite the log of the last complete run (the report quotes its timings)
    complete = len(set(chosen)) == len(NAMES) or (args.project_only and not args.only)
    log_path = out / ("run_log.txt" if complete else "run_log_partial.txt")
    print(C.stamp())
    print(f"run_all: {'QUICK' if args.quick else 'FULL'} mode, instance {C.INSTANCE.instance_id}, sections: {', '.join(chosen)}")
    print(f"log: {log_path}", flush=True)
    t_all = time.perf_counter()
    timings = []
    with open(log_path, "w", encoding="utf-8") as log:
        log.write(C.stamp() + "\n")
        log.write(f"mode={'quick' if args.quick else 'full'} instance={C.INSTANCE.instance_id} started={time.strftime('%Y-%m-%d %H:%M:%S')}\n")
        for name, module, extra, what, _ in SECTIONS:
            if name not in chosen:
                continue
            print(f"[{name}] {what} ...", flush=True)
            code, dt, tail = run_section(name, module, extra, args.quick, log, out)
            timings.append((name, code, dt))
            print(f"[{name}] {'ok' if code == 0 else 'FAILED (exit ' + str(code) + ')'} in {dt:.0f} s", flush=True)
            if code != 0:
                print("\n".join("    " + t for t in tail))
        total = time.perf_counter() - t_all
        log.write("\nTIMINGS\n" + "".join(f"  {n:<14} exit {c}  {d:8.1f} s\n" for n, c, d in timings))
        log.write(f"  total      {total:8.1f} s ({total / 60:.1f} min)\n{C.stamp()}\n")
    failed = [n for n, c, _ in timings if c != 0]
    print(f"\ntotal {total:.0f} s ({total / 60:.1f} min); tables and figures in {out}")
    print("FAILED sections: " + ", ".join(failed) if failed else "all sections finished")
    print(C.stamp())
    return 1 if failed else 0


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--viva-project" in argv:
        argv.remove("--viva-project")
        from src.project.viva import launch
        return launch(argv)
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--quick", action="store_true", help="reduced seeds, scenarios and caps; writes to report/quick/")
    ap.add_argument("--only", default="", help="comma separated section names")
    ap.add_argument("--project-only", action="store_true", help="only the semester project sections (t0_ ... t5_)")
    ap.add_argument("--list", action="store_true", help="list the sections and exit")
    ap.add_argument("--viva", action="store_true", help="live-viva mode (essentials only, under 5 minutes)")
    # viva overrides
    ap.add_argument("--slip", type=float, help="slip probability (viva)")
    ap.add_argument("--stops", help='delivery stops "r,c;r,c;r,c" (viva)')
    ap.add_argument("--fragile-stop", help='fragile stop "r,c" (viva)')
    ap.add_argument("--start", help='depot cell "r,c" (viva)')
    ap.add_argument("--capacity", type=int, help="fuel tank capacity (viva)")
    ap.add_argument("--no-fuel", action="store_true", help="switch the fuel twist off (viva)")
    ap.add_argument("--no-one-way", action="store_true", help="switch the one-way twist off (viva)")
    ap.add_argument("--no-fragile", action="store_true", help="switch the fragile-cargo twist off (viva)")
    ap.add_argument("--rival-depth", type=int, help="rival and agent search depth (viva)")
    ap.add_argument("--stay", type=int, help="rival max consecutive stay (0 = must move) (viva)")
    ap.add_argument("--games", type=int, default=6, help="games per agent in the viva batch (default 6)")
    args = ap.parse_args(argv)
    if args.list:
        print(C.stamp())
        for n, m, a, what, mins in SECTIONS:
            print(f"{n:<14} ~{mins:>3} min  {what}")
        return 0
    if args.viva:
        from src.viva import run_viva
        return run_viva(args)
    overrides = [k for k in ("slip", "stops", "fragile_stop", "start", "capacity", "rival_depth", "stay") if getattr(args, k) is not None] + \
                [k for k in ("no_fuel", "no_one_way", "no_fragile") if getattr(args, k)]
    if overrides:
        sys.exit(f"overrides {overrides} only apply with --viva (the full and quick runs always use the assigned instance)")
    return full_or_quick(args)


if __name__ == "__main__":
    sys.exit(main())

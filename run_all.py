"""ONE command that reproduces every table and figure of the report, and the report itself, seeded from the four CMS IDs.

  python run_all.py                       everything (about 20 minutes)                  -> report/tables, report/figures, report/Project_report.*
  python run_all.py --quick               the same with fewer repetitions                -> report/quick/
  python run_all.py --only t2_csp,t3_risk only some sections (--list shows the names)
  python run_all.py --viva --slip 0.1     rerun the system for ONE changed parameter in under 5 minutes (all options: --viva --help)

Each section runs in its own process (python -m <module>), so one failing section does not hide the others. The dispatcher section REPLAYS the
committed answers and needs no API key. The group stamp is printed at the start and the end. A log with the timings is written to report/run_log.txt
(report/quick/run_log.txt with --quick; a partial --only run writes run_log_partial.txt and leaves the complete log alone).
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

# name, module, what it makes, rough full minutes (measured on the development machine)
SECTIONS = [
    ("t0_city", "src.project.foundation", "City facts, map, parcels, slot length", 1),
    ("t1_rival", "src.project.rival.experiments", "Task 1: node counts, weight tuning, 120 games with CIs, replanning", 2),
    ("t2_csp", "src.project.csp.experiments", "Task 2: constraints, both methods on both instances, ablation, schedule", 3),
    ("t3_risk", "src.project.risk.experiments", "Task 3: network, tables, queries, sampling, routes changed by risk", 1),
    ("t4_days", "src.project.fleet.compare", "Task 4: C0 / C1 / C2 over 30 simulated days, with and without disruptions", 8),
    ("t4_dispatcher", "src.project.dispatcher.run", "Task 4: dispatcher, 10 requests + 6 probes, REPLAY from the committed cache (no key)", 1),
    ("t5_report", "report.build_report", "Report: rebuilt from the tables above (docx; PDF if Word is installed)", 1),
]
NAMES = [s[0] for s in SECTIONS]


def run_section(name, module, quick, log):
    cmd = [sys.executable, "-u", "-m", module] + (["--quick"] if quick else [])
    env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
    t0 = time.perf_counter()
    log.write(f"\n===== {name}: {' '.join(cmd[2:])}\n")
    proc = subprocess.Popen(cmd, cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    tail = []
    for line in proc.stdout:
        log.write(line)
        tail = [*tail, line.rstrip()][-15:]
    code = proc.wait()
    dt = time.perf_counter() - t0
    log.write(f"===== {name} finished with exit code {code} in {dt:.1f} s\n")
    log.flush()
    return code, dt, tail


def run(only, quick):
    chosen = [x.strip() for x in only.split(",") if x.strip()] or NAMES
    bad = [x for x in chosen if x not in NAMES]
    if bad:
        sys.exit(f"unknown section(s) {bad}; choose from {NAMES}")
    out = ROOT / "report" / ("quick" if quick else "")
    out.mkdir(parents=True, exist_ok=True)
    log_path = out / ("run_log.txt" if set(chosen) == set(NAMES) else "run_log_partial.txt")       # a partial run keeps the log of the last complete one
    print(C.stamp())
    print(f"run_all: {'QUICK' if quick else 'FULL'} mode, instance {C.INSTANCE.instance_id}, sections: {', '.join(chosen)}")
    print(f"log: {log_path}", flush=True)
    t_all, timings = time.perf_counter(), []
    with open(log_path, "w", encoding="utf-8") as log:
        log.write(C.stamp() + "\n")
        log.write(f"mode={'quick' if quick else 'full'} instance={C.INSTANCE.instance_id} started={time.strftime('%Y-%m-%d %H:%M:%S')}\n")
        for name, module, what, _ in SECTIONS:
            if name not in chosen:
                continue
            print(f"[{name}] {what} ...", flush=True)
            code, dt, tail = run_section(name, module, quick, log)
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
    if "--viva" in argv:
        argv.remove("--viva")
        from src.project.viva import launch
        return launch(argv)
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--quick", action="store_true", help="fewer repetitions; writes to report/quick/")
    ap.add_argument("--only", default="", help="comma separated section names")
    ap.add_argument("--list", action="store_true", help="list the sections and exit")
    args = ap.parse_args(argv)
    if args.list:
        print(C.stamp())
        for n, _, what, mins in SECTIONS:
            print(f"{n:<14} ~{mins:>3} min  {what}")
        return 0
    return run(args.only, args.quick)


if __name__ == "__main__":
    sys.exit(main())

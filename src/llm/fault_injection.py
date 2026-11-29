"""CONTROLLED fault-injection experiment for the validator (Part D).  NOT real LLM behaviour.

Why: with the real model (Gemini) the validator gain was zero, because the model almost never sends a bad argument. That does not show
what the validator is worth when a model DOES. So we make it happen on purpose: a perfect mock dispatcher (OracleLLM) is wrapped so that
each tool call it makes is, with a fixed seeded probability, replaced by a call with ONE invalid argument:

  bad_stop_index    stop_order holds stop 7 (there are only 3 stops)
  bad_terrain       avoid_terrains holds "swamp"
  unknown_algorithm algorithm = "dijkstra"
  bad_fuel          max_fuel = -100, 0 or 50000 (out of range)
  unknown_parameter an extra parameter the tool does not have (simulate / check_fragile_exposure get one too)

The same injections (same seed) are run twice over all 20 requests: validator ON and validator OFF. For each injected call we record
whether the validator caught it, whether it reached a tool, and what the tool did with it; for each run whether the request still
succeeded (same independent scoring as the real runs, src/llm/evaluate.py). No network, no key, fully seeded from the CMS IDs.

    python -m src.llm.fault_injection            writes report/tables/D_validator_fault_injection.{md,csv}
    python -m src.llm.fault_injection --quick    2 seeds, writes to report/quick/
"""
from __future__ import annotations

import argparse
import copy
from dataclasses import replace
from pathlib import Path

import pandas as pd

from src import config as C
from src.game.game_experiments import _write, to_md
from src.llm.agent import run_request
from src.llm.evaluate import evaluate_run, wilson
from src.llm.make_requests import load
from src.llm.mock import OracleLLM

ROOT = Path(__file__).resolve().parents[2]
KINDS = ("bad_stop_index", "bad_terrain", "unknown_algorithm", "bad_fuel", "unknown_parameter")
# the validator issue type each fault must be reported as (unknown_parameter applies to every tool)
EXPECTED_ISSUE = {"bad_stop_index": "bad_stop_index", "bad_terrain": "unknown_terrain", "unknown_algorithm": "unknown_algorithm",
                  "bad_fuel": "fuel_out_of_range", "unknown_parameter": "unknown_parameter"}
RATE = 0.30                      # probability that a given tool call is corrupted
SEEDS = 10                       # repetitions with different injection patterns


def corrupt(name, args, kind, rng):
    """Return a copy of `args` with exactly one invalid value. Only plan_route has five kinds; the other tools only take an unknown parameter."""
    a = copy.deepcopy(args)
    if kind == "bad_stop_index":
        a["stop_order"] = [7] + list(a.get("stop_order") or [])[1:]
    elif kind == "bad_terrain":
        a["avoid_terrains"] = ["swamp"] + list(a.get("avoid_terrains") or [])[1:]
    elif kind == "unknown_algorithm":
        a["algorithm"] = "dijkstra"
    elif kind == "bad_fuel":
        a["max_fuel"] = [-100, 0, 50000][int(rng.integers(3))]
    else:
        a["priority"] = "high"
    return a


class FaultInjectingLLM:
    """Wraps another LLM. Each tool call in a reply is corrupted with probability `rate`; decisions depend only on (seed, request, step), so the
    validator-ON and validator-OFF runs get the same corruption at the same step. `self.injected[(request_id, step)]` records what was done."""

    def __init__(self, inner, seed, rate=RATE):
        self.inner, self.seed, self.rate = inner, seed, rate
        self.injected = {}

    def generate(self, request_id, system, turns, tools):
        resp, meta = self.inner.generate(request_id, system, turns, tools)
        step = sum(1 for t in turns if t["role"] == "user" for p in t["parts"] if "function_response" in p)
        rng = C.derived_rng(f"fault:{self.seed}:{request_id}:{step}")
        calls = []
        for i, c in enumerate(resp.calls):
            if rng.random() < self.rate:
                kind = KINDS[int(rng.integers(len(KINDS)))] if c["name"] == "plan_route" else "unknown_parameter"
                bad = corrupt(c["name"], c.get("args") or {}, kind, rng)
                self.injected[(request_id, step + 1)] = {"kind": kind, "tool": c["name"], "args": bad}
                c = {"name": c["name"], "args": bad}
            calls.append(c)
        return replace(resp, calls=calls, raw=None), meta


def tool_reaction(kind, obs):
    """What the (lenient) tool did with the corrupted call when nothing stopped it."""
    st = obs.get("status") if isinstance(obs, dict) else None
    if st == "error":
        return "tool returned an error"
    if st == "infeasible":
        return "tool answered infeasible"
    if st == "unfinished":
        return "tool did not finish"
    return {"bad_stop_index": "bad stop silently ignored", "bad_terrain": "unknown terrain silently ignored",
            "unknown_algorithm": "silently replaced by astar", "unknown_parameter": "unknown parameter silently dropped",
            "bad_fuel": "accepted as given"}[kind]


def run_arm(requests, seed, validator_on):
    """One arm (validator ON or OFF) over all 20 requests with the seed's injections. Returns (list of fault records, list of run records)."""
    faults, runs = [], []
    for r in requests:
        llm = FaultInjectingLLM(OracleLLM(requests), seed)
        rec = run_request(r, llm, validator_on)
        ev = evaluate_run(r, rec)
        runs.append({"request": r["id"], "success": ev["success"], "n_injected": len(llm.injected), "events": ev["events"]})
        for t in rec.trace:
            if not t.get("action"):
                continue
            inj = llm.injected.get((r["id"], t["step"]))
            if not inj:
                continue
            issues = [i["type"] for i in t["validator"]["issues"]]
            faults.append({"seed": seed, "request": r["id"], "kind": inj["kind"], "tool": inj["tool"], "run_success": ev["success"],
                           "flagged": EXPECTED_ISSUE[inj["kind"]] in issues, "blocked": t["validator"]["blocked"],
                           "reaction": "-" if t["validator"]["blocked"] else tool_reaction(inj["kind"], t["observation"])})
    return faults, runs


def experiment(seeds):
    requests = load()
    base_ok = sum(evaluate_run(r, run_request(r, OracleLLM(requests), True))["success"] for r in requests)
    on_f, off_f, on_r, off_r = [], [], [], []
    for s in range(seeds):
        f, r = run_arm(requests, s, True)
        on_f += f
        on_r += r
        f, r = run_arm(requests, s, False)
        off_f += f
        off_r += r
        print(f"  seed {s}: injected ON {sum(x['n_injected'] for x in on_r[-20:])}, OFF {sum(x['n_injected'] for x in off_r[-20:])}", flush=True)
    return base_ok, len(requests), pd.DataFrame(on_f), pd.DataFrame(off_f), on_r, off_r


def real_result():
    p = ROOT / "report" / "tables" / "D_validator_on_vs_off.csv"
    if not p.exists():
        return "(real Part D result not found: run python -m src.llm.run)"
    d = pd.read_csv(p).set_index("validator")["success"]
    return f"validator OFF {d['OFF']}, validator ON {d['ON']}"


def save(res, out, seeds):
    base_ok, n_req, on, off, on_r, off_r = res
    rows = []
    for k in KINDS:
        a, b = on[on.kind == k], off[off.kind == k]
        ra = a.run_success.sum()
        rb = b.run_success.sum()
        reach = b.reaction.value_counts().to_dict()
        rows.append({"fault": k, "injected": len(a), "caught by validator": f"{int(a.blocked.sum())}/{len(a)}",
                     "with validator: request still succeeded": f"{int(ra)}/{len(a)}",
                     "without validator: reached a tool": f"{len(b)}/{len(b)}",
                     "what the tool did": "; ".join(f"{v} x {r}" for r, v in sorted(reach.items(), key=lambda x: -x[1])),
                     "without validator: request succeeded": f"{int(rb)}/{len(b)}"})
    tot = pd.DataFrame([{"arm": "validator ON", "faults injected": len(on), "caught (blocked, tool not run)": int(on.blocked.sum()),
                         "reached a tool": int((~on.blocked).sum()), "requests that succeeded (runs with a fault)": f"{int(on.groupby(['seed', 'request']).run_success.first().sum())}/{on.groupby(['seed', 'request']).ngroups}"},
                        {"arm": "validator OFF", "faults injected": len(off), "caught (blocked, tool not run)": 0, "reached a tool": len(off),
                         "requests that succeeded (runs with a fault)": f"{int(off.groupby(['seed', 'request']).run_success.first().sum())}/{off.groupby(['seed', 'request']).ngroups}"}])
    runs_on = sum(r["success"] for r in on_r)
    runs_off = sum(r["success"] for r in off_r)
    lo_on, hi_on = wilson(runs_on, len(on_r))
    lo_off, hi_off = wilson(runs_off, len(off_r))
    mixed = pd.DataFrame([{"arm": "no faults (mock dispatcher)", "runs": n_req, "success": f"{base_ok}/{n_req}"},
                          {"arm": "faults, validator ON", "runs": len(on_r), "success": f"{runs_on}/{len(on_r)} (95% CI {100*lo_on:.0f}-{100*hi_on:.0f}%)"},
                          {"arm": "faults, validator OFF", "runs": len(off_r), "success": f"{runs_off}/{len(off_r)} (95% CI {100*lo_off:.0f}-{100*hi_off:.0f}%)"}])
    md = (f"**CONTROLLED EXPERIMENT. NOT real LLM behaviour.** A perfect mock dispatcher (OracleLLM) is wrapped so that each tool call is corrupted with "
          f"probability {RATE} (one invalid argument, kinds listed below), {seeds} seeds x 20 requests, identical corruption in both arms. "
          f"Nothing here says how often Gemini makes these mistakes; it shows what the validator does WHEN a model does.\n\n"
          f"**Real LLM result (Part D, Gemini, 20 requests, no injection):** {real_result()}. The real data cannot show a validator gain because the model made "
          f"1 invalid argument in 20 requests and corrected it from the tool's echo. The experiment below is the stress test the real data cannot give.\n\n"
          + to_md(mixed, [(c, c) for c in mixed.columns]) + "\n" + to_md(tot, [(c, c) for c in tot.columns]) + "\n"
          + "Per fault type:\n\n" + to_md(pd.DataFrame(rows), [(c, c) for c in rows[0]]) + "\n"
          "How to read it: with the validator ON the tool never sees a bad argument; the model gets the error text, re-plans with the corrected call "
          "(the mock retries with the gold arguments), and the request still succeeds. With the validator OFF the lenient tool layer accepts the bad value "
          "(ignores or replaces it) or errors; the request succeeds only if the lost information did not matter for that request (for example "
          "a bad terrain name in a request that avoids nothing), and fails where it did (the user's real stop order or terrain avoidance is dropped, so "
          "the route violates it). More faults are counted in the ON arm because the corrected retry is a new call that can be corrupted again. "
          "The 'request succeeded' columns are per RUN (the run that contained the fault), so one run can appear in several rows. Per-run failure reasons are scored by the same automatic checker as the real runs.\n")
    _write(out, "D_validator_fault_injection", "Validator fault injection (controlled experiment, mock LLM + injected invalid tool arguments)",
           pd.DataFrame(rows), md)
    pd.concat([on.assign(arm="ON"), off.assign(arm="OFF")]).to_csv(out / "tables" / "D_validator_fault_injection_calls.csv", index=False)
    return runs_on, runs_off


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    a = ap.parse_args(argv)
    seeds = 2 if a.quick else SEEDS
    out = ROOT / "report" / ("quick" if a.quick else "")
    print(C.stamp())
    res = experiment(seeds)
    runs_on, runs_off = save(res, out, seeds)
    on, off = res[2], res[3]
    print(f"injected ON {len(on)} (blocked {int(on.blocked.sum())}), OFF {len(off)}; success ON {runs_on}, OFF {runs_off} of {len(res[4])}")
    print(C.stamp())


if __name__ == "__main__":
    main()

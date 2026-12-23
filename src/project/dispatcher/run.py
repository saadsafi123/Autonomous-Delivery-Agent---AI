"""Run and score the 10 dispatcher requests (stamped).

    python -m src.project.dispatcher.run              REPLAY from the committed cache: no key, no network
    python -m src.project.dispatcher.run --live       call Gemini for everything that is not cached yet (keys in .env)
    python -m src.project.dispatcher.run --ask "..."  one free request (add --live)

Every request runs twice, with the validator ON and OFF. A run SUCCEEDS if every call of the answer key was executed with exactly those
arguments, nothing the customer did not ask for was passed, and the final answer contains the key figures the tools returned, with no invented unit.
Six extra PROBES (probes.json, reported apart from the ten) leave out or contradict something, to see whether the model invents a value.
Tables T4_dispatcher_runs, T4_dispatcher_probes, T4_dispatcher_failures    Traces report/project/traces/T4_dispatcher_<id>.md
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

import pandas as pd

from src import config as C
from src.llm.keypool import redact
from src.project.dispatcher import tools as T
from src.project.dispatcher.agent import CACHE_DIR, FREE_CACHE_DIR, make_pool, run_request
from src.project.output import banner, out_dir, save_table

REQUESTS = json.loads((Path(__file__).with_name("requests_10.json")).read_text(encoding="utf-8"))
PROBES = json.loads((Path(__file__).with_name("probes.json")).read_text(encoding="utf-8"))
DEFAULTS = {"risk_aware": False, "with_disruptions": True, "first": [], "vehicles_down": [], "closed_segments": [], "urgent_parcels": []}
UNITS = r"\b(minutes?|mins?|hours?|seconds?|km|kilomet\w+|miles?|dollars?|euros?|rupees?|pkr|lit(?:er|re)s?)\b|[$€]"      # our tools return plain numbers
UNORDERED = {"parcel_ids", "vehicles_down", "closed_segments", "urgent_parcels"}


def _same(param, got, want):
    if param == "first" and want and isinstance(want[0], list):              # several accepted orders
        return got in want
    return sorted(got) == sorted(want) if param in UNORDERED and isinstance(got, list) else got == want


def _match(call, name, want):
    """'' if the call equals the key, else what is wrong with it."""
    if call["name"] != name:
        return "wrong tool"
    args = {k: v for k, v in call["args"].items() if DEFAULTS.get(k, object()) != v}
    missing = [k for k in want if k not in args]
    wrong = [k for k in want if k in args and not _same(k, args[k], want[k])]
    extra = [k for k in args if k not in want]
    return "; ".join(filter(None, [f"left out {missing}" if missing else "", f"wrong value for {wrong}" if wrong else "", f"unrequested {extra}" if extra else ""]))


def evaluate(req, rec) -> dict:
    done, problems = rec.executed, []
    used = set()
    for name, want in req["calls"]:
        tries = [(i, _match(t["action"], name, want)) for i, t in enumerate(done) if i not in used and t["action"]["name"] == name]
        hit = next((i for i, m in tries if not m), None)
        if hit is not None:
            used.add(hit)
        else:
            problems.append(("missing call" if not tries else "wrong arguments", f"{name}: {tries[0][1] if tries else 'never called'}"))
    keys = {n for n, _ in req["calls"]}
    for i, t in enumerate(done):
        if i not in used and t["observation"].get("status") != "error" and t["action"]["name"] not in req.get("allowed", []):
            problems.append(("unneeded call" if t["action"]["name"] in keys else "wrong tool", f"{t['action']['name']} {json.dumps(t['action']['args'])}"))
    for t in rec.trace:                                                         # what the validator saw, blocked or not
        for i in (t.get("validator") or {}).get("issues", []):
            kind = "invented value" if i["type"] == "invented_value" else "invalid argument"
            problems.append((kind + (" (blocked)" if t["validator"]["blocked"] else " (reached the tool)"), f"{t['action']['name']}: {i['message']}"))
    silent = sum(1 for t in done if "thought:" not in t["thought"].lower())
    if silent:
        problems.append(("no thought given", f"{silent} of {len(done)} tool calls came without the required 'Thought:' sentence"))
    text = rec.final_text.lower()
    for key in req.get("facts_from", []):
        for i in sorted(used):
            v = done[i]["observation"].get(key)
            for x in (v if isinstance(v, list) else [v]):
                if x is not None and not re.search(rf"(?<![\d.]){re.escape(str(x))}(?!\d)", text.replace(",", "")):
                    problems.append(("answer incomplete", f"{key} = {x} is not in the answer"))
    unit = re.search(UNITS, text)
    if unit and not any(unit[0] in json.dumps(t["observation"]).lower() for t in done):
        problems.append(("invented unit", f"the answer says '{unit[0]}', but no tool returned a unit"))
    if req.get("must_say") and not re.search(req["must_say"], text):
        problems.append(("answer misleading", "neither asks for the missing detail nor says that the request is impossible"))
    if not rec.finished:
        problems.append(("no answer", rec.error or "step limit"))
    fatal = {"missing call", "wrong arguments", "wrong tool", "answer incomplete", "answer misleading", "invented unit", "no answer"}
    reached = any("reached the tool" in k for k, _ in problems)
    return {"success": not reached and not any(k in fatal for k, _ in problems), "problems": problems, "tool_calls": len(done), "blocked": len(rec.rejected), "llm_calls": rec.llm_calls,
            "model": next((t["meta"]["model"] for t in rec.trace if t.get("meta")), "-")}


def save_trace(req, rec, ev, out, keys=()):
    lines = [C.stamp(), "", f"# Request {req['id']} (validator {'ON' if rec.validator_on else 'OFF'}): {'success' if ev['success'] else 'FAILED'}", "", f"> {req['text']}", ""]
    for t in rec.trace:
        lines.append(f"**Thought / answer {t['step']}:** {t['thought'] or '(none)'}")
        if t.get("action"):
            lines += [f"**Action:** `{t['action']['name']}({json.dumps(t['action']['args'])})`", f"**Observation:** `{json.dumps(t['observation'])[:900]}`", ""]
    lines += ["", "Problems: " + ("; ".join(f"{k}: {d}" for k, d in ev["problems"]) or "none")]
    d = out / "traces"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"T4_dispatcher_{req['id']}_{'on' if rec.validator_on else 'off'}.md").write_text(redact("\n".join(lines), keys) + "\n", encoding="utf-8")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--ask")
    a = ap.parse_args(argv)
    banner("Task 4: LLM dispatcher" + (" (live)" if a.live else " (replay)"))
    pool = make_pool(a.live, FREE_CACHE_DIR if a.ask else CACHE_DIR)
    keys = pool.keypool.values if pool.keypool else ()
    if a.live:
        print(f"{len(pool.keypool)} keys, models {pool.models}")
    if a.ask:
        rec = run_request({"id": "free", "text": a.ask}, pool)
        for t in rec.trace:
            if t.get("action"):
                print("TOOL", t["action"], "->", str(t["observation"])[:300])
        print(redact(rec.final_text or rec.error or "", keys))
        return
    out, fails = out_dir(a.quick), []

    def play(requests):
        rows = []
        for req in requests:
            row = {"id": req["id"], "request": req["text"]}
            for on in (True, False):
                rec = run_request(req, pool, on)
                ev = evaluate(req, rec)
                save_trace(req, rec, ev, out, keys)
                tag = "ON" if on else "OFF"
                row |= {f"success (validator {tag})": "yes" if ev["success"] else "NO", f"tool calls {tag}": ev["tool_calls"], **({"blocked calls": ev["blocked"], "model": ev["model"]} if on else {})}
                fails.extend({"id": req["id"], "validator": tag, "kind": k, "detail": redact(d, keys)[:220]} for k, d in ev["problems"])
                print(req["id"], tag, "ok" if ev["success"] else "FAILED", ev["problems"], flush=True)
            rows.append(row)
        df = pd.DataFrame(rows)
        n = len(df)
        return df, (f"Success with the validator ON {sum(df['success (validator ON)'] == 'yes')}/{n}, OFF {sum(df['success (validator OFF)'] == 'yes')}/{n}. "
                    "`blocked calls` belongs to the ON runs.")

    df, note = play(REQUESTS)
    save_table(out, "T4_dispatcher_runs", f"Ten plain-language requests (simulated day {T.DAY}, storm)", df, note)
    print(note)
    df, note = play(PROBES)
    save_table(out, "T4_dispatcher_probes", "Six probes with missing, impossible or contradictory details (the right reaction is to ask or refuse)", df, note)
    print(note)
    save_table(out, "T4_dispatcher_failures", "Every wrong tool, invented value or incomplete answer (requests p01-p10 and probes x01-x06)",
               pd.DataFrame(fails or [{"id": "-", "validator": "-", "kind": "none", "detail": "no problem was observed"}]))
    print(C.stamp())


if __name__ == "__main__":
    main()

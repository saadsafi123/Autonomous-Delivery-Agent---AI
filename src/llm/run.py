"""Part D driver.

  python -m src.llm.run                 REPLAY (default): rebuild every Part D table, figure and trace from the cache; no network, no API key
  python -m src.llm.run --live          real Gemini calls for what the cache lacks (needs GEMINI_API_KEYS in .env), then the same tables
  python -m src.llm.run --smoke         one tiny live call per model; reports which models answer and which are dropped (not found)
  python -m src.llm.run --quick         first 5 requests, primary model only (development)
  python -m src.llm.run --mock          scripted OracleLLM instead of Gemini (pipeline check; writes to report/quick/)

Runs (all temperature 0, same cache): primary model pool x validator ON (MAIN table), validator OFF (ablation), and every model of the
list on its own x validator ON (bonus table). Tables / figures carry the group stamp.
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import pandas as pd

from src import config as C
from src.game.game_experiments import _write, to_md
from src.llm.agent import run_request
from src.llm.evaluate import evaluate_run, summarise_evals
from src.llm.keypool import KeyPool, LLMError, ModelPool, model_list_from_env, redact
from src.llm.make_requests import build, load
from src.llm.validator import ISSUE_TYPES

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MODELS = ["gemini-3.5-flash-lite", "gemini-flash-lite-latest", "gemini-3.5-flash"]


DROPPED_FILE = Path(__file__).resolve().parent / "dropped_models.json"


def dropped_models():
    """Models that answered 'not found' in the smoke test; they stay out of the rotation (committed, with the reason)."""
    return json.loads(DROPPED_FILE.read_text(encoding="utf-8")) if DROPPED_FILE.exists() else {}


def models_from_env():
    drop = dropped_models()
    return [m for m in (model_list_from_env() or DEFAULT_MODELS) if m not in drop]


def run_all(requests, pool, validator_on, label=""):
    evals, recs = [], []
    for r in requests:
        rec = run_request(r, pool, validator_on)
        ev = evaluate_run(r, rec)
        evals.append(ev)
        recs.append(rec)
        print(f"  {label} request {r['id']:>2} (d{r['difficulty']}) {'OK ' if ev['success'] else 'FAIL'} tools={ev['tool_calls']} "
              f"rejected={ev['rejections']} {'ERROR ' + ev['error'][:60] if ev['error'] else ''}", flush=True)
    return evals, recs


# ------------------------------------------------------------------ tables
def _pct(x):
    return f"{100 * x:.0f}%"


def main_table(requests, evals, direct_label="direct planner (gold spec)"):
    rows = []
    for r, e in zip(requests, evals):
        x = r["expected"]
        rows.append({"id": r["id"], "difficulty": r["difficulty"], "category": r["category"], "request": r["text"],
                     "llm_success": "not run" if e.get("not_run") else ("yes" if e["success"] else "NO"), "llm_cost": e["cost"], "gap_pct": None if e["gap"] is None else 100 * e["gap"],
                     "llm_tool_calls": e["tool_calls"], "rejections": e["rejections"],
                     "direct_status": x["status"], "direct_cost": x.get("cost"), "direct_tool_calls": x["direct_tool_calls"],
                     "problems": "; ".join(sorted({k for k, _ in e["events"]})) or "-"})
    return pd.DataFrame(rows)


def save_main(requests, evals, out, model_label, recs=None):
    df = main_table(requests, evals)
    n = len(df)
    s = summarise_evals(evals)
    nr = s["not_run"]
    direct_calls = sum(r["expected"]["direct_tool_calls"] for r in requests) / n
    direct_gap = [100 * (r["expected"]["cost"] - r["expected"]["optimal_cost"]) / r["expected"]["optimal_cost"]
                  for r in requests if r["expected"]["status"] == "ok"]
    summ = pd.DataFrame([
        {"agent": f"LLM agent ({model_label}, validator ON)", "success": f"{s['success']}/{s['n']} ({_pct(s['rate'])}) [{100*s['lo']:.0f}, {100*s['hi']:.0f}]" + (f"; {nr} not run" if nr else ""),
         "mean cost gap to optimum": f"{s['mean_gap_pct']:.2f}%", "mean tool calls": f"{s['mean_tool_calls']:.2f}", "mean LLM calls": f"{s['mean_llm_calls']:.2f}"},
        {"agent": "direct planner, gold spec (oracle)", "success": f"{n}/{n} (100%) by construction",
         "mean cost gap to optimum": f"{sum(direct_gap) / len(direct_gap):.2f}%", "mean tool calls": f"{direct_calls:.2f}", "mean LLM calls": "0"}])
    cols = [("id", "#"), ("difficulty", "d"), ("category", "category"), ("llm_success", "LLM ok"), ("llm_cost", "LLM cost"), ("gap_pct", "gap %"),
            ("llm_tool_calls", "LLM tool calls"), ("rejections", "validator rejections"), ("direct_status", "direct result"),
            ("direct_cost", "direct cost"), ("direct_tool_calls", "direct tool calls"), ("problems", "problems found")]
    md = to_md(summ, [(c, c) for c in summ.columns]) + "\n" + to_md(df, cols, {"gap_pct": "{:.1f}", "llm_cost": "{:.0f}", "direct_cost": "{:.0f}"})
    helped = [r["id"] for r, rec in zip(requests, recs or []) if any(t.get("meta", {}).get("fallback") for t in rec.trace)]
    if helped:                                               # say openly which requests were not answered by the primary model alone
        md += f"\nWhile the primary model was rate limited, the fallback model answered at least one step of request(s) {', '.join(map(str, helped))}.\n"
    _write(out, "D_llm_requests", f"Part D MAIN table: LLM dispatcher vs the direct planner, {n} requests, primary model {model_label}, validator ON", df, md)
    return df, s


def save_validator(on, off, out, model_label):
    s_on, s_off = summarise_evals(on), summarise_evals(off)
    caught = {t: 0 for t in ISSUE_TYPES}
    for e in on:
        for kind, d in e["events"]:
            if kind == "invented_argument" and " - " in d:
                t = d.split(": ", 1)[1].split(" - ")[0] if ": " in d else ""
                if t in caught:
                    caught[t] += 1
    fixed = 0
    for e_on, e_off in zip(on, off):
        fixed += (e_on["success"] and not e_off["success"])
    broke = sum((not e_on["success"]) and e_off["success"] for e_on, e_off in zip(on, off))
    summ = pd.DataFrame([
        {"validator": "OFF", "success": f"{s_off['success']}/{s_off['n']} ({_pct(s_off['rate'])}) [{100*s_off['lo']:.0f}, {100*s_off['hi']:.0f}]",
         "invented-argument runs": s_off["invented_arg_runs"], "ignored-constraint runs": s_off["ignored_runs"], "wrong-tool runs": s_off["wrong_tool_runs"],
         "rejections": 0, "mean tool calls": f"{s_off['mean_tool_calls']:.2f}"},
        {"validator": "ON", "success": f"{s_on['success']}/{s_on['n']} ({_pct(s_on['rate'])}) [{100*s_on['lo']:.0f}, {100*s_on['hi']:.0f}]",
         "invented-argument runs": s_on["invented_arg_runs"], "ignored-constraint runs": s_on["ignored_runs"], "wrong-tool runs": s_on["wrong_tool_runs"],
         "rejections": s_on["rejections"], "mean tool calls": f"{s_on['mean_tool_calls']:.2f}"}])
    cmp = pd.DataFrame([{"id": a["id"], "off": "yes" if b["success"] else "NO", "on": "yes" if a["success"] else "NO",
                         "rejections (on)": a["rejections"], "invalid args seen (off)": sum(1 for k, _ in b["events"] if k == "invented_argument")}
                        for a, b in zip(on, off)])
    types = pd.DataFrame([{"error type": k, "caught/blocked (validator ON run, includes later repeats)": v} for k, v in caught.items() if v])
    md = (f"Model {model_label}, temperature 0, same cache and settings.\n\nrequests fixed by the validator (fail OFF, pass ON): **{fixed}**; "
          f"broken by it (pass OFF, fail ON): **{broke}**\n\n" + to_md(summ, [(c, c) for c in summ.columns]) + "\n" +
          (to_md(types, [(c, c) for c in types.columns]) + "\n" if len(types) else "(no instance-check issue occurred in this run)\n\n") +
          to_md(cmp, [(c, c) for c in cmp.columns]))
    _write(out, "D_validator_on_vs_off", "Validator ablation: the same 20 requests with and without the validation layer", summ, md)
    return fixed, broke


def save_models(per_model, out):
    rows = []
    for m, evs in per_model.items():
        if not evs:
            rows.append({"model": m, "note": "no cached answers (dropped from the rotation or never run)"})
            continue
        s = summarise_evals(evs)
        ran = [e for e in evs if not e.get("not_run")]
        by_d = {d: (sum(e["success"] for e in ran if e["difficulty"] == d), sum(1 for e in ran if e["difficulty"] == d)) for d in range(1, 6)}
        rows.append({"model": m, "success": f"{s['success']}/{s['n']} ({_pct(s['rate'])}) [{100*s['lo']:.0f}, {100*s['hi']:.0f}]; {s['not_run']} not run",
                     "mean tool calls": round(s["mean_tool_calls"], 2), "wrong-tool runs": s["wrong_tool_runs"],
                     "invented-arg runs": s["invented_arg_runs"], "ignored runs": s["ignored_runs"],
                     **{f"d{d}": f"{a}/{b}" for d, (a, b) in by_d.items()}})
    df = pd.DataFrame(rows).fillna("")
    _write(out, "D_llm_models", "BONUS: the same 20 requests per model (each model alone, validator ON)", df, to_md(df, [(c, c) for c in df.columns]))
    return df


def save_failures(requests, evals_on, evals_off, out, model_label):
    lines = [f"{C.stamp()}", "", f"**Every case where the LLM ({model_label}) chose the wrong tool, invented arguments, ignored a constraint, or failed otherwise**",
             "(automatic comparison of the tool arguments with the hidden gold spec, plus an independent check of the final route; see src/llm/evaluate.py)", ""]
    for label, evals in (("validator ON (main)", evals_on), ("validator OFF", evals_off)):
        lines += [f"## {label}", ""]
        any_ = False
        for r, e in zip(requests, evals):
            if e.get("not_run"):
                lines.append(f"* **Request {r['id']}**: NOT RUN (no cached answer; live calls were stopped to protect the free API quota)")
                continue
            if not e["events"] and e["success"]:
                continue
            any_ = True
            lines.append(f"* **Request {r['id']}** (difficulty {r['difficulty']}, {r['category']}): \"{r['text']}\" -> {'success' if e['success'] else 'FAILED'}")
            for kind, d in e["events"]:
                lines.append(f"  * `{kind}`: {d}")
            if not e["events"]:
                lines.append("  * (failed without a specific event)")
        if not any_:
            lines.append("No problems found.")
        lines.append("")
    (out / "tables").mkdir(parents=True, exist_ok=True)
    (out / "tables" / "D_llm_failures.md").write_text("\n".join(lines), encoding="utf-8")


def _obs_short(obs, n=600):
    s = json.dumps(obs, ensure_ascii=True, default=str)
    return s if len(s) <= n else s[:n] + " ...}"


def save_trace(rec, req, ev, out, kind, secrets=()):
    d = out / "traces"
    d.mkdir(parents=True, exist_ok=True)
    L = [C.stamp(), "", f"# Dispatcher trace: request {req['id']} ({kind})", "", f"Request: \"{req['text']}\"", f"Validator: {'ON' if rec.validator_on else 'OFF'}   "
         f"Result: **{'SUCCESS' if ev['success'] else 'FAILURE'}**   tool calls executed: {ev['tool_calls']}, rejected by validator: {ev['rejections']}", ""]
    for t in rec.trace:
        m = t.get("meta") or {}
        L.append(f"## Step {t['step']}   (model {m.get('model')}, key index {m.get('key_index')}, {'cached' if m.get('cached') else 'live'})")
        if t.get("action") is None:
            L += [f"**Final answer:** {t['thought']}", ""]
            continue
        L += [f"**Thought:** {t['thought'] or '(none)'}", f"**Action:** `{t['action']['name']}({json.dumps(t['action']['args'], ensure_ascii=True)})`"]
        if t["validator"]["issues"]:
            L.append(f"**Validator:** {'BLOCKED' if t['validator']['blocked'] else 'would have blocked (validator off)'} - "
                     + "; ".join(i["type"] + ": " + i["message"] for i in t["validator"]["issues"]))
        L += [f"**Observation:** `{_obs_short(t['observation'])}`", ""]
    if ev["events"]:
        L += ["## Automatic findings", ""] + [f"* `{k}`: {d}" for k, d in ev["events"]]
    name = f"D_trace_request{req['id']}_{kind}.md"
    (d / name).write_text(redact("\n".join(L), secrets), encoding="utf-8")
    return name


def save_figure(on, off, requests, out, model_label):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    (out / "figures").mkdir(parents=True, exist_ok=True)
    fig, ax = plt.subplots(1, 2, figsize=(11, 4.2))
    ds = [1, 2, 3, 4, 5]
    w = 0.38
    for i, (evs, lab, col) in enumerate(((on, "validator ON", "#2a9d8f"), (off, "validator OFF", "#e9c46a"))):
        rate = [sum(e["success"] for e in evs if e["difficulty"] == d) / max(1, sum(1 for e in evs if e["difficulty"] == d)) for d in ds]
        ax[0].bar([x + (i - 0.5) * w for x in ds], rate, w, label=lab, color=col)
    ax[0].set_xlabel("difficulty tier")
    ax[0].set_ylabel("success rate")
    ax[0].set_ylim(0, 1.05)
    ax[0].set_title(f"LLM success by difficulty ({model_label})", fontsize=9)
    ax[0].legend()
    ax[1].bar([r["id"] - 0.2 for r in requests], [e["tool_calls"] for e in on], 0.4, label="LLM (executed tool calls)", color="#264653")
    ax[1].bar([r["id"] + 0.2 for r in requests], [r["expected"]["direct_tool_calls"] for r in requests], 0.4, label="direct planner", color="#e76f51")
    ax[1].set_xlabel("request #")
    ax[1].set_ylabel("tool calls")
    ax[1].set_xticks(range(1, 21, 2))
    ax[1].legend()
    fig.suptitle("Part D: LLM dispatcher vs direct planner")
    fig.text(0.5, 0.005, C.stamp(), ha="center", fontsize=6)
    fig.tight_layout(rect=(0, 0.03, 1, 0.95))
    fig.savefig(out / "figures" / "D_llm_requests.png", dpi=150)
    plt.close(fig)


# ------------------------------------------------------------------ smoke test
def smoke(models):
    from src.llm.tools import TOOL_SPECS
    kp = KeyPool.from_env(min_interval=1.0)
    print(C.stamp())
    print(f"keys found: {len(kp)} (count only)")
    if len(kp) == 0:
        print("No real keys in .env (GEMINI_API_KEYS still has the placeholders). Paste your keys into .env and rerun.")
        return 2
    pool = ModelPool(models, kp, mode="live")
    for m in models:
        single = ModelPool([m], kp, mode="live", cache=pool.cache)
        try:
            resp, meta = single.generate(f"smoke:{m}", "You are a test. Answer in one short sentence.",
                                         [{"role": "user", "parts": [{"text": "Reply with the single word: ready"}]}], TOOL_SPECS)
            print(f"  {m}: OK (answered by key index {meta['key_index']}) -> {resp.text[:40]!r}")
        except LLMError as e:
            dropped = m in single.dropped
            print(f"  {m}: {'NOT FOUND - drop it from the rotation' if dropped else 'FAILED'} ({e.kind}: {redact(e.message, kp.values)[:120]})")
    return 0


def fill_only(requests, a, models):
    """Live calls for ONLY the given request ids (the quota-friendly way to complete the cache); tables are rebuilt later by a replay run."""
    if not a.live:
        print("--only needs --live")
        return 2
    kp = KeyPool.from_env(min_interval=a.pace)
    print(f"live mode, keys found: {len(kp)} (count only), models: {models}, requests: {a.only}")
    if len(kp) == 0:
        return 2
    pool = ModelPool(models, kp, mode="live")
    for r in [r for r in requests if r["id"] in a.only]:
        rec = run_request(r, pool, True)
        ev = evaluate_run(r, rec)
        err = redact(rec.error or "", kp.values)[:200]
        print(f"request {r['id']}: {'OK' if ev['success'] else 'FAIL'} tools={ev['tool_calls']} llm_calls={rec.llm_calls} {('ERROR ' + err) if err else ''}")
    return 0


# ------------------------------------------------------------------ main
def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--smoke", action="store_true")
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--mock", action="store_true")
    ap.add_argument("--only", type=int, nargs="+", help="with --live: answer only these request ids (primary model, validator ON), fill the cache, then stop")
    ap.add_argument("--pace", type=float, default=2.5, help="minimum seconds between calls with the same key (live)")
    a = ap.parse_args(argv)
    models = models_from_env()
    if a.smoke:
        return smoke(models)
    requests = load()
    if a.only:
        return fill_only(requests, a, models)
    if a.quick:
        requests = requests[:5]
    out = ROOT / "report" / ("quick" if (a.quick or a.mock) else "")
    print(C.stamp())
    secrets = []
    if a.mock:
        from src.llm.mock import OracleLLM
        make = lambda ms: OracleLLM(load())                                           # noqa: E731
        kp = None
    else:
        kp = KeyPool.from_env(min_interval=a.pace) if a.live else None
        secrets = kp.values if kp else []
        if a.live:
            print(f"live mode, keys found: {len(kp)} (count only), models: {models}")
            if len(kp) == 0:
                print("No real keys found in .env. Paste them into GEMINI_API_KEYS and rerun.")
                return 2
        make = lambda ms: ModelPool(ms, kp, mode="live" if a.live else "replay")      # noqa: E731
    primary = models[0]
    t0 = time.perf_counter()
    main_pool = make(models)
    print(f"MAIN: pool {models}, validator ON")
    on, recs_on = run_all(requests, main_pool, True, "ON ")
    print("ABLATION: validator OFF")
    off, recs_off = run_all(requests, make(models), False, "OFF")
    per_model = {}
    if not a.quick and not a.mock:
        for m in models:
            print(f"BONUS: model {m} alone")
            try:
                per_model[m] = run_all(requests, make([m]), True, m[:14])[0]
                if any(e["error"] for e in per_model[m]) and all(e["error"] for e in per_model[m]):
                    per_model[m] = []
            except LLMError:
                per_model[m] = []
    save_main(requests, on, out, primary, recs_on)
    save_validator(on, off, out, primary)
    if per_model:
        save_models(per_model, out)
    save_failures(requests, on, off, out, primary)
    save_figure(on, off, requests, out, primary)
    # traces: one success, one validator correction, EVERY failure, and up to two runs where the model wrote a Thought at EVERY step
    pick = {}
    for r, rec, e in zip(requests, recs_on, on):
        if e["success"] and "success" not in pick and e["tool_calls"] >= 2:
            pick["success"] = (r, rec, e)
        if rec.rejected and "validator_correction" not in pick:
            pick["validator_correction"] = (r, rec, e)
    if "success" not in pick:
        for r, rec, e in zip(requests, recs_on, on):
            if e["success"]:
                pick["success"] = (r, rec, e)
                break
    for r, rec, e in zip(requests, recs_off, off):                   # a validator-OFF failure caused by an unchecked argument
        if not e["success"] and any(k == "invented_argument" for k, _ in e["events"]) and "unvalidated_failure" not in pick:
            rec_on = recs_on[requests.index(r)]
            pick["unvalidated_failure"] = (r, rec, e)
    complete = [(r, rec, e) for r, rec, e in zip(requests, recs_on, on)
                if e["success"] and len(rec.executed) >= 2 and all(t["thought"] for t in rec.trace)]
    names = [save_trace(rec, r, e, out, kind, secrets) for kind, (r, rec, e) in pick.items()]
    names += [save_trace(rec, r, e, out, "full_thoughts", secrets) for r, rec, e in complete[:2]]
    names += [save_trace(rec, r, e, out, "failure", secrets) for r, rec, e in zip(requests, recs_on, on) if not e["success"] and not e.get("not_run")]
    s = summarise_evals(on)
    print(f"\nMAIN success {s['success']}/{s['n']}; traces: {names}; done in {time.perf_counter() - t0:.0f} s; tables/figures in {out}")
    print(C.stamp())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

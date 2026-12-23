"""The dispatcher agent: Thought -> Action (tool call) -> Observation, as in our OEL (src/llm), with the project's tools and validator.
The model pool (key rotation, fallback model, disk cache, replay) is the OEL's src/llm/keypool.py, used unchanged."""
from __future__ import annotations

import json
from pathlib import Path

from src.llm.agent import RunRecord, ScriptedLLM  # noqa: F401  (ScriptedLLM is re-exported for the tests)
from src.llm.keypool import Cache, KeyPool, ModelPool, model_list_from_env
from src.project.dispatcher import tools as T
from src.project.dispatcher.validator import format_issues, validate

CACHE_DIR = Path(__file__).resolve().parent / "cache"              # answers to the test requests (committed, for replay)
FREE_CACHE_DIR = Path(__file__).resolve().parent / "cache_free"    # answers to free questions (gitignored)
DEFAULT_MODELS = ["gemini-3.5-flash-lite", "gemini-3.5-flash"]
MAX_STEPS = 6


def system_prompt(s: T.Session) -> str:
    c = s.pcfg
    vans = "; ".join(f"vehicle {v}: {', '.join(k)}" for v, k in enumerate(c.vehicle_capabilities))
    special = "; ".join(f"{cls}: {', '.join(str(p.pid) for p in s.parcels if p.cls == cls)}" for cls in c.special_classes)
    return f"""You are the dispatcher of a small delivery company. You turn a request into tool calls and report the result honestly.

Today: {len(s.parcels)} parcels, numbered 0 to {len(s.parcels) - 1}. People also say "stop" for a parcel: stop 3 is parcel 3. The day has {c.horizon_slots} time slots, 0 to {c.horizon_slots - 1}.
Vehicles and what they can carry: {vans}. Special parcels: {special}. All other parcels are standard.
Districts: north, east, south, west ("corridor" means district). Road segments: 0 to 3.

Rules:
1. Every reply that calls a tool starts with a text part "Thought: ..." (one short sentence: what you need and why), followed by exactly one tool call.
2. Pass only values that the request or a tool result gave you. Never guess a number. If a value is missing or something does not exist, say so instead of calling a tool with a made-up value.
3. Call only the tools the request needs.
4. Do not hide problems: if a tool reports late or undeliverable parcels, or the request breaks a rule (a vehicle that cannot carry a class), tell the customer clearly.
5. End with a short plain answer that uses only numbers the tools returned."""


def make_pool(live=False, cache_dir=CACHE_DIR) -> ModelPool:
    models = [m for m in (model_list_from_env() or DEFAULT_MODELS) if m != "gemini-flash-lite-latest"]       # 404 in the OEL smoke test
    return ModelPool(models, KeyPool.from_env() if live else None, "live" if live else "replay", Cache(cache_dir), unavailable_retries=1)


def run_request(request, llm, validator_on=True, day=T.DAY, max_steps=MAX_STEPS, session=None) -> RunRecord:
    """One request {id, text}. LLM and tool problems are recorded, never raised."""
    s = session or T.Session(day, request_text=request["text"])
    rec = RunRecord(request["id"], validator_on, session=s)
    system, turns = system_prompt(s), [{"role": "user", "parts": [{"text": request["text"]}]}]
    for step in range(1, max_steps + 1):
        try:
            resp, meta = llm.generate(request["id"], system, turns, T.TOOL_SPECS)
        except Exception as e:
            rec.error = f"{type(e).__name__}: {e}"
            return rec
        rec.llm_calls += 1
        if not resp.calls:
            rec.trace.append({"step": step, "thought": resp.text.strip(), "action": None, "meta": meta})
            rec.final_text, rec.finished = resp.text.strip(), True
            return rec
        turns.append({"role": "model", "parts": ([{"text": resp.text}] if resp.text else []) + [{"function_call": c} for c in resp.calls], "raw": resp.raw})
        answers = []
        for c in resp.calls:
            name, args = c["name"], c.get("args") or {}
            issues = validate(name, args, s)                       # always computed, so the log shows every problem; it only BLOCKS when switched on
            blocked = bool(issues) and validator_on
            obs = json.loads(json.dumps(format_issues(issues) if blocked else T.execute(s, name, args), default=str))
            s.heard.append(json.dumps(obs))
            rec.trace.append({"step": step, "thought": resp.text.strip(), "action": {"name": name, "args": args}, "observation": obs, "meta": meta,
                              "validator": {"issues": issues, "blocked": blocked}})
            answers.append({"function_response": {"name": name, "response": obs}})
        turns.append({"role": "user", "parts": answers})
    return rec

"""The dispatcher agent: our own Thought / Action / Observation loop on top of Gemini function calling (Part D).

One run = one natural-language request. Each step:
  Thought      the model writes a short "Thought:" (text part)
  Action       the model calls a tool (function-call part)
  Observation  we run the tool (after the validator, if switched on) and send the JSON result back
The loop ends when the model answers without a tool call, or after `max_steps` model calls. The conversation is kept as a plain list of
turns, so the cache key (src/llm/keypool.py) depends only on what the model has seen.

`llm` is anything with generate(request_id, system, turns, tools) -> (LLMResponse, meta): a ModelPool in real use, a ScriptedLLM in tests.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field

from src import config as C
from src.llm import tools as T
from src.llm.keypool import LLMResponse
from src.llm.validator import format_issues, validate

MAX_STEPS = 8


def system_prompt(cfg=None):
    cfg = cfg or C.DEFAULT
    stops = "\n".join(f"  stop {i}: row {s[0]}, column {s[1]}" for i, s in enumerate(cfg.stops, start=1))
    fr = list(cfg.stops).index(tuple(cfg.fragile_stop)) + 1
    terr = ", ".join(f"{n} (cost {c})" for n, c in C.INSTANCE.terrain_cost.items())
    return f"""You are a dispatcher for ONE delivery vehicle on a {len(C.INSTANCE.grid)}x{len(C.INSTANCE.grid)} grid map. You turn a customer's request into tool calls and report the result honestly.

The vehicle starts at row {cfg.start[0]}, column {cfg.start[1]} and must deliver to all {len(cfg.stops)} stops (numbered 1 to {len(cfg.stops)}):
{stops}
Terrains (cost of entering a cell): {terr}. Some streets are one-way. Moves can slip at random (instance slip probability {cfg.slip_probability}). The tank is limited; stations refuel it automatically.
The parcel for stop {fr} is fragile: while it is on board, mud and ford cost double.

Tools (call them with exactly the parameters they define):
- plan_route: plans the route with a search algorithm, optionally with constraints (stop_order, avoid_terrains, max_fuel, forbidden_cells). It returns a route_id.
- simulate: drives a route_id in the stochastic simulator.
- check_fragile_exposure: damage report for the fragile parcel on a route_id.

How to work:
1. EVERY reply that calls a tool MUST contain TWO things: first a text part that starts with "Thought:" (one short sentence: what you need and why), and then the tool call. A reply with only a tool call and no "Thought:" text is wrong. Call exactly one tool per reply.
   Example reply: text "Thought: The customer wants stop 3 first, so I plan with stop_order [3]." followed by the call plan_route(stop_order=[3]).
2. Pass only what the customer asked for. Do not invent constraints, stop numbers, terrains or algorithm names. If the customer does not name an algorithm, use astar. Call only the tools the request needs (do not simulate or check damage unless asked).
3. Use the tool result to answer. If plan_route says infeasible, or the request asks for something the tools cannot do or that does not exist (for example a stop number that is not on the map, or skipping a delivery), do NOT silently change the request: say clearly that it is not possible and why.
4. Finish with a short plain answer: the route_id, total cost, fuel burned, delivery order and anything else the customer asked for. Never claim a number the tools did not return."""


@dataclass
class RunRecord:
    request_id: str
    validator_on: bool
    trace: list = field(default_factory=list)       # one dict per executed/rejected action (and the final answer)
    final_text: str = ""
    finished: bool = False                           # False = step limit hit
    llm_calls: int = 0
    error: str | None = None
    session: object = None

    @property
    def executed(self):
        return [t for t in self.trace if t.get("action") and not t["validator"]["blocked"]]

    @property
    def rejected(self):
        return [t for t in self.trace if t.get("action") and t["validator"]["issues"] and t["validator"]["blocked"]]


class ScriptedLLM:
    """Test double: returns the scripted LLMResponse objects in order (or a function of the turns)."""

    def __init__(self, script):
        self.script, self.i, self.seen = script, 0, []

    def generate(self, request_id, system, turns, tools):
        self.seen.append(turns)
        r = self.script(turns) if callable(self.script) else self.script[min(self.i, len(self.script) - 1)]
        self.i += 1
        return r, {"model": "scripted", "key_index": None, "cached": False, "attempts": 0, "fallback": False}


def _call(name, **args):
    return {"name": name, "args": args}


def run_request(request, llm, validator_on=True, max_steps=MAX_STEPS, cfg=None):
    """Run the loop for one request dict {id, text, ...}. Never raises for model/tool problems; an LLM/cache failure is recorded."""
    cfg = cfg or C.DEFAULT
    session = T.Session(cfg)
    rec = RunRecord(request["id"], validator_on, session=session)
    system = system_prompt(cfg)
    turns = [{"role": "user", "parts": [{"text": request["text"]}]}]
    for step in range(1, max_steps + 1):
        try:
            resp, meta = llm.generate(request["id"], system, turns, T.TOOL_SPECS)
        except Exception as e:                        # CacheMiss, LLMError ...: stop this run and say why
            rec.error = f"{type(e).__name__}: {e}"
            return rec
        rec.llm_calls += 1
        thought = resp.text.strip()
        if not resp.calls:
            rec.trace.append({"step": step, "thought": thought, "action": None, "meta": meta})
            rec.final_text, rec.finished = thought, True
            return rec
        model_parts = ([{"text": resp.text}] if resp.text else []) + [{"function_call": c} for c in resp.calls]
        turns.append({"role": "model", "parts": model_parts, "raw": resp.raw})
        responses = []
        for c in resp.calls:
            name, args = c["name"], c.get("args") or {}
            issues = validate(name, args, session)            # always computed (for the failure analysis); only BLOCKS when switched on
            blocked = bool(issues) and validator_on
            if blocked:
                obs = format_issues(issues)
            else:
                obs = T.execute(session, name, args)
            rec.trace.append({"step": step, "thought": thought, "action": {"name": name, "args": args}, "observation": obs, "meta": meta,
                              "validator": {"issues": issues, "blocked": blocked}})
            responses.append({"function_response": {"name": name, "response": json.loads(json.dumps(obs, default=str))}})
        turns.append({"role": "user", "parts": responses})
    rec.finished = False
    return rec

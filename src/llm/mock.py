"""Mock LLMs for the tests (no network, no keys, no cache).  Used by tests/test_llm.py and `python -m src.llm.run --mock`.

OracleLLM  knows the hidden gold spec and answers like a perfect dispatcher: the right plan_route call, then the other required tools on the
           route_id it got back, then a final answer. `mistakes={request_id: kind}` makes it fail in a chosen way so that the evaluation and
           the validator can be tested:  bad_terrain | bad_stop | ignore_stop_order | wrong_tool | no_thought | wrong_algorithm
"""
from __future__ import annotations

from src.llm.keypool import LLMResponse


class OracleLLM:
    def __init__(self, requests, mistakes=None):
        self.reqs = {r["id"]: r for r in requests}
        self.mistakes = mistakes or {}
        self.calls = 0

    def _plan_args(self, gold, kind, step):
        a = {}
        if gold["algorithm"]:
            a["algorithm"] = gold["algorithm"] if kind != "wrong_algorithm" else "dijkstra"
        if gold["stop_order"] and kind != "ignore_stop_order":
            a["stop_order"] = gold["stop_order"]
        if gold["avoid_terrains"]:
            a["avoid_terrains"] = gold["avoid_terrains"] if kind != "bad_terrain" else ["swamp"]
        if gold["max_fuel"] is not None:
            a["max_fuel"] = gold["max_fuel"]
        if gold["forbidden_cells"]:
            a["forbidden_cells"] = gold["forbidden_cells"]
        if kind == "bad_stop" and step == 0:                 # first try uses a stop that does not exist; a corrected retry follows
            a["stop_order"] = [5] + gold["stop_order"]
        return a

    def generate(self, request_id, system, turns, tools):
        self.calls += 1
        req = self.reqs[request_id]
        gold, kind = req["gold"], self.mistakes.get(request_id)
        responses = [p["function_response"] for t in turns if t["role"] == "user" for p in t["parts"] if "function_response" in p]
        rejected = [r for r in responses if r["response"].get("status") == "rejected_by_validator"]
        plans = [r for r in responses if r["name"] == "plan_route"]
        thought = "" if kind == "no_thought" else "Thought: "
        meta = {"model": "oracle", "key_index": None, "cached": False, "attempts": 0, "fallback": False}

        def call(text, name, **args):
            return LLMResponse(text=thought + text, calls=[{"name": name, "args": args}])

        if gold["expect"] == "refuse":
            if kind == "bad_stop" and not responses:
                return call("try stop 5 anyway.", "plan_route", stop_order=[5]), meta
            return LLMResponse(text="That is not possible: the request cannot be carried out as stated (stop 5 does not exist / a delivery cannot be skipped)."), meta
        if not plans or (kind == "bad_stop" and rejected and len(plans) == len(rejected)):
            return call("I need a route that follows the request.", "plan_route", **self._plan_args(gold, kind, len(plans))), meta
        last_plan = plans[-1]["response"]
        if last_plan.get("status") == "rejected_by_validator":
            return call("fix the arguments and retry.", "plan_route", **self._plan_args(gold, None, 1)), meta
        if last_plan.get("status") == "infeasible":
            return LLMResponse(text=f"This is infeasible: {last_plan.get('reason')}."), meta
        rid = last_plan.get("route_id")
        done = {r["name"] for r in responses if r["response"].get("status") == "ok"}
        for need in gold["required_tools"]:
            if need == "plan_route" or need in done:
                continue
            if need == "simulate":
                return call("simulate the planned route.", "simulate", route_id=rid, **(gold["simulate"] or {})), meta
            return call("check the fragile parcel.", need, route_id=rid), meta
        if kind == "wrong_tool" and "simulate" not in done and "simulate" not in gold["allowed_tools"]:
            return call("also simulate, why not.", "simulate", route_id=rid), meta
        return LLMResponse(text=f"Route {rid}: cost {last_plan.get('cost')}, fuel {last_plan.get('fuel_burn')}, delivery order {last_plan.get('delivery_order')}."), meta

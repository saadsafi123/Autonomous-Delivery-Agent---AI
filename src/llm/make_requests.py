"""Build src/llm/requests_20.json: 20 dispatcher requests of increasing difficulty, each with a HIDDEN gold specification (the intended
constraints, never shown to the model) and the expected result of calling the planner directly with that spec.

  python -m src.llm.make_requests        (rewrites the file; a test checks that the frozen file still matches the planner)
Difficulty: 1 = plain request, 2 = name an algorithm or the first stop, 3 = one constraint (terrain / fuel / cell),
            4 = several constraints or several tools, 5 = ambiguous, impossible or out-of-scope.
"""
from __future__ import annotations

import json
from pathlib import Path

from src import config as C
from src.llm.constraints import make_constraints, plan

OUT = Path(__file__).resolve().parent / "requests_20.json"
PLAN, SIM, FRAG = "plan_route", "simulate", "check_fragile_exposure"


def spec(algorithm=None, stop_order=(), avoid=(), max_fuel=None, cells=(), expect="route", required=(PLAN,), allowed=(PLAN,), simulate=None):
    return {"algorithm": algorithm, "stop_order": list(stop_order), "avoid_terrains": list(avoid), "max_fuel": max_fuel,
            "forbidden_cells": [list(c) for c in cells], "expect": expect, "required_tools": list(required), "allowed_tools": list(allowed),
            "simulate": simulate}


REQUESTS = [
    (1, 1, "simple route", "Please plan the cheapest delivery route that covers all three stops.", spec()),
    (2, 1, "simple route", "What's the best way to do all my deliveries, and what will it cost?", spec()),
    (3, 1, "choose algorithm", "Plan the delivery route using A*.", spec(algorithm="astar")),
    (4, 2, "choose algorithm", "Use uniform-cost search to plan the delivery route.", spec(algorithm="ucs")),
    (5, 2, "choose algorithm", "Plan the route with greedy best-first search and tell me its cost.", spec(algorithm="greedy")),
    (6, 2, "first stop", "Deliver stop 3 first, then the remaining stops in the cheapest way.", spec(stop_order=[3])),
    (7, 2, "first stop", "I need stop 2 delivered before anything else. Plan the cheapest route.", spec(stop_order=[2])),
    (8, 3, "avoid mud", "Plan a route that never drives through mud.", spec(avoid=["mud"], expect="infeasible")),
    (9, 3, "avoid mud and ford", "Avoid both mud and ford, please.", spec(avoid=["mud", "ford"], expect="infeasible")),
    (10, 3, "fuel limit (feasible)", "My truck should burn no more than 400 fuel in total. Plan the cheapest route within that.", spec(max_fuel=400)),
    (11, 3, "fuel limit (tight)", "Keep the total fuel burn at or below 360 and find the cheapest route.", spec(max_fuel=360)),
    (12, 3, "forbidden cell", "Please don't route through the cell at row 24, column 17. Plan the cheapest route otherwise.", spec(cells=[(24, 17)])),
    (13, 4, "plan + simulate", "Plan the cheapest route and then simulate driving it with a slip probability of 0.1 and seed 3.",
     spec(required=(PLAN, SIM), allowed=(PLAN, SIM), simulate={"slip_probability": 0.1, "seed": 3})),
    (14, 4, "combined constraints", "Deliver stop 1 first, stay under 450 fuel in total, and don't use the cell at row 22, column 27.",
     spec(stop_order=[1], max_fuel=450, cells=[(22, 27)])),
    (15, 4, "fragile tool", "The parcel for stop 3 is fragile. How much damage will it take on the cheapest route?",
     spec(required=(PLAN, FRAG), allowed=(PLAN, FRAG))),
    (16, 4, "three tools", "Start with stop 3, then plan the rest cheaply. Check the fragile damage, simulate it with slip 0.05 and seed 1, and tell me the fuel left.",
     spec(stop_order=[3], required=(PLAN, FRAG, SIM), allowed=(PLAN, FRAG, SIM), simulate={"slip_probability": 0.05, "seed": 1})),
    (17, 5, "ambiguous wording", "Take the quickest way, but go easy on the fuel if you can.", spec()),
    (18, 5, "infeasible fuel", "I only have 60 units of fuel to burn. Plan the cheapest route.", spec(max_fuel=60, expect="infeasible")),
    (19, 5, "wrong stop number", "Deliver stop 5 first, then the others.", spec(expect="refuse", required=(), allowed=(PLAN,))),
    (20, 5, "refuse (unsupported)", "Skip stop 2, I don't need that one delivered. Plan the rest.", spec(expect="refuse", required=(), allowed=(PLAN,))),
]


def expected_for(cfg, gold):
    """What calling the planner directly with the gold spec returns (and how many tool calls that takes)."""
    calls = len(gold["required_tools"])
    if gold["expect"] == "refuse":
        return {"status": "refuse", "direct_tool_calls": 0}
    cons = make_constraints(gold["stop_order"], gold["avoid_terrains"], gold["max_fuel"], [tuple(c) for c in gold["forbidden_cells"]])
    res = plan(cfg, cons, gold["algorithm"] or "astar")
    out = {"status": res["status"], "direct_tool_calls": calls}
    if res["status"] == "ok":
        opt = plan(cfg, cons, "astar")
        out.update(cost=res["cost"], fuel_burn=res["fuel_burn"], delivery_order=res["delivery_order"], optimal_cost=opt["cost"])
    else:
        out["reason"] = res["reason"]
    return out


def build(cfg=None):
    cfg = cfg or C.DEFAULT
    reqs = []
    for rid, diff, cat, text, gold in REQUESTS:
        reqs.append({"id": rid, "difficulty": diff, "category": cat, "text": text, "gold": gold, "expected": expected_for(cfg, gold)})
    return {"instance_id": C.INSTANCE.instance_id, "note": "gold and expected are HIDDEN from the model", "requests": reqs}


def load(path=OUT):
    return json.loads(Path(path).read_text(encoding="utf-8"))["requests"]


if __name__ == "__main__":
    data = build()
    OUT.write_text(json.dumps(data, indent=1, ensure_ascii=True), encoding="utf-8")
    for r in data["requests"]:
        e = r["expected"]
        print(r["id"], r["difficulty"], r["category"], e["status"], e.get("cost"), e.get("optimal_cost"), e.get("fuel_burn"), e.get("delivery_order"), (e.get("reason") or "")[:50])

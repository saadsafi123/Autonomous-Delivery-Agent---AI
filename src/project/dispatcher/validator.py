"""Check the arguments produced by the LLM BEFORE a tool runs. An issue list blocks the call and goes back to the model as the observation.

  structure    unknown_tool, not_an_object, missing_parameter, unknown_parameter, bad_type
  existence    bad_parcel, bad_vehicle, bad_segment, bad_district, bad_slot        (does this thing exist in our instance?)
  consistency  bad_combination                                                      (e.g. `first` lists a parcel that is not on the trip)
  origin       invented_value: a number that is in neither the request nor any tool result so far. The OEL validator could not see this:
               "vehicle 1" is a legal value even if the customer never mentioned a vehicle.
Not caught: a legal value that was mentioned but means something else, a condition the model left out, a wrong but valid tool.
"""
from __future__ import annotations

import re

from src.project.city import DISTRICTS, N_SEGMENTS
from src.project.dispatcher.tools import PARAMS, REQUIRED, TOOL_NAMES, TOOL_SPECS

WORDS = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve".split())}
WORDS |= {"first": 1, "second": 2, "third": 3}
KIND = {"parcel_ids": "parcel", "first": "parcel", "urgent_parcels": "parcel", "parcel_id": "parcel", "vehicles_down": "vehicle",
        "closed_segments": "segment", "segment": "segment", "slot": "slot", "from_slot": "slot"}
TYPES = {t["name"]: {k: v["type"] for k, v in t["parameters"]["properties"].items()} for t in TOOL_SPECS}


def numbers_in(text: str) -> set:
    return {int(x) for x in re.findall(r"\d+", text)} | {WORDS[w] for w in re.findall(r"[a-z]+", text.lower()) if w in WORDS}


def _is_int(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and int(v) == v


def validate(name, args, s) -> list:
    out = []

    def bad(kind, param, msg):
        out.append({"type": kind, "parameter": param, "message": msg})

    if name not in TOOL_NAMES:
        bad("unknown_tool", name, f"There is no tool {name!r}. Tools: {', '.join(TOOL_NAMES)}.")
        return out
    if not isinstance(args, dict):
        bad("not_an_object", "arguments", "Arguments must be a JSON object.")
        return out
    for p in sorted(REQUIRED[name] - set(args)):
        bad("missing_parameter", p, f"{name} needs {p!r}.")
    limits = {"parcel": (0, len(s.parcels) - 1), "vehicle": (0, s.pcfg.fleet_size - 1), "segment": (0, N_SEGMENTS - 1), "slot": (0, s.pcfg.horizon_slots - 1)}
    known = set().union(*(numbers_in(t) for t in s.heard))
    for p, v in args.items():
        if p not in PARAMS[name]:
            bad("unknown_parameter", p, f"{name} has no parameter {p!r}. Parameters: {', '.join(sorted(PARAMS[name]))}.")
            continue
        kind = TYPES[name][p]
        ok = {"array": isinstance(v, list) and all(_is_int(x) for x in v), "integer": _is_int(v), "boolean": isinstance(v, bool), "string": isinstance(v, str)}[kind]
        if not ok:
            bad("bad_type", p, f"{p} must be {'a list of whole numbers' if kind == 'array' else 'a ' + kind}, got {v!r}.")
            continue
        if p == "district" and v not in DISTRICTS:
            bad("bad_district", p, f"There is no district {v!r}. Districts: {', '.join(DISTRICTS)}.")
        if p in KIND:
            lo, hi = limits[KIND[p]]
            for x in (v if isinstance(v, list) else [v]):
                if not lo <= x <= hi:
                    bad(f"bad_{KIND[p]}", p, f"There is no {KIND[p]} {x}. Valid: {lo} to {hi}.")
                elif int(x) not in known:
                    bad("invented_value", p, f"{KIND[p]} {x} was not mentioned in the request or in a tool result. Do not guess: ask, or leave it out.")
    if out:
        return out
    if name == "plan_route":
        if len(set(args["parcel_ids"])) > s.pcfg.vehicle_capacity or not args["parcel_ids"]:
            bad("bad_combination", "parcel_ids", f"One trip carries 1 to {s.pcfg.vehicle_capacity} parcels.")
        if set(args.get("first") or []) - set(args["parcel_ids"]):
            bad("bad_combination", "first", "Every parcel in `first` must also be in parcel_ids.")
        if args.get("risk_aware") and "slot" not in args:
            bad("bad_combination", "slot", "A risk-aware route needs the slot.")
    if name == "query_risk" and sum(k in args for k in ("district", "segment", "parcel_id")) != 1:
        bad("bad_combination", "district", "Give exactly one of district, segment, parcel_id.")
    return out


def format_issues(issues) -> dict:
    return {"status": "rejected_by_validator", "tool_was_executed": False,
            "issues": [f"{i['type']} ({i['parameter']}): {i['message']}" for i in issues], "hint": "Correct the arguments, or tell the customer why it is not possible."}

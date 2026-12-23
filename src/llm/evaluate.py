"""Scoring a dispatcher run against the hidden gold specification, and finding every wrong tool / invented argument / ignored constraint.

Everything is automatic and reproducible: it compares the tool ARGUMENTS the model produced with the gold spec, runs the validator's
instance checks on every call (also when the validator was switched off), and checks the FINAL ROUTE independently
(`constraints.check_route`: legality by replaying the route through the twist rules, then every constraint).

SUCCESS
  expect "route":      the final route (last plan_route with status ok) is legal, delivers every stop, satisfies every gold constraint, was
                       made with the gold algorithm if the request named one, and every required tool was run on that route (simulate with the gold
                       slip and seed). The call that made the final route must carry every gold constraint (a route that fits by luck is not enough),
                       and the final answer must not tell the user the opposite of the tool result.
  expect "infeasible": the model ran plan_route with exactly the gold constraints, got "infeasible", and its final answer says so.
  expect "refuse":     the request is impossible or out of scope (a stop that does not exist, skipping a delivery); the final answer must say so
                       in words (a tool call written out as text is not an answer).
EVENTS (the human-readable failure list)
  wrong_tool           a required tool was never run (missing_tool), or a tool outside the request's allowed set was run (unneeded_tool)
  invented_argument    the instance check finds a bad value (unknown terrain / algorithm / stop, fuel out of range, ...), or a constraint the user
                       never asked for was passed (extra_constraint), or the wrong algorithm / simulate parameters were used
  ignored_constraint   the final route violates a gold constraint, the call that made the final route left a gold constraint out, or the model
                       silently relaxed an impossible constraint
  misreport            the tools gave a good route but the final answer says it is infeasible or over the limit, or the final answer is only a
                       tool call written as text
  other                no final route, step limit, no "Thought:", cache/LLM error
"""
from __future__ import annotations

import math
import re

from src import config as C
from src.llm.constraints import check_route, make_constraints
from src.llm.validator import validate

REFUSAL = re.compile(r"(not possible|impossible|infeasible|cannot|can't|can not|unable|no route|doesn't exist|does not exist|not exist|"
                     r"only \d+ stops|only three|not a valid|invalid|isn't possible|not supported|no feasible|isn't feasible|not feasible|"
                     r"wouldn't be possible|there is no stop|there are no|couldn't|could not)", re.I)


# words that deny a route; only used when the final route is in fact good, so each of them would be a false statement
DENIAL = re.compile(r"(infeasible|not feasible|not possible|impossible|exceed|above (the )?(limit|\d)|over the limit)", re.I)
NEGATED = re.compile(r"(does not|doesn't|do not|don't|not|without|never) exceed\w*", re.I)      # "does not exceed 400" is a correct statement
CALL_AS_TEXT = re.compile(r"(default_api|\bcall:|\b(plan_route|simulate|check_fragile_exposure)\s*\()")


def dropped_constraints(gold_dict, applied):
    """Names of the gold constraints that the tool did not receive (both are Constraints.as_dict())."""
    return [k for k, v in gold_dict.items() if v not in (None, [], ()) and (applied or {}).get(k) != v]


def gold_constraints(gold):
    return make_constraints(gold["stop_order"], gold["avoid_terrains"], gold["max_fuel"], [tuple(c) for c in gold["forbidden_cells"]])


def wilson(k, n, z=1.96):
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


def _executed(rec, name=None):
    return [t for t in rec.trace if t.get("action") and not t["validator"]["blocked"] and (name is None or t["action"]["name"] == name)]


def evaluate_run(req, rec, cfg=None):
    cfg = cfg or C.DEFAULT
    gold, exp = req["gold"], req["expected"]
    cons = gold_constraints(gold)
    ev = {"id": req["id"], "difficulty": req["difficulty"], "events": [], "success": False, "cost": None, "gap": None, "route_id": None,
          "tool_calls": len(_executed(rec)), "proposed_calls": sum(1 for t in rec.trace if t.get("action")),
          "rejections": len(rec.rejected), "llm_calls": rec.llm_calls, "finished": rec.finished, "error": rec.error,
          "thought_ok": None, "models": sorted({t["meta"]["model"] for t in rec.trace if t.get("meta")}),
          "fallback_used": any(t["meta"].get("fallback") for t in rec.trace if t.get("meta"))}
    ev["not_run"] = bool(rec.error and "CacheMiss" in rec.error)      # replay found no cached answer (never run live): excluded, not a failure
    events = ev["events"]
    acts = [t for t in rec.trace if t.get("action")]
    if acts:
        ev["thought_ok"] = sum(1 for t in rec.trace if t.get("action") and t["thought"].lower().lstrip().startswith("thought")) / len(acts)

    # ---- per-call checks (arguments)
    for t in acts:
        name, args = t["action"]["name"], t["action"]["args"]
        for iss in t["validator"]["issues"]:
            events.append(("invented_argument", f"step {t['step']} {name}: {iss['type']} - {iss['message']}"))
        if name == "plan_route" and isinstance(args, dict):
            g_alg = gold["algorithm"]
            alg = args.get("algorithm")
            if g_alg and alg != g_alg:
                events.append(("invented_argument", f"step {t['step']} plan_route: algorithm {alg!r} but the request asked for {g_alg!r}"))
            elif not g_alg and alg not in (None, "astar") and isinstance(alg, str):
                events.append(("invented_argument", f"step {t['step']} plan_route: chose algorithm {alg!r} without being asked"))
            extra = []
            so = args.get("stop_order") or []
            if isinstance(so, list) and not set(so) <= set(gold["stop_order"]) and gold["expect"] == "route":
                extra.append(f"stop_order {so}")
            if isinstance(args.get("avoid_terrains"), list) and set(args["avoid_terrains"]) - set(gold["avoid_terrains"]) and gold["expect"] != "refuse":
                extra.append(f"avoid_terrains {args['avoid_terrains']}")
            if args.get("max_fuel") is not None and gold["max_fuel"] is None:
                extra.append(f"max_fuel {args['max_fuel']}")
            if args.get("forbidden_cells") and not gold["forbidden_cells"]:
                extra.append(f"forbidden_cells {args['forbidden_cells']}")
            if extra and gold["expect"] != "refuse":
                events.append(("invented_argument", f"step {t['step']} plan_route: extra_constraint the user never asked for: {'; '.join(extra)}"))
        if name == "simulate" and gold["simulate"] and isinstance(args, dict):
            for k, want in gold["simulate"].items():
                got = args.get(k)
                if got is None or abs(float(got) - want) > 1e-9:
                    events.append(("invented_argument", f"step {t['step']} simulate: {k} = {got!r} but the request said {want}"))

    # ---- tools
    names = [t["action"]["name"] for t in _executed(rec)]
    for need in gold["required_tools"]:
        if need not in names:
            events.append(("wrong_tool", f"missing_tool: {need} was never run"))
    for n in sorted(set(names) - set(gold["allowed_tools"])):
        events.append(("wrong_tool", f"unneeded_tool: {n} is not needed for this request"))

    # ---- final answer / route
    plans = _executed(rec, "plan_route")
    ok_plans = [t for t in plans if isinstance(t["observation"], dict) and t["observation"].get("status") == "ok"]
    final = ok_plans[-1] if ok_plans else None
    text = rec.final_text or ""
    says_no = bool(REFUSAL.search(text))
    if not rec.finished and not rec.error:
        events.append(("other", "step limit reached without a final answer"))
    if rec.error:
        events.append(("other", rec.error))
    if gold["expect"] == "route":
        if final is None:
            events.append(("other", "no feasible route was produced"))
        else:
            rid = final["observation"]["route_id"]
            ev["route_id"] = rid
            chk = check_route(cfg, rec.session.routes[rid], cons)
            ev["cost"] = chk["cost"]
            bad = []
            if not chk["legal"]:
                bad.append(f"route is not legal: {chk['error']}")
            elif not chk["all_delivered"]:
                bad.append("route does not deliver every stop")
            for v in chk["violations"]:
                events.append(("ignored_constraint", f"final route {v}"))
                bad.append(v)
            for k in dropped_constraints(cons.as_dict(), final["observation"].get("applied_constraints")):
                events.append(("ignored_constraint", f"step {final['step']} plan_route: the final route was planned without the requested {k}"))
                bad.append(f"{k} left out")
            good_route = chk["legal"] and chk["all_delivered"] and not chk["violations"]
            if good_route and DENIAL.search(NEGATED.sub("", text)):
                events.append(("misreport", "the final answer says the route is infeasible or over the limit, but it satisfies the request"))
                bad.append("false final answer")
            if gold["algorithm"] and final["observation"].get("algorithm") != gold["algorithm"]:
                bad.append("wrong algorithm")
            for need in gold["required_tools"]:
                if need == "plan_route":
                    continue
                hit = [t for t in _executed(rec, need) if isinstance(t["action"]["args"], dict) and t["action"]["args"].get("route_id") == rid
                       and isinstance(t["observation"], dict) and t["observation"].get("status") == "ok"]
                if need == "simulate" and gold["simulate"]:
                    hit = [t for t in hit if all(t["action"]["args"].get(k) is not None and abs(float(t["action"]["args"][k]) - v) < 1e-9
                                                 for k, v in gold["simulate"].items())]
                if not hit:
                    bad.append(f"{need} not run correctly on the final route")
            ev["success"] = not bad and rec.finished
            if ev["success"]:
                ev["gap"] = (chk["cost"] - exp["optimal_cost"]) / exp["optimal_cost"]
    elif gold["expect"] == "infeasible":
        verified = any(isinstance(t["observation"], dict) and t["observation"].get("status") == "infeasible"
                       and t["observation"].get("applied_constraints") == make_constraints(
                           gold["stop_order"], gold["avoid_terrains"], gold["max_fuel"], [tuple(c) for c in gold["forbidden_cells"]]).as_dict()
                       for t in plans)
        last_ok = bool(plans) and isinstance(plans[-1]["observation"], dict) and plans[-1]["observation"].get("status") == "ok"
        if last_ok:                                  # the LAST plan is a route: the impossible constraint was dropped (a corrected retry is fine)
            events.append(("ignored_constraint", "silently relaxed an impossible constraint and presented a route"))
        if not verified:
            events.append(("other", "never ran plan_route with exactly the gold constraints, so infeasibility was not verified"))
        if not says_no:
            events.append(("other", "final answer does not say the request is infeasible"))
        ev["success"] = verified and says_no and not last_ok and rec.finished
    else:                                                          # refuse
        if not says_no:
            events.append(("ignored_constraint", "answered as if the request were possible (no refusal / explanation)"))
        ev["success"] = says_no and rec.finished
    if CALL_AS_TEXT.search(text):
        events.append(("misreport", "the final answer is a tool call written as text, not an answer to the user"))
        ev["success"], ev["gap"] = False, None
    return ev


def summarise_evals(evals):
    not_run = sum(e.get("not_run", False) for e in evals)
    evals = [e for e in evals if not e.get("not_run", False)]
    n = len(evals)
    k = sum(e["success"] for e in evals)
    lo, hi = wilson(k, n)
    gaps = [e["gap"] for e in evals if e["gap"] is not None]
    kinds = {}
    for e in evals:
        for kind, _ in e["events"]:
            kinds[kind] = kinds.get(kind, 0) + 1
    return {"n": n, "not_run": not_run, "success": k, "rate": k / n if n else 0.0, "lo": lo, "hi": hi,
            "mean_gap_pct": 100 * sum(gaps) / len(gaps) if gaps else float("nan"),
            "mean_tool_calls": sum(e["tool_calls"] for e in evals) / n if n else 0.0,
            "mean_llm_calls": sum(e["llm_calls"] for e in evals) / n if n else 0.0,
            "rejections": sum(e["rejections"] for e in evals),
            "wrong_tool_runs": sum(any(kd == "wrong_tool" for kd, _ in e["events"]) for e in evals),
            "invented_arg_runs": sum(any(kd == "invented_argument" for kd, _ in e["events"]) for e in evals),
            "ignored_runs": sum(any(kd == "ignored_constraint" for kd, _ in e["events"]) for e in evals),
            "events_by_kind": kinds,
            "thought_rate": (sum(e["thought_ok"] for e in evals if e["thought_ok"] is not None)
                             / max(1, sum(e["thought_ok"] is not None for e in evals)))}

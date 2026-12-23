"""The four tools of the control-tower dispatcher (Task 4). Each one calls the real system; none of them contains planning logic of its own.

  plan_route   one van trip through given parcels          -> api.leg (OEL planner tables, tank, stations, optional risk-aware costs)
  simulate     play today with the day simulator           -> fleet/day_sim.py
  reschedule   solve the fleet CSP again after a change    -> csp/ (backtracking, then min-conflicts)
  query_risk   P(delay) of a district, segment or parcel   -> risk/ (exact inference in the Bayesian network)
"""
from __future__ import annotations

import itertools
import math

from src.project import api, city, parcels as P
from src.project.csp import backtracking as BT
from src.project.csp import min_conflicts as MC
from src.project.csp.model import DEFER, VehicleState, make_instance
from src.project.instance import PROJECT
from src.project.risk import risk_costs

DAY = 1                     # the dispatcher works on simulated day 1 (a storm day, so risk questions have interesting answers)
INT_LIST = {"type": "array", "items": {"type": "integer"}}
TOOL_SPECS = [
    {"name": "plan_route",
     "description": "Best route for ONE van trip: depot, all given parcels, back to the depot. Returns the visiting order, travel time, cost and refuelling stops.",
     "parameters": {"type": "object", "properties": {
         "parcel_ids": {**INT_LIST, "description": "1 to 4 parcel numbers to deliver on this trip"},
         "first": {**INT_LIST, "description": "parcels (a subset of parcel_ids) that must be delivered first, in this order"},
         "risk_aware": {"type": "boolean", "description": "true = avoid streets with a high probability of delay (default false)"},
         "slot": {"type": "integer", "description": "time slot the trip starts in; needed only when risk_aware is true"}}, "required": ["parcel_ids"]}},
    {"name": "simulate",
     "description": "Simulate today's deliveries with slips, the rival, delays and today's three disruptions. Returns on-time rate, late and undelivered parcels, cost and rival interceptions.",
     "parameters": {"type": "object", "properties": {
         "with_disruptions": {"type": "boolean", "description": "false = a normal day without the three disruptions (default true)"}}}},
    {"name": "reschedule",
     "description": "Make a new fleet schedule from a given slot on, after a change. Returns which van gets which parcels, and the parcels that cannot be delivered in time or by any available van.",
     "parameters": {"type": "object", "properties": {
         "from_slot": {"type": "integer", "description": "first slot in which the change applies"},
         "vehicles_down": {**INT_LIST, "description": "vehicle numbers that are out of service"},
         "closed_segments": {**INT_LIST, "description": "road segment numbers that are closed"},
         "urgent_parcels": {**INT_LIST, "description": "parcels to deliver as early as their time window allows"}}, "required": ["from_slot"]}},
    {"name": "query_risk",
     "description": "Probability that a van is delayed, from the Bayesian network and what is known now (weather, rush hour, events, traffic sensors). Give exactly one of district, segment, parcel_id.",
     "parameters": {"type": "object", "properties": {
         "slot": {"type": "integer", "description": "time slot"},
         "district": {"type": "string", "description": "north, east, south or west (a 'corridor' means a district)"},
         "segment": {"type": "integer", "description": "road segment number"},
         "parcel_id": {"type": "integer", "description": "parcel number: the risk around its address"}}, "required": ["slot"]}},
]
TOOL_NAMES = tuple(t["name"] for t in TOOL_SPECS)
PARAMS = {t["name"]: set(t["parameters"]["properties"]) for t in TOOL_SPECS}
REQUIRED = {t["name"]: set(t["parameters"].get("required", [])) for t in TOOL_SPECS}


class Session:
    """Today, as the dispatcher sees it. `heard` collects every text the model has been given (request + tool results)."""

    def __init__(self, day=DAY, pcfg=PROJECT, request_text=""):
        self.day, self.pcfg = day, pcfg
        self.parcels = P.generate("daily", day, pcfg=pcfg)
        self.by_pid = {p.pid: p for p in self.parcels}
        self.cond = risk_costs.day_conditions(day, pcfg.horizon_slots, pcfg.seed_tag)
        self.heard = [request_text]


def _err(msg):
    return {"status": "error", "message": msg}


def plan_route(s: Session, parcel_ids, first=(), risk_aware=False, slot=None):
    ids, first = list(dict.fromkeys(parcel_ids)), list(dict.fromkeys(first or []))
    if not 1 <= len(ids) <= s.pcfg.vehicle_capacity:
        return _err(f"a trip carries 1 to {s.pcfg.vehicle_capacity} parcels")
    risk = risk_costs.risk_layer(s.cond, slot or 0, s.pcfg) if risk_aware else None
    best = None
    for tail in itertools.permutations([p for p in ids if p not in first]):
        order, pos, fuel, cost, time, stations = [*first, *tail], s.pcfg.depot, None, 0.0, 0.0, []
        for i, pid in enumerate([*order, None]):
            fragile = any(s.by_pid[q].cls == "fragile" for q in order[i:])
            dest = s.pcfg.depot if pid is None else s.by_pid[pid].dest
            lg = api.leg(pos, dest, fuel, api.CostModel(fragile=fragile, risk=risk))
            if not lg.ok:
                break
            cost, time, fuel, pos = cost + lg.cost, time + lg.burn, lg.arrive_fuel, dest
            stations += [list(v) for v in lg.via]
        else:
            if best is None or cost < best[0]:
                best = (cost, time, order, stations)
    if best is None:
        return {"status": "infeasible", "message": "no route fits the tank"}
    vans = [v for v in range(s.pcfg.fleet_size) if all(s.pcfg.can_carry(v, s.by_pid[p].cls) for p in ids)]
    return {"status": "ok", "delivery_order": best[2], "travel_time": round(best[1]), "cost": round(best[0]), "refuel_stops": best[3],
            "risk_aware": bool(risk_aware), "vehicles_that_can_drive_it": vans}


def simulate(s: Session, with_disruptions=True):
    from src.project.fleet.day_sim import C2, Setup, run_day
    r = run_day(s.day, Setup(**{**C2.__dict__, "disruptions": bool(with_disruptions)}), s.pcfg)
    return {"status": "ok", "parcels": len(r.parcels), "on_time": sum(r.on_time(p.pid) for p in r.parcels), "on_time_percent": round(100 * r.on_time_rate),
            "late": sorted(p for p in r.delivered if not r.on_time(p)), "not_delivered": sorted(p.pid for p in r.parcels if p.pid not in r.delivered),
            "no_vehicle_can_carry": r.unservable, "route_cost": round(r.route_cost), "rival_interceptions": r.interceptions, "with_disruptions": bool(with_disruptions)}


def reschedule(s: Session, from_slot, vehicles_down=(), closed_segments=(), urgent_parcels=()):
    """Parcels whose morning slot is from_slot or later are scheduled again; the vans are assumed back at the depot when it starts."""
    morning = BT.solve(make_instance(s.parcels, s.pcfg, name="dispatcher morning"), near=True, max_assignments=2000, max_seconds=math.inf).assignment
    down, urgent = set(vehicles_down or ()), set(urgent_parcels or ())
    vans = [v for v in range(s.pcfg.fleet_size) if v not in down]
    open_ = [p for p in s.parcels if morning is None or morning[p.pid][1] >= from_slot]
    nobody = [p.pid for p in open_ if not any(s.pcfg.can_carry(v, p.cls) for v in vans)]
    start = from_slot + (from_slot > 0)                     # after a mid-day change every van first needs one slot to reload
    todo = []
    for p in open_:
        if p.pid not in nobody:
            first_ = max(p.first, start)
            todo.append(P.Parcel(p.pid, p.dest, p.cls, first_, min(p.last, first_) if p.pid in urgent else p.last))    # urgent = first possible slot only
    L = P.slot_length(s.pcfg)
    states = tuple(VehicleState(v, ready_time=from_slot * L, first_run_needs_bay=from_slot > 0, min_slot=start) for v in vans)
    closed = frozenset(c for i in (closed_segments or ()) for c in city.segment_cells(i))
    missed = [p.pid for p in todo if p.last < p.first]
    todo = [p for p in todo if p.last >= p.first]
    plan, method = {}, "nothing to schedule"
    if todo and vans:
        kw = dict(vehicles=states, model=api.CostModel(closed=closed))
        r, method = BT.solve(make_instance(todo, s.pcfg, name="dispatcher", **kw), near=True, max_assignments=2000, max_seconds=math.inf), "backtracking"
        if r.assignment is None:
            r, method = MC.solve(make_instance(todo, s.pcfg, name="dispatcher", allow_defer=True, **kw), max_steps=3000, max_seconds=math.inf), "min-conflicts"
        plan = {p: v for p, v in r.assignment.items() if v != DEFER}
        missed += [p for p, v in r.assignment.items() if v == DEFER]
    return {"status": "ok", "from_slot": from_slot, "method": method, "open_parcels": len(open_), "scheduled": len(plan),
            "schedule": {f"vehicle {v}": [{"parcel": p, "slot": plan[p][1]} for p in sorted(plan, key=lambda q: (plan[q][1], q)) if plan[p][0] == v] for v in vans},
            "cannot_be_on_time": sorted(missed), "no_vehicle_can_carry": nobody}


def query_risk(s: Session, slot, district=None, segment=None, parcel_id=None):
    if district is not None:
        p, where, zone = s.cond.district_p_delay(district, slot), f"district {district}", None
    else:
        cell = city.segments()[segment].cells[0] if segment is not None else s.by_pid[parcel_id].dest
        zone = city.zone_of(cell)
        p, where = s.cond.p_delay(zone, slot), f"segment {segment}" if segment is not None else f"parcel {parcel_id}"
    ev = s.cond.evidence(zone, slot) if zone else {k: v for k, v in s.cond.evidence(next(iter(city.zones())), slot).items() if k in ("weather", "rush_hour")}
    return {"status": "ok", "where": where, "slot": slot, "p_delay_percent": round(100 * p), "level": "low" if p < 0.2 else "medium" if p < 0.4 else "high", "known": ev}


def execute(s: Session, name, args):
    """Run a tool. Tool problems come back as an observation, never as a crash (with the validator off the model can send anything)."""
    fn = {"plan_route": plan_route, "simulate": simulate, "reschedule": reschedule, "query_risk": query_risk}.get(name)
    if fn is None:
        return _err(f"unknown tool {name}")
    try:
        return fn(s, **{k: v for k, v in dict(args).items() if k in PARAMS[name]})
    except Exception as e:
        return _err(f"{type(e).__name__}: {e}")

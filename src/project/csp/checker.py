"""Two checks of a COMPLETE schedule. Every solver result goes through check(); the tests also run replay() on it.

check(inst, assignment)    every rule (a)-(f), every violation listed. (a)/(b) are re-derived from the parcel data; (c)-(f) use the SAME
                           trip model as the solvers (model.evaluate_vehicle), so a bug in that model would not show up here.
replay(inst, assignment)   the independent audit: takes only the assignment and each trip's visiting order, then DRIVES every trip cell
                           by cell on the raw city data (one-way moves, terrain costs, tank, stations, closures) with its own clock,
                           load and depot-bay book-keeping. From the solvers' side it only reuses the visiting order and the api.leg
                           routes; deadlines, tank, load and bays are all recounted here.
"""
from __future__ import annotations

from dataclasses import dataclass

from src.project import api
from src.project.csp.model import DEFER, CSPInstance, bay_violations, evaluate_vehicle, items_by_vehicle


@dataclass
class CheckResult:
    violations: list                # (rule, where, text)
    scheduled: int
    deferred: int
    unassigned: int
    trips: int
    route_cost: float               # sum of trip costs (only meaningful when valid)

    @property
    def valid(self) -> bool:
        return not self.violations and self.unassigned == 0

    def by_rule(self) -> dict:
        out = {}
        for r, _, _ in self.violations:
            out[r] = out.get(r, 0) + 1
        return out


def check(inst: CSPInstance, assignment: dict) -> CheckResult:
    viol = []
    vids = {v.vid for v in inst.vehicles}
    unassigned = deferred = 0
    for p in inst.parcels:
        val = assignment.get(p.pid)
        if val is None:
            unassigned += 1
            continue
        if val == DEFER:
            if not inst.allow_defer:
                viol.append(("defer", p.pid, f"parcel {p.pid} deferred, but this instance must deliver everything"))
            deferred += 1
            continue
        v, s = val
        if not p.first <= s <= p.last:
            viol.append(("a", p.pid, f"parcel {p.pid} in slot {s}, window {p.first}-{p.last}"))
        if v not in vids:
            viol.append(("b", p.pid, f"parcel {p.pid} on vehicle {v}, which is not available"))
        elif p.cls not in inst.capabilities[v]:
            viol.append(("b", p.pid, f"parcel {p.pid} ({p.cls}) on V{v}, which cannot carry it"))
        elif s < inst.vehicle(v).min_slot:
            viol.append(("a", p.pid, f"parcel {p.pid} in slot {s}, V{v} is free only from slot {inst.vehicle(v).min_slot}"))
    evals = {v: evaluate_vehicle(inst, v, items) for v, items in items_by_vehicle(assignment).items() if v in vids}
    for v, ve in evals.items():
        viol += [(r, f"V{v} run {k}", text) for r, k, text in ve.violations]
    viol += [(r, f"slot {t}", text) for r, t, text in bay_violations(inst, evals, certain_only=False)]
    trips = sum(len(ve.runs) for ve in evals.values())
    cost = sum(r.trip.cost for ve in evals.values() for r in ve.runs if r.trip is not None and r.trip.ok)
    scheduled = len(inst.parcels) - unassigned - deferred
    return CheckResult(viol, scheduled, deferred, unassigned, trips, cost)


def replay(inst: CSPInstance, assignment: dict) -> list:
    """Drive the whole schedule on the raw map. Returns a list of problems (empty = the schedule really works)."""
    ct, L, bad = api.city(), inst.slot_len, []
    served = {p: v for p, v in assignment.items() if v is not None and v != DEFER}
    reloads = {}
    for vs in inst.vehicles:
        slots = sorted({s for v, s in served.values() if v == vs.vid})
        trips = []                                                  # group consecutive slots by hand
        for s in slots:
            if trips and trips[-1][-1] == s - 1:
                trips[-1].append(s)
            else:
                trips.append([s])
        clock = vs.ready_time
        items = tuple(sorted((s, p) for p, (v, s) in served.items() if v == vs.vid))
        orders = [r.trip.order if r.trip else () for r in evaluate_vehicle(inst, vs.vid, items).runs] if items else []
        for i, trip in enumerate(trips):
            load = {p for p, (v, s) in served.items() if v == vs.vid and s in trip}
            who = f"V{vs.vid} trip {i + 1}"
            if len(load) > inst.capacity:
                bad.append(f"{who}: {len(load)} parcels on board")
            if i > 0 or vs.first_run_needs_bay:                    # reload in the slot before the trip, leave when it ends
                t = trip[0] - 1
                reloads[t] = reloads.get(t, 0) + 1
                if clock > trip[0] * L:
                    bad.append(f"{who}: not back in time to reload ({clock:g} > {trip[0] * L:g})")
                clock = trip[0] * L
            if set(orders[i]) != load:
                bad.append(f"{who}: visiting order does not cover the load")
                continue
            full = float("inf") if ct.capacity is None else ct.capacity          # no fuel twist: the tank never empties
            pos, tank = inst.depot, full
            for target in [*orders[i], None]:
                dest = inst.depot if target is None else inst.by_pid[target].dest
                fragile = any(inst.by_pid[p].cls == "fragile" for p in load)
                model = inst.model.with_(fragile=True) if fragile else inst.model
                cells = api.leg(pos, dest, tank, model).cells(pos, dest, model)
                if cells is None:
                    bad.append(f"{who}: no drivable leg {pos} -> {dest}")
                    break
                for a, b in zip(cells, cells[1:]):
                    if b not in ct.out[a] or b in inst.model.closed:
                        bad.append(f"{who}: illegal step {a} -> {b}")
                    tank -= ct.terrain[b]
                    clock += ct.terrain[b]
                    if tank < 0:
                        bad.append(f"{who}: tank empty at {b}")
                    if b in ct.stations:
                        tank = full
                pos = dest
                if target is not None:
                    s = served[target][1]
                    p = inst.by_pid[target]
                    clock = max(clock, s * L)
                    if clock > (s + 1) * L or not p.first <= s <= p.last or p.cls not in inst.capabilities[vs.vid]:
                        bad.append(f"{who}: parcel {target} delivered at {clock:g}, slot {s}")
                    load.discard(target)
        if clock > inst.horizon * L:
            bad.append(f"V{vs.vid} ends the day at {clock:g}")
    bad += [f"slot {t}: {n} reloads for {inst.bays[t]} bay(s)" for t, n in reloads.items() if n > inst.bays[t]]
    return bad

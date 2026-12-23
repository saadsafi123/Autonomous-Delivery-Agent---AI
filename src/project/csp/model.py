"""Task 2: the fleet-scheduling CSP (model only; solvers are in backtracking.py and min_conflicts.py).

The formal model is frozen in docs/project/task2_csp_model.md. In short:
  variable  X_p = (vehicle, slot) for every parcel p
  domain    slots of p's 3-slot window x vehicles able to carry p's class          -> constraints (a) and (b)
  runs      the maximal blocks of consecutive slots a vehicle delivers in; one run = one trip from the depot and back
  (c) <= capacity parcels per trip, (d) every slot deadline and the return deadline are met (OEL travel costs),
  (e) <= bays vehicles reload at the depot per slot, (f) every leg is drivable on the tank (fuel twist, stations, reserve)

`evaluate_vehicle` is the ONE place that turns a vehicle's assigned slots into trips and checks (c)-(f). The solvers call it
with an `is_open` test (can an unassigned parcel still go into this vehicle's slot?) so that only DECIDED violations prune;
the checker calls it with nothing open.
"""
from __future__ import annotations

import itertools
from dataclasses import dataclass, field
from functools import lru_cache

from src.project import api, parcels as P
from src.project.instance import PROJECT, ProjectConfig

DEFER = ("defer", -1)          # the "deliver another day" value (only min-conflicts on an instance that allows deferring)
RULES = {"a": "time window", "b": "vehicle capability", "c": "capacity per trip", "d": "travel time (slot / return deadline)",
         "e": "depot bays per slot", "f": "fuel (tank + stations)"}


@dataclass(frozen=True)
class VehicleState:
    """Where a vehicle stands when the schedule starts. Start of day: at the depot, loaded, free at time 0."""
    vid: int
    ready_time: float = 0.0             # time the van is back at the depot and free
    first_run_needs_bay: bool = False   # True when rescheduling mid-day: it must reload (use a bay) before its first new trip
    min_slot: int = 0                   # earliest slot it may deliver in


@dataclass(frozen=True, eq=False)      # identity equality/hash: instances are cache keys and are never copied
class CSPInstance:
    name: str
    parcels: tuple                      # tuple of parcels.Parcel (pid = index)
    vehicles: tuple                     # VehicleState of every AVAILABLE vehicle
    capabilities: tuple                 # capabilities[vid] = classes vehicle vid can carry
    horizon: int
    slot_len: float
    capacity: int
    bays: tuple                         # bays[t] = vehicles that may use the depot in slot t
    model: api.CostModel = api.PLAIN    # base pricing (road closures; risk-aware costs in configuration C2)
    allow_defer: bool = False           # max-CSP: a parcel may get DEFER (min-conflicts only)
    depot: tuple = PROJECT.depot
    by_pid: dict = field(default=None, compare=False, hash=False, repr=False)

    def __post_init__(self):
        object.__setattr__(self, "by_pid", {p.pid: p for p in self.parcels})

    # ---- domains: (a) and (b) are unary, so they are applied once here ----
    def domain(self, pid) -> list:
        p = self.by_pid[pid]
        vals = [(vs.vid, s) for s in range(p.first, p.last + 1) for vs in self.vehicles
                if p.cls in self.capabilities[vs.vid] and s >= vs.min_slot]
        return vals + ([DEFER] if self.allow_defer else [])

    def vehicle(self, vid) -> VehicleState:
        return next(v for v in self.vehicles if v.vid == vid)

    def max_parcels_bound(self) -> int:
        """Counting bound (docs/project/task2_csp_model.md): first trips + one trip per usable bay slot, times capacity."""
        free_first = sum(not v.first_run_needs_bay for v in self.vehicles)
        bay_trips = sum(self.bays[t] for t in range(self.horizon - 1))
        return (free_first + bay_trips) * self.capacity


def make_instance(parcel_list, pcfg: ProjectConfig = PROJECT, name="daily", vehicles=None, model=api.PLAIN,
                  allow_defer=False, bays=None, slot_len=None) -> CSPInstance:
    vehicles = tuple(vehicles) if vehicles is not None else tuple(VehicleState(v) for v in range(pcfg.fleet_size))
    return CSPInstance(name=name, parcels=tuple(parcel_list), vehicles=vehicles, capabilities=pcfg.vehicle_capabilities,
                       horizon=pcfg.horizon_slots, slot_len=slot_len or P.slot_length(pcfg), capacity=pcfg.vehicle_capacity,
                       bays=tuple(bays) if bays is not None else (pcfg.charging_bays,) * pcfg.horizon_slots,
                       model=model, allow_defer=allow_defer, depot=pcfg.depot)


def daily_instance(day=0, pcfg: ProjectConfig = PROJECT, **kw) -> CSPInstance:
    return make_instance(P.generate("daily", day, pcfg=pcfg), pcfg, name=f"daily day {day}", **kw)


def stress_instance(pcfg: ProjectConfig = PROJECT, allow_defer=True, **kw) -> CSPInstance:
    return make_instance(P.generate("stress", 0, pcfg=pcfg), pcfg, name="stress", allow_defer=allow_defer, **kw)


# ------------------------------------------------------------------------------------------------ one trip
@dataclass(frozen=True)
class TripEval:
    ok: bool
    reason: str             # "" | "d" (a slot deadline missed) | "f" (a leg cannot be driven on the tank)
    back: float             # time the van is back at the depot (inf if not ok)
    cost: float             # route cost (fragile surcharge included; risk multiplier if the model has one)
    order: tuple            # pids in visiting order
    deliveries: tuple       # delivery time of each pid in `order`
    route_points: tuple = ()  # depot, destinations..., depot (cells)


@lru_cache(maxsize=200_000)
def simulate_trip(inst: CSPInstance, items: tuple, depart: float) -> TripEval:
    """items = sorted ((slot, pid), ...). Tries every visiting order that keeps slot order (<= 4! orders) and keeps the
    feasible one that is back earliest (ties: lower cost). Time = terrain cost driven (leg.burn); fuel by api.leg."""
    L = inst.slot_len
    groups = [[pid for s, pid in items if s == slot] for slot in sorted({s for s, _ in items})]
    slot_of = {pid: s for s, pid in items}
    fragile = {pid for _, pid in items if inst.by_pid[pid].cls == "fragile"}
    best, fail_reasons = None, set()
    for perm in itertools.product(*(itertools.permutations(g) for g in groups)):
        order = [pid for g in perm for pid in g]
        t, fuel, pos, cost, on_board_fragile, times, reason = depart, None, inst.depot, 0.0, set(fragile), [], ""
        for pid in order:
            model = inst.model.with_(fragile=True) if on_board_fragile else inst.model
            lg = api.leg(pos, inst.by_pid[pid].dest, fuel, model)
            if not lg.ok:
                reason = "f"
                break
            s = slot_of[pid]
            arrive = t + lg.burn
            if arrive > (s + 1) * L:
                reason = "d"
                break
            t = max(arrive, s * L)                 # wait for the slot if early
            fuel, pos, cost = lg.arrive_fuel, inst.by_pid[pid].dest, cost + lg.cost
            on_board_fragile.discard(pid)
            times.append(t)
        if not reason:
            home = api.leg(pos, inst.depot, fuel, inst.model)
            if not home.ok:
                reason = "f"
        if reason:
            fail_reasons.add(reason)
            continue
        cand = TripEval(True, "", t + home.burn, cost + home.cost, tuple(order), tuple(times),
                        (inst.depot, *(inst.by_pid[p].dest for p in order), inst.depot))
        if best is None or (cand.back, cand.cost) < (best.back, best.cost):
            best = cand
    if best is not None:
        return best
    return TripEval(False, "f" if fail_reasons == {"f"} else "d", float("inf"), float("inf"), (), ())


# ------------------------------------------------------------------------------------------------ one vehicle
@dataclass(frozen=True)
class Run:
    vid: int
    first: int              # first slot (a)
    last: int               # last slot (b)
    items: tuple            # ((slot, pid), ...) sorted
    bay_slot: int | None    # slot it reloads in (None for the day's first trip of a loaded van)
    depart: float
    deadline: float         # must be back by this time
    decided: bool           # no parcel can join this trip any more: a (d)/(f) violation is permanent
    bay_certain: bool       # the bay use cannot disappear any more
    trip: TripEval | None   # None when not decided and not evaluated


@dataclass(frozen=True)
class VehicleEval:
    runs: tuple
    violations: tuple       # (rule, run index, text)


def _runs(slots):
    out, start = [], None
    for s in sorted(slots):
        if start is None:
            start = prev = s
        elif s == prev + 1:
            prev = s
        else:
            out.append((start, prev))
            start = prev = s
    if start is not None:
        out.append((start, prev))
    return out


def evaluate_vehicle(inst: CSPInstance, vid: int, items: tuple, is_open=None) -> VehicleEval:
    """items = sorted ((slot, pid), ...) assigned to vehicle `vid`. is_open(vid, slot) -> True if some UNASSIGNED parcel
    may still be put there (None = complete assignment: nothing is open). Only decided runs get (d)/(f) verdicts.

    Why a verdict must wait until the trip is final: the van's refuelling is a greedy policy, so an EXTRA stop can make it
    come home EARLIER (it happened in 720 of 23,570 random trips). Once the parcels of a trip are fixed, later assignments
    can only make it leave later or give it an earlier return deadline, so a violation stays a violation and pruning is sound."""
    vs = inst.vehicle(vid)
    L, H = inst.slot_len, inst.horizon
    open_ = (lambda s: False) if is_open is None else (lambda s: is_open(vid, s))
    blocks = _runs({s for s, _ in items})
    runs, viol = [], []
    for k, (a, b) in enumerate(blocks):
        run_items = tuple(x for x in items if a <= x[0] <= b)
        # FINAL = no further parcel can join this trip: it is full (one more would break (c)), or no unassigned parcel can take
        # one of its slots or the slot just before / after it. Only then is the (d)/(f) verdict used to prune (see the docstring).
        full = len(run_items) >= inst.capacity
        left_closed = full or a - 1 < vs.min_slot or not open_(a - 1)
        final = full or (left_closed and (b + 1 >= H or not open_(b + 1)) and not any(open_(s) for s in range(a, b + 1)))
        needs_bay = k > 0 or vs.first_run_needs_bay
        bay = a - 1 if needs_bay else None
        if needs_bay:
            depart = a * L
        else:
            depart = vs.ready_time
        deadline = blocks[k + 1][0] * L if k + 1 < len(blocks) else H * L
        if len(run_items) > inst.capacity:                        # (c): monotone, always decided
            viol.append(("c", k, f"V{vid} trip slots {a}-{b} carries {len(run_items)} > {inst.capacity}"))
        if needs_bay and bay < 0:
            viol.append(("e", k, f"V{vid} would need to reload before slot 0"))
        if needs_bay and k == 0 and vs.ready_time > a * L:
            viol.append(("d", k, f"V{vid} is back only at {vs.ready_time:g}, too late to reload for slot {a}"))
        decided = final
        trip = None
        if decided and len(run_items) <= inst.capacity:
            trip = simulate_trip(inst, run_items, depart)
            if not trip.ok:
                viol.append((trip.reason, k, f"V{vid} trip slots {a}-{b}: " +
                             ("a leg cannot be driven on the tank" if trip.reason == "f" else "a slot deadline is missed")))
            elif trip.back > deadline:
                viol.append(("d", k, f"V{vid} trip slots {a}-{b} is back at {trip.back:g} > {deadline:g}"))
        runs.append(Run(vid, a, b, run_items, bay, depart, deadline, decided, needs_bay and left_closed, trip))
    return VehicleEval(tuple(runs), tuple(viol))


def bay_uses(vehicle_evals: dict, certain_only: bool) -> dict:
    """slot -> vehicles reloading at the depot in that slot (only uses that can no longer disappear, with certain_only)."""
    use = {}
    for ve in vehicle_evals.values():
        for r in ve.runs:
            if r.bay_slot is not None and r.bay_slot >= 0 and (r.bay_certain or not certain_only):
                use.setdefault(r.bay_slot, []).append(r.vid)
    return use


def bay_violations(inst: CSPInstance, vehicle_evals: dict, certain_only: bool) -> list:
    """(e): count reloads per slot over all vehicles. With certain_only, only uses that can no longer disappear count."""
    use = bay_uses(vehicle_evals, certain_only)
    return [("e", t, f"slot {t}: {len(v)} vehicles reload ({', '.join(f'V{x}' for x in v)}) > {inst.bays[t]} bay(s)")
            for t, v in sorted(use.items()) if len(v) > inst.bays[t]]


def violation_weight(inst: CSPInstance, vehicle_evals: dict) -> int:
    """How badly a COMPLETE assignment breaks the hard rules (min-conflicts' measure): a capacity violation counts 1 + its excess
    parcels (the 1 stands for the time and fuel rules, which cannot be checked for an overloaded trip), an over-booked reload slot its excess vehicles, every other broken trip counts 1. (A plain count would let one
    50-parcel trip look as good as one 5-parcel trip.)"""
    w = 0
    for ve in vehicle_evals.values():
        for rule, k, _ in ve.violations:
            w += 1 + len(ve.runs[k].items) - inst.capacity if rule == "c" else 1
    for t, v in bay_uses(vehicle_evals, certain_only=False).items():
        w += max(0, len(v) - inst.bays[t])
    return w


def items_by_vehicle(assignment: dict) -> dict:
    """{vid: sorted ((slot, pid), ...)} from {pid: (vid, slot)} (DEFER and None values skipped)."""
    out = {}
    for pid, val in assignment.items():
        if val is None or val == DEFER:
            continue
        out.setdefault(val[0], []).append((val[1], pid))
    return {v: tuple(sorted(x)) for v, x in out.items()}

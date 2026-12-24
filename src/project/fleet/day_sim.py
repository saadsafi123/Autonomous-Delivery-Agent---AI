"""Task 4: one simulated day of the delivery company.

  morning   the parcels are given to vans: C0 by a simple rule (baseline.py), C1 and C2 by the CSP (Task 2)
  driving   every van drives its trips cell by cell with the Task 1 driver: tank, one-way streets, slips + replanning, the rival (Alpha-Beta),
            and delays drawn from the hidden conditions of the day (Task 3 simulator). C2 plans its routes with risk-aware costs.
  events    road closure (slot 3), breakdown of V0 (slot 4), rival swarm (slot 8): the undelivered parcels are scheduled again.

Clock: one unit = one unit of terrain cost, as everywhere. One slot lasts time_factor x L, because with slips a drive takes about 2.4 times its
slip-free plan (T1_replanning). Scaling every planned time and the slot by the same factor leaves the CSP exactly as in Task 2.

All vans live on one clock: the van with the earliest clock moves next. There is one rival; it hunts one van at a time (the nearest), answers each
move of that van, and gives up after HUNT replies near it until the next slot.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from src import config as C
from src.project import api, city, parcels as P
from src.project.csp import backtracking as BT
from src.project.csp import min_conflicts as MC
from src.project.csp.model import DEFER, VehicleState, evaluate_vehicle, items_by_vehicle, make_instance
from src.project.fleet.baseline import round_robin
from src.project.instance import PROJECT, ProjectConfig
from src.project.risk import risk_costs
from src.project.risk import world_sim as W
from src.project.rival.drive import HELP_TIME, HUNT, TUNED, Driver, Rival, Van, cfg_key, drive_context

# D-26: slot length in clock units = time_factor(slip) * L. Measured driving time / plan at each slip probability (T1_replanning, rounded up)
TIME_FACTORS = ((0.0, 1.0), (0.05, 1.1), (0.10, 1.3), (0.20, 2.4), (0.30, 4.3))
LOAD_SLOTS = 0.2            # time at the depot bay to reload and recharge, in slots
DELAY_FACTOR = 2.0          # driving in a zone while delayed takes twice as long
SOLVER_ASSIGNMENTS = 2_000  # backtracking may try this many values; then min-conflicts builds the best schedule it can.
                            # A count, not seconds: a time limit would make the day depend on how busy the computer is


def time_factor(slip: float) -> float:
    """Straight lines between the measured points; the last line is continued above 0.30."""
    pts = TIME_FACTORS
    if slip in dict(pts):
        return dict(pts)[slip]                               # exactly the measured value, no rounding noise
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        if slip <= x1 or x1 == pts[-1][0]:
            return y0 + (y1 - y0) * (slip - x0) / (x1 - x0)


@dataclass(frozen=True)
class Setup:
    """What is switched on. C0 = OEL planner only, C1 = + CSP schedule, C2 = + risk-aware costs."""
    name: str = "C2"
    csp: bool = True
    risk: bool = True
    disruptions: bool = True
    rival: bool = True
    slips: bool = True
    delays: bool = True


C0, C1, C2 = Setup("C0", csp=False, risk=False), Setup("C1", risk=False), Setup("C2")
SETUPS = {"C0": C0, "C1": C1, "C2": C2}


@dataclass
class VanState:
    vid: int
    van: Van
    driver: Driver
    trips: list = field(default_factory=list)       # [[pid, ...], ...] in driving order
    on_board: list = field(default_factory=list)    # pids still to deliver on this trip, in order
    state: str = "depot"                            # depot | driving | down
    loaded_free: bool = True                        # the first trip is loaded overnight: no bay needed
    route_cost: float = 0.0                         # OEL cost of everything driven (terrain, fragile surcharge, waiting, roadside help)
    interceptions: int = 0
    was_blocked: bool = False
    leaving: bool = False                           # loaded, but not on the road yet
    slot_seen: int = -1
    delay_time: float = 0.0                         # clock time lost because zones were delayed


@dataclass
class Tape:
    """The recording for the animated map of the dashboard (kept only with trace=True). Nothing here is used by the simulation itself."""
    steps: list = field(default_factory=list)       # (start, end, vid, cell, fuel, ok | slip | wait, route cost of the van so far, intercepted?, delayed?)
    phases: list = field(default_factory=list)      # (clock, vid, depot | queue | loading | driving | door | help | down, parcels on board)
    plans: list = field(default_factory=list)       # (clock, vid, planned cells to the next customer), whenever the plan changes
    rival: list = field(default_factory=list)       # (clock, cells it moves through | "rest" | "hunt")
    seen: dict = field(default_factory=dict)        # vid -> last plan written down


@dataclass
class DayResult:
    setup: Setup
    day: int
    parcels: tuple
    delivered: dict                 # pid -> clock
    by_van: dict                    # pid -> vid
    slot: float                     # clock units per slot
    route_cost: float
    interceptions: int
    replans: int
    helps: int
    reschedules: int
    unservable: list                # parcels no available van can carry (after the breakdown)
    events: list                    # (clock, text) for people
    schedules: list                 # (clock, method, status, {pid: (vid, slot)})
    delay_time: float               # clock time lost to delays, all vans
    trace: list                     # (clock after the move, vid, cell, fuel, ok | slip | wait, rival cell) if asked for
    tape: Tape | None = None        # the same day in more detail, for the animated map
    rival_start: tuple | None = None

    def on_time(self, pid) -> bool:
        p = next(q for q in self.parcels if q.pid == pid)
        return pid in self.delivered and self.delivered[pid] <= (p.last + 1) * self.slot

    @property
    def on_time_rate(self):
        return sum(self.on_time(p.pid) for p in self.parcels) / len(self.parcels)

    def on_time_in(self, district) -> float:
        """On-time rate of the parcels addressed to one district (nan if there is none today)."""
        ps = [p for p in self.parcels if city.district_of(p.dest) == district]
        return sum(self.on_time(p.pid) for p in ps) / len(ps) if ps else float("nan")

    @property
    def delivered_rate(self):
        return len(self.delivered) / len(self.parcels)

    def summary(self) -> dict:
        return {"config": self.setup.name, "day": self.day, "on_time": self.on_time_rate, "delivered": self.delivered_rate, "route_cost": self.route_cost,
                "interceptions": self.interceptions, "replans": self.replans, "helps": self.helps, "delay_time": self.delay_time, "reschedules": self.reschedules, "unservable": len(self.unservable),
                **{f"on_time_{d}": self.on_time_in(d) for d in city.DISTRICTS}}


class DaySim:
    def __init__(self, day: int = 0, setup: Setup = C2, pcfg: ProjectConfig = PROJECT, trace=False, parcel_list=None):
        self.day, self.setup, self.pcfg = day, setup, pcfg
        self.cfg = pcfg.oel.with_(**TUNED)
        self.key = cfg_key(pcfg.oel)
        self.parcels = tuple(parcel_list) if parcel_list is not None else P.generate("daily", day, pcfg=pcfg)
        self.by_pid = {p.pid: p for p in self.parcels}
        self.L = P.slot_length(pcfg)
        self.factor = time_factor(self.cfg.slip_probability)
        self.slot = self.factor * self.L
        self.cond = risk_costs.day_conditions(day, pcfg.horizon_slots, pcfg.seed_tag)
        self.closed, self.rival_moves = frozenset(), 1
        self.events, self.schedules, self.trace, self.keep_trace = [], [], [], trace
        self.tape = Tape() if trace else None
        self.delivered, self.by_van, self.late, self.unservable = {}, {}, [], []
        self.reschedules, self.now = 0, 0.0
        self.bays = [0.0] * pcfg.charging_bays
        tag = f"project:day:{pcfg.seed_tag}:{day}"
        rng = C.derived_rng(f"{tag}:delays")                # the same luck for every configuration (paired comparison)
        self.fatigue = {(v, s): rng.random() < W.p_fatigue(W.TRUE, s, pcfg.horizon_slots) for v in range(pcfg.fleet_size) for s in range(pcfg.horizon_slots)}
        self.luck = {(v, z, s): rng.random() for v in range(pcfg.fleet_size) for z in city.zones() for s in range(pcfg.horizon_slots)}
        ctx = drive_context(api.PLAIN, self.key)
        slip = self.cfg.slip_probability if setup.slips else 0.0
        self.vans = [VanState(v, Van(ctx, C.derived_rng(f"{tag}:slips:{v}"), slip, self.cfg), Driver(ctx, self.cfg)) for v in range(pcfg.fleet_size)]
        self.rival = None
        if setup.rival:
            cells = sorted(api.city(pcfg.oel).cells - api.city(pcfg.oel).stations)
            self.rival = Rival(ctx, self.cfg, cells[int(C.derived_rng(f"{tag}:rival").integers(len(cells)))])
        self.rival_start = self.rival.pos if self.rival else None
        self.prey, self.rival_slot = None, -1
        self.todo = sorted(pcfg.disruptions, key=lambda d: d.slot) if setup.disruptions else []
        self._assign_morning()

    # ---------------------------------------------------------------- small helpers
    def slot_of(self, clock) -> int:
        return min(int(clock // self.slot), self.pcfg.horizon_slots - 1)

    def log(self, clock, text):
        self.events.append((float(clock), text))

    def film(self, vs: VanState, phase, clock=None):
        """Write down what a van does from `clock` on (animated map only)."""
        if self.tape:
            self.tape.phases.append((vs.van.clock if clock is None else clock, vs.vid, phase, tuple(vs.on_board)))

    def film_plan(self, vs: VanState):
        """Write down the van's planned cells if they are not just the rest of the plan we already have."""
        if self.tape:
            cells, old = tuple(vs.driver.cells), self.tape.seen.get(vs.vid, ())
            if cells and old[-len(cells):] != cells:
                self.tape.seen[vs.vid] = cells
                self.tape.plans.append((vs.van.clock, vs.vid, cells))

    def closed_for(self, vs: VanState) -> frozenset:
        """Closed cells as this van sees them: a van already on the road when it closes may drive off it first (some cells of the
        segment lead only to other cells of the segment); from then on the closure holds for it too."""
        return frozenset() if vs.van.pos in self.closed else self.closed

    def model_for(self, vs: VanState) -> api.CostModel:
        fragile = any(self.by_pid[p].cls == "fragile" for p in vs.on_board)
        risk = risk_costs.risk_layer(self.cond, self.slot_of(vs.van.clock), self.pcfg) if self.setup.risk else None
        return api.CostModel(fragile=fragile, risk=risk, closed=self.closed_for(vs))

    def slow(self, vs: VanState):
        """Delay factor of the cell a van enters now, drawn from the hidden conditions."""
        if not self.setup.delays:
            return None
        s = self.slot_of(vs.van.clock)

        def factor(cell):
            z = city.zone_of(cell)
            p = W.p_delay_yes(W.TRUE, self.cond.congestion[z, s], self.cond.weather, int(self.fatigue[vs.vid, s]))
            return DELAY_FACTOR if self.luck[vs.vid, z, s] < p else 1.0
        return factor

    # ---------------------------------------------------------------- schedules
    def _assign_morning(self):
        if not self.setup.csp:
            for v, trips in round_robin(self.parcels, self.pcfg, range(self.pcfg.fleet_size)).items():
                self.vans[v].trips = trips
            self.log(0, "C0: parcels handed out round-robin, routes from the OEL planner")
        else:
            self._schedule(self.parcels, tuple(VehicleState(v) for v in range(self.pcfg.fleet_size)), "morning schedule")

    def _schedule(self, pool, states, why):
        """Solve the CSP for `pool` on the given vehicles and hand out the trips. Parcels it cannot place go to the late list."""
        first_free = min((v.min_slot for v in states), default=0)
        fits = [p for p in pool if p.last >= first_free]
        late = [p.pid for p in pool if p.last < first_free]
        plan, method, status = {}, "-", "no parcels"
        if fits and states:
            inst = make_instance(fits, self.pcfg, name=f"day {self.day} {why}", vehicles=states, model=api.CostModel(closed=self.closed))
            r = BT.solve(inst, max_assignments=SOLVER_ASSIGNMENTS, max_seconds=math.inf, near=True)
            method, status = "backtracking", r.stats.status
            if r.assignment is None:
                inst = make_instance(fits, self.pcfg, name=f"day {self.day} {why}", vehicles=states, model=api.CostModel(closed=self.closed), allow_defer=True)
                r = MC.solve(inst, max_steps=3000, max_seconds=math.inf)
                method, status = "min-conflicts", r.stats.status
            plan = {p: v for p, v in r.assignment.items() if v != DEFER}
            late += [p for p, v in r.assignment.items() if v == DEFER]
            for vid, items in items_by_vehicle(plan).items():
                self.vans[vid].trips = [list(run.trip.order) if run.trip and run.trip.ok else [pid for _, pid in run.items]
                                        for run in evaluate_vehicle(inst, vid, items).runs]
        self.late = sorted(late, key=lambda q: (self.by_pid[q].last, q))
        self.schedules.append((self.now, method, status, plan))
        self.log(self.now, f"{why}: {method} ({status}), {len(plan)} parcels scheduled" + (f", {len(late)} cannot be on time" if late else ""))

    def _reschedule(self, why):
        """After a disruption: every parcel that is neither delivered nor on board is scheduled again."""
        self.reschedules += 1
        busy = {p for vs in self.vans if vs.state != "down" for p in vs.on_board}
        pool = [p for p in self.parcels if p.pid not in self.delivered and p.pid not in busy]
        alive = [vs for vs in self.vans if vs.state != "down"]
        before = self.unservable
        self.unservable = [p.pid for p in pool if not any(self.pcfg.can_carry(vs.vid, p.cls) for vs in alive)]
        if self.unservable and self.unservable != before:
            self.log(self.now, f"no available van can carry parcels {self.unservable}: they are reported to the customers, not given to an unsuitable van")
        pool = [p for p in pool if p.pid not in self.unservable]
        for vs in alive:
            vs.trips = []
        if not self.setup.csp:
            for v, trips in round_robin(pool, self.pcfg, [vs.vid for vs in alive]).items():
                self.vans[v].trips = trips
            self.log(self.now, f"{why}: C0 hands out the {len(pool)} open parcels again round-robin")
            return
        states = []
        for vs in alive:                                    # when is each van back? (slip-free estimate, in CSP time units)
            t, pos, fuel = self.now / self.factor, vs.van.pos, min(vs.van.fuel if vs.van.fuel is not None else math.inf, api.city(self.pcfg.oel).capacity or math.inf)
            if vs.state == "driving":
                for p in [*(self.by_pid[q] for q in vs.on_board), None]:
                    dest = p.dest if p else self.pcfg.depot
                    lg = api.leg(pos, dest, fuel, api.CostModel(closed=self.closed_for(vs)), self.key)
                    t, pos, fuel = t + (lg.burn if lg.ok else self.L), dest, lg.arrive_fuel if lg.ok else None
                    t = max(t, p.first * self.L) if p else t                    # it also waits for the windows of its customers
            states.append(VehicleState(vs.vid, ready_time=t, first_run_needs_bay=True, min_slot=int(self.now // self.slot) + 1))
        self._schedule(pool, tuple(states), why)

    # ---------------------------------------------------------------- disruptions
    def _disrupt(self, d):
        self.now = d.slot * self.slot
        if d.kind == "road_closure":
            self.closed = city.segment_cells(d.target, self.key)
            self.log(self.now, f"slot {d.slot}: road segment S{d.target} is closed")
        elif d.kind == "vehicle_breakdown":
            vs = self.vans[d.target]
            if vs.state != "down":
                self.log(self.now, f"slot {d.slot}: V{vs.vid} breaks down" + (f" with parcels {vs.on_board} on board (towed to the depot)" if vs.on_board else ""))
                vs.state, vs.on_board, vs.trips = "down", [], []
                if self.tape:                                                   # it may have been loading: forget what it would have done later
                    self.tape.phases = [x for x in self.tape.phases if x[1] != vs.vid or x[0] <= self.now]
                    self.film(vs, "down", self.now)
                if self.prey is vs:
                    self.prey = None
        elif d.kind == "rival_swarm":
            self.rival_moves = d.target
            self.log(self.now, f"slot {d.slot}: rival swarm, the rival now makes {d.target} moves per turn")
        else:
            self.log(self.now, f"slot {d.slot}: {d.kind} is not part of this instance and is ignored")
            return
        self._reschedule(f"schedule after {d.kind}")

    # ---------------------------------------------------------------- one van
    def _load(self, vs: VanState) -> bool:
        """At the depot: take the next trip (or late parcels). Returns False when there is nothing to do."""
        if not vs.trips and self.late:
            mine = [p for p in self.late if self.pcfg.can_carry(vs.vid, self.by_pid[p].cls)][:self.pcfg.vehicle_capacity]
            if mine:                                        # better late than never: idle vans bring the parcels that missed their window
                self.late = [p for p in self.late if p not in mine]
                vs.trips = [mine]
        if not vs.trips:
            return False
        vs.on_board = list(vs.trips.pop(0))
        if vs.loaded_free:
            vs.loaded_free = False
        else:
            k = min(range(len(self.bays)), key=lambda i: self.bays[i])        # queue for the depot bay
            begin = max(vs.van.clock, self.bays[k])
            self.film(vs, "queue")
            self.film(vs, "loading", begin)
            self.bays[k] = vs.van.clock = begin + LOAD_SLOTS * self.slot
        vs.van.fuel = vs.van.ctx.capacity
        vs.state = "driving"
        vs.leaving = True
        self.film(vs, "driving")
        self._head_for_next(vs)
        return True

    def _head_for_next(self, vs: VanState, fresh=True):
        vs.van.target = self.by_pid[vs.on_board[0]].dest if vs.on_board else self.pcfg.depot
        vs.slot_seen = self.slot_of(vs.van.clock)
        vs.driver.start(vs.van, drive_context(self.model_for(vs), self.key), fresh)
        self.film_plan(vs)

    def _arrive(self, vs: VanState):
        van = vs.van
        if any(d.kind == "vehicle_breakdown" and d.target == vs.vid and d.slot * self.slot < van.clock for d in self.todo):
            return                                                              # it broke down during this last step: no delivery any more
        while vs.state == "driving" and van.pos == van.target:
            if not vs.on_board:
                vs.state = "depot"
                self.film(vs, "depot")
                self.log(van.clock, f"V{vs.vid} is back at the depot")
                return
            pid = vs.on_board[0]
            p = self.by_pid[pid]
            if van.clock < p.first * self.slot:
                self.film(vs, "door")                                          # early: wait at the door. The parcel is handed over when this van's
                van.clock = p.first * self.slot                                # turn comes at that time, so a breakdown in between still counts
                return
            vs.on_board.pop(0)
            self.delivered[pid], self.by_van[pid] = van.clock, vs.vid
            late = van.clock > (p.last + 1) * self.slot
            self.log(van.clock, f"V{vs.vid} delivers parcel {pid} ({p.cls}) {'LATE' if late else 'on time'}")
            self.film(vs, "driving")
            self._head_for_next(vs)

    def _hunt(self, vs: VanState):
        """The rival's side of the turn."""
        r = self.rival
        s = self.slot_of(vs.van.clock)
        if s > self.rival_slot:                                                 # a new slot: new strength, new prey
            if self.tape and not r.active:
                self.tape.rival.append((self.now, "hunt"))                      # now, not this van's clock: a van that waits at a door is ahead of the others
            self.rival_slot, r.left, self.prey = s, HUNT, None
        if not r.active:
            return
        if self.prey is None or self.prey.state != "driving":
            driving = [v for v in self.vans if v.state == "driving"]
            if not driving:
                return
            self.prey = min(driving, key=lambda v: (v.van.ctx.distance_field(v.van.pos).get(r.pos, 10 ** 9), v.vid))
        if self.prey is vs and vs.van.pos != vs.van.target:
            r.reply(vs.van, vs.driver.wps[0] if vs.driver.wps else vs.van.target, self.rival_moves)
            if self.tape:
                self.tape.rival.append((vs.van.clock, tuple(r.steps)))
                if not r.active:
                    self.tape.rival.append((vs.van.clock, "rest"))

    def _step(self, vs: VanState):
        van, drv = vs.van, vs.driver
        if vs.leaving:                                                          # logged when it really leaves: a van can break down while loading
            vs.leaving = False
            self.log(van.clock, f"V{vs.vid} leaves the depot with parcels {vs.on_board}")
        if van.pos == van.target:                                               # it was waiting at a customer's door
            self._arrive(vs)
            return
        if self.slot_of(van.clock) != vs.slot_seen or van.ctx.model.closed != self.closed_for(vs):
            self._head_for_next(vs, fresh=False)                                # new slot or closure: new prices, new route
        if self.rival is not None:
            van.rival = self.rival.pos if self.rival.active else None
            van.rival_stay = self.rival.stay
            if van.rival == van.pos:
                van.rival = None
        if van.ctx.is_stranded(van.pos, 0, van.fuel):
            self.log(van.clock, f"V{vs.vid} ran out of range and waits for fuel")
            self.film(vs, "help")
            van.roadside_help()
            self.film(vs, "driving")
            vs.route_cost += HELP_TIME
            drv._replan(van, count=False)
        move = drv.choose(van)
        blocked = drv.blocked(van)
        hit = blocked and not vs.was_blocked
        vs.interceptions += hit
        vs.was_blocked = blocked
        before = van.clock
        out = van.move(move, self.slow(vs))
        if out != "wait":
            vs.delay_time += van.clock - before - van.ctx.ct.terrain[van.pos]
        price = api.CostModel(fragile=van.ctx.model.fragile)                    # compare configurations at the same prices (no risk factor)
        vs.route_cost += van.wait_cost if out == "wait" else price.step(van.ctx.ct, van.pos)
        if out == "slip" and van.pos != van.target:
            drv.on_slip(van)
        if self.keep_trace:
            self.trace.append((round(van.clock, 1), vs.vid, van.pos, van.fuel, out, self.rival.pos if self.rival and self.rival.active else None))
            delayed = out != "wait" and van.clock - before > van.ctx.ct.terrain[van.pos]
            self.tape.steps.append((before, van.clock, vs.vid, van.pos, van.fuel, out, vs.route_cost, hit, delayed))
            self.film_plan(vs)
        if van.pos == van.target:
            self._arrive(vs)
        if self.rival is not None and vs.state == "driving":
            self._hunt(vs)

    # ---------------------------------------------------------------- the day
    def run(self, until: float | None = None) -> "DayResult":
        """Play the day (or up to clock `until`, for the dashboard and the dispatcher)."""
        end = 2.0 * self.pcfg.horizon_slots * self.slot                         # late vans may finish, but not for ever
        limit = end if until is None else min(until, end)
        while True:
            ready = [vs for vs in self.vans if vs.state == "driving" or (vs.state == "depot" and (vs.trips or any(self.pcfg.can_carry(vs.vid, self.by_pid[p].cls) for p in self.late)))]
            vs = min(ready, key=lambda v: (v.van.clock, v.vid), default=None)
            clock = vs.van.clock if vs else math.inf
            if self.todo and self.todo[0].slot * self.slot <= min(clock, limit):
                self._disrupt(self.todo.pop(0))
                for v in self.vans:                                             # idle vans cannot start work in the past
                    if v.state == "depot":
                        v.van.clock = max(v.van.clock, self.now)
                continue
            if vs is None or clock >= limit:
                break
            self.now = max(self.now, clock)
            if vs.state == "depot":
                self._load(vs)
            else:
                self._step(vs)
        return self.result()

    def result(self) -> DayResult:
        helps = sum(vs.van.helps for vs in self.vans)
        return DayResult(self.setup, self.day, self.parcels, dict(self.delivered), dict(self.by_van), self.slot, sum(vs.route_cost for vs in self.vans),
                         sum(vs.interceptions for vs in self.vans), sum(vs.driver.replans for vs in self.vans), helps, self.reschedules,
                         list(self.unservable), sorted(self.events, key=lambda e: e[0]), list(self.schedules), sum(vs.delay_time for vs in self.vans), list(self.trace),
                         self.tape, self.rival_start)


def run_day(day=0, setup: Setup = C2, pcfg: ProjectConfig = PROJECT, trace=False) -> DayResult:
    return DaySim(day, setup, pcfg, trace).run()

"""Backtracking search for the fleet CSP, written from scratch, with switchable MRV, forward checking and LCV.

    solve(inst, mrv=True, fc=True)              the solver of the spec: MRV + forward checking (default)
    solve(inst, lcv=True)                       the same plus least-constraining-value ordering (ablation: fewer dead ends, more work)
    solve(inst, mrv=False, fc=False, lcv=False) plain chronological backtracking (ablation baseline)

How a partial assignment is judged (docs/project/task2_csp_model.md):
  * (a), (b) are in the domains already (unary).
  * (c) capacity is checked always: a trip can only grow.
  * (d), (f) are checked for a trip only when it is DECIDED: no unassigned parcel can still join it (`is_open` reads the domains of the
    unassigned parcels) or it is full. Until then a later parcel could merge two trips or change the refuelling stops, and with them the verdict.
  * (e) counts only CERTAIN depot uses (the slot before a later trip that can no longer be filled).
  This makes every prune sound for the model: we never throw away a value that some complete solution needs.

MRV  = pick the unassigned parcel with the fewest remaining values (ties: most constraining = most unassigned parcels that share a
       vehicle and a nearby slot with it; then the lowest id).
FC   = after an assignment, test every value of every unassigned parcel against the new partial assignment; remove the bad ones;
       an emptied domain = backtrack at once. Without FC the domains stay the unary ones and MRV counts legal values on the fly.
NEAR = (used by the daily simulation, D-27) try first the vehicle and slot whose trip already passes close to the parcel. It changes only the ORDER
       of the values, so the rules and the completeness stay the same, but the first schedule found is much shorter to drive.
LCV  = try first the value that removes the fewest values from the other parcels' domains.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field

from src.project import api
from src.project.csp.checker import check
from src.project.csp.model import DEFER, CSPInstance, bay_violations, evaluate_vehicle


@dataclass
class Stats:
    assignments: int = 0        # values tried for a variable (the spec's "number of assignments tried")
    checks: int = 0             # consistency checks (including forward-checking look-ahead)
    backtracks: int = 0
    pruned: int = 0             # values removed by forward checking
    max_depth: int = 0
    seconds: float = 0.0
    status: str = ""            # solved | no_solution | cap_assignments | cap_time


@dataclass
class Result:
    method: str
    assignment: dict | None
    stats: Stats
    check: object = None
    curve: list = field(default_factory=list)   # (assignments, depth) samples for a plot


class _Cap(Exception):
    pass


class Backtracker:
    def __init__(self, inst: CSPInstance, mrv=True, fc=True, lcv=False, max_assignments=200_000, max_seconds=120.0, near=False):
        self.inst, self.mrv, self.fc, self.lcv, self.near_first = inst, mrv, fc, lcv, near
        self.max_assignments, self.max_seconds = max_assignments, max_seconds
        self.st = Stats()
        self.static = {p.pid: tuple(v for v in inst.domain(p.pid) if v != DEFER) for p in inst.parcels}
        # neighbours for the MRV tie-break (degree): share a vehicle and a slot within 1
        near = {}
        for p in inst.parcels:
            near[p.pid] = {q.pid for q in inst.parcels if q.pid != p.pid and any(
                v1 == v2 and abs(s1 - s2) <= 1 for v1, s1 in self.static[p.pid] for v2, s2 in self.static[q.pid])}
        self.near = near
        self._cache = {}
        self.curve = []

    # ---------------------------------------------------------------- consistency of a partial assignment
    def _eval(self, vid, items, open_slots):
        key = (vid, items, open_slots)
        ve = self._cache.get(key)
        if ve is None:
            ve = evaluate_vehicle(self.inst, vid, items, lambda v, s: s in open_slots)
            self._cache[key] = ve
        return ve

    def consistent(self, by_vehicle: dict, open_pairs: set) -> bool:
        """by_vehicle = {vid: sorted ((slot, pid), ...)}; open_pairs = (vid, slot) some unassigned parcel may still take."""
        self.st.checks += 1
        evals = {}
        for vs in self.inst.vehicles:
            items = by_vehicle.get(vs.vid, ())
            if not items:
                continue
            open_slots = frozenset(s for (v, s) in open_pairs if v == vs.vid)
            ve = self._eval(vs.vid, items, open_slots)
            if ve.violations:
                return False
            evals[vs.vid] = ve
        return not bay_violations(self.inst, evals, certain_only=True)

    @staticmethod
    def _with(by_vehicle, pid, val):
        out = dict(by_vehicle)
        out[val[0]] = tuple(sorted(out.get(val[0], ()) + ((val[1], pid),)))
        return out

    @staticmethod
    def _open(domains, unassigned, skip=None):
        return {v for q in unassigned if q != skip for v in domains[q]}

    def _value_ok(self, by_vehicle, domains, unassigned, pid, val):
        return self.consistent(self._with(by_vehicle, pid, val), self._open(domains, unassigned, skip=pid))

    # ---------------------------------------------------------------- forward checking
    def _forward(self, by_vehicle, domains, unassigned):
        """New domains for the unassigned parcels after the last assignment, or None on a wipe-out. Returns (domains, removed)."""
        new, removed = dict(domains), 0
        for q in unassigned:
            keep = []
            open_q = self._open(domains, unassigned, skip=q)        # what the OTHER unassigned parcels may still take
            for val in domains[q]:
                if self.consistent(self._with(by_vehicle, q, val), open_q):
                    keep.append(val)
            removed += len(domains[q]) - len(keep)
            if not keep:
                return None, removed
            new[q] = tuple(keep)
        return new, removed

    # ---------------------------------------------------------------- variable and value order
    def _legal(self, by_vehicle, domains, unassigned, q):
        return [v for v in domains[q] if self._value_ok(by_vehicle, domains, unassigned, q, v)]

    def _select(self, by_vehicle, domains, unassigned):
        if not self.mrv:
            return min(unassigned), None
        best, best_key, best_vals = None, None, None
        for q in unassigned:
            vals = domains[q] if self.fc else self._legal(by_vehicle, domains, unassigned, q)
            key = (len(vals), -len(self.near[q] & unassigned), q)
            if best_key is None or key < best_key:
                best, best_key, best_vals = q, key, vals
        return best, best_vals

    def _detour(self, by_vehicle, pid, val):
        """Rough extra driving if `pid` joins the trip around `val`: there and back from the closest parcel of that trip, or from the depot
        (a whole new trip) when the vehicle has nothing in that slot or next to it."""
        dest, by = self.inst.by_pid[pid].dest, self.inst.by_pid
        stops = [by[q].dest for s, q in by_vehicle.get(val[0], ()) if abs(s - val[1]) <= 1] or [self.inst.depot]
        return min(api.cost(a, dest, self.inst.model) + api.cost(dest, a, self.inst.model) for a in stops)

    # ---------------------------------------------------------------- search
    def _tick(self):
        self.st.assignments += 1
        if self.st.assignments >= self.max_assignments:
            raise _Cap("cap_assignments")
        if self.st.assignments % 64 == 0 and time.perf_counter() - self.t0 > self.max_seconds:
            raise _Cap("cap_time")

    def _search(self, assignment, by_vehicle, domains, unassigned):
        depth = len(assignment)
        self.st.max_depth = max(self.st.max_depth, depth)
        if not unassigned:
            return dict(assignment)
        var, vals = self._select(by_vehicle, domains, unassigned)
        if vals is None:
            vals = domains[var]
        if self.near_first:
            vals = sorted(vals, key=lambda v: (self._detour(by_vehicle, var, v), v[1], v[0]))
        rest = unassigned - {var}
        options = []                                    # (removed, val, new_by_vehicle, new_domains)
        for val in vals:
            self._tick()
            if len(self.curve) < 20_000 and self.st.assignments % 10 == 0:
                self.curve.append((self.st.assignments, depth))
            nbv = self._with(by_vehicle, var, val)
            if not self.fc:
                if not self.consistent(nbv, self._open(domains, rest)):
                    continue
                options.append((0, val, nbv, domains))
                continue
            if not self.consistent(nbv, self._open(domains, rest)):
                continue
            nd, removed = self._forward(nbv, domains, rest)
            self.st.pruned += removed
            if nd is None:
                continue
            options.append((removed, val, nbv, nd))
            if not self.lcv:                            # without LCV go depth-first on the first good value
                res = self._descend(assignment, var, val, nbv, nd, rest)
                if res is not None:
                    return res
                options.pop()
        if self.lcv or not self.fc:
            if self.lcv:
                options.sort(key=lambda o: (o[0], o[1]))
            for removed, val, nbv, nd in options:
                res = self._descend(assignment, var, val, nbv, nd, rest)
                if res is not None:
                    return res
        self.st.backtracks += 1
        return None

    def _descend(self, assignment, var, val, nbv, nd, rest):
        assignment[var] = val
        res = self._search(assignment, nbv, nd, rest)
        if res is None:
            del assignment[var]
        return res

    def run(self) -> Result:
        import sys
        sys.setrecursionlimit(max(10_000, 4 * len(self.inst.parcels) + 1000))
        self.t0 = time.perf_counter()
        domains = dict(self.static)
        unassigned = frozenset(domains)
        sol = None
        try:
            if any(not d for d in domains.values()):
                self.st.status = "no_solution"
            else:
                sol = self._search({}, {}, domains, unassigned)
                self.st.status = "solved" if sol is not None else "no_solution"
        except _Cap as cap:
            self.st.status = str(cap)
        self.st.seconds = time.perf_counter() - self.t0
        name = "BT" + ("+MRV" if self.mrv else "") + ("+FC" if self.fc else "") + ("+LCV" if self.lcv else "") + ("+near" if self.near_first else "")
        return Result(name, sol, self.st, check(self.inst, sol) if sol is not None else None, self.curve)


def solve(inst: CSPInstance, mrv=True, fc=True, lcv=False, max_assignments=200_000, max_seconds=120.0, near=False) -> Result:
    return Backtracker(inst, mrv, fc, lcv, max_assignments, max_seconds, near).run()

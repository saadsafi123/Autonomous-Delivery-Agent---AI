"""Min-conflicts local search for the fleet CSP, written from scratch.

    solve(inst, max_steps=..., seed=0)

1. Start from a seeded random COMPLETE assignment inside the unary domains ((a) and (b) always hold).
2. Repeat: pick a random CONFLICTED parcel. Give it the value with the fewest conflicts (random tie-break). With probability
   `p_random` take a random value instead (a random-walk step that leaves plateaus).
3. Stop when nothing is conflicted, or at the step / time cap. The best assignment seen is returned.
   On a max-CSP instance the parcels that still break a rule are deferred at the end, so the answer is always a valid schedule.

Conflicts = violated hard constraints (c)-(f) from csp/model.evaluate_vehicle (complete assignment: every trip decided) and the bay
count, weighted by how badly they are broken (model.violation_weight: excess parcels of a trip, excess vehicles of a reload slot). A parcel is conflicted if it is in a trip that breaks a rule, or in a trip whose reload slot is over-booked.
Max-CSP (stress instance, `allow_defer`): a parcel may get DEFER ("deliver another day"). The objective is
w_hard * hard violations + deferred parcels, so the search keeps every rule and serves as many parcels as it can.
Deferred parcels count as (soft) conflicted, so the search keeps trying to bring them back into the schedule.
"""
from __future__ import annotations

import time
from dataclasses import dataclass

from src import config as C
from src.project.csp.backtracking import Result, Stats
from src.project.csp.checker import check
from src.project.csp.model import DEFER, CSPInstance, bay_violations, evaluate_vehicle, items_by_vehicle, violation_weight


@dataclass
class Score:
    hard: int
    deferred: int

    def value(self, w_hard):
        return w_hard * self.hard + self.deferred


class MinConflicts:
    def __init__(self, inst: CSPInstance, max_steps=20_000, max_seconds=180.0, seed=0, p_random=0.1, w_hard=10):
        self.inst, self.max_steps, self.max_seconds = inst, max_steps, max_seconds
        self.p_random, self.w_hard = p_random, w_hard
        self.rng = C.derived_rng(f"project:csp:min_conflicts:{inst.name}:{seed}")
        self.domains = {p.pid: inst.domain(p.pid) for p in inst.parcels}
        self.vids = [v.vid for v in inst.vehicles]
        self._cache = {}
        self.st = Stats()
        self.curve = []                       # (step, hard, deferred)

    # ---------------------------------------------------------------- scoring
    def _veval(self, vid, items):
        key = (vid, items)
        ve = self._cache.get(key)
        if ve is None:
            if len(self._cache) > 300_000:
                self._cache.clear()
            ve = evaluate_vehicle(self.inst, vid, items)
            self._cache[key] = ve
        return ve

    def _score(self, by_vehicle, deferred):
        self.st.checks += 1
        evals = {v: self._veval(v, by_vehicle.get(v, ())) for v in self.vids}
        hard = violation_weight(self.inst, evals)
        return Score(hard, deferred), evals

    def _conflicted(self, evals, assignment):
        bad = set()
        for ve in evals.values():
            for _, k, _ in ve.violations:
                bad |= {pid for _, pid in ve.runs[k].items}
        for _, t, _ in bay_violations(self.inst, evals, certain_only=False):
            for ve in evals.values():
                for r in ve.runs:
                    if r.bay_slot == t:
                        bad |= {pid for _, pid in r.items}
        bad |= {pid for pid, v in assignment.items() if v == DEFER}
        return sorted(bad)

    @staticmethod
    def _move(by_vehicle, pid, old, new):
        out = dict(by_vehicle)
        if old != DEFER:
            out[old[0]] = tuple(x for x in out[old[0]] if x[1] != pid)
        if new != DEFER:
            out[new[0]] = tuple(sorted(out.get(new[0], ()) + ((new[1], pid),)))
        return out

    def _repair(self, assignment):
        """Defer conflicted parcels one by one, always the one whose removal leaves the fewest violations, until no hard rule is broken.
        (Ends at the latest when everything is deferred.)"""
        a = dict(assignment)
        while True:
            by, d = items_by_vehicle(a), sum(v == DEFER for v in a.values())
            score, evals = self._score(by, d)
            if score.hard == 0:
                return a
            cands = [p for p in self._conflicted(evals, a) if a[p] != DEFER]
            worst = min(cands, key=lambda p: (self._score(self._move(by, p, a[p], DEFER), d + 1)[0].hard, p))
            a[worst] = DEFER

    # ---------------------------------------------------------------- search
    def run(self) -> Result:
        t0 = time.perf_counter()
        assignment = {}
        for pid, dom in self.domains.items():
            real = [v for v in dom if v != DEFER]
            assignment[pid] = real[int(self.rng.integers(len(real)))] if real else DEFER
        by_vehicle = items_by_vehicle(assignment)
        deferred = sum(v == DEFER for v in assignment.values())
        score, evals = self._score(by_vehicle, deferred)
        best = (score.value(self.w_hard), dict(assignment), score)          # lowest objective seen
        best_valid = (deferred, dict(assignment)) if score.hard == 0 else None  # fewest deferrals with NO hard violation
        self.curve.append((0, score.hard, score.deferred))
        step, status = 0, "cap_steps"
        while step < self.max_steps:
            conflicted = self._conflicted(evals, assignment)
            if not conflicted or (score.hard == 0 and not self.inst.allow_defer):
                status = "solved"
                break
            if time.perf_counter() - t0 > self.max_seconds:
                status = "cap_time"
                break
            step += 1
            pid = conflicted[int(self.rng.integers(len(conflicted)))]
            old = assignment[pid]
            dom = self.domains[pid]
            if self.rng.random() < self.p_random:                   # random-walk step
                choice = dom[int(self.rng.integers(len(dom)))]
            else:                                                   # min-conflicts step
                scored = []
                for val in dom:
                    self.st.assignments += 1
                    nbv = self._move(by_vehicle, pid, old, val)
                    d = deferred - (old == DEFER) + (val == DEFER)
                    sc, _ = self._score(nbv, d)
                    scored.append((sc.value(self.w_hard), val))
                low = min(c for c, _ in scored)
                ties = [v for c, v in scored if c == low]
                choice = ties[int(self.rng.integers(len(ties)))]
            if choice != old:
                by_vehicle = self._move(by_vehicle, pid, old, choice)
                deferred += (choice == DEFER) - (old == DEFER)
                assignment[pid] = choice
            score, evals = self._score(by_vehicle, deferred)
            if score.value(self.w_hard) < best[0]:
                best = (score.value(self.w_hard), dict(assignment), score)
            if score.hard == 0 and (best_valid is None or deferred < best_valid[0]):
                best_valid = (deferred, dict(assignment))
            if step % 10 == 0 or score.hard == 0:
                self.curve.append((step, score.hard, score.deferred))
        if self.inst.allow_defer:                     # max-CSP: finish the best assignment by deferring what still breaks a rule
            fixed = self._repair(best[1])
            n = sum(v == DEFER for v in fixed.values())
            if best_valid is None or n < best_valid[0]:
                best_valid = (n, fixed)
        # the answer: a valid schedule if one was seen (fewest deferrals), else the least-violating assignment
        if best_valid is not None:
            final = best_valid[1]
            self.st.status = "solved" if best_valid[0] == 0 else f"valid, {best_valid[0]} deferred"
        else:
            final = best[1]
            self.st.status = status if status != "solved" else "cap_steps"
        self.st.max_depth = step                      # steps taken (reported as "steps")
        self.st.seconds = time.perf_counter() - t0
        name = "min-conflicts" + (" (max-CSP, defer allowed)" if self.inst.allow_defer else "")
        res = Result(name, final, self.st, check(self.inst, final), self.curve)
        res.steps = step
        return res


def solve(inst: CSPInstance, max_steps=20_000, max_seconds=180.0, seed=0, p_random=0.1, w_hard=10) -> Result:
    return MinConflicts(inst, max_steps, max_seconds, seed, p_random, w_hard).run()

"""Project Stage 2 (Task 2): CSP model, checker, backtracking (MRV / FC / LCV), min-conflicts.

Small hand-made instances are solved by brute force (every complete assignment checked), so the solvers can be compared
with the truth; forward checking is tested for SOUNDNESS (it never removes a value that a valid solution uses)."""
import itertools
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.project import api, parcels as P  # noqa: E402
from src.project.csp import backtracking as BT, min_conflicts as MC  # noqa: E402
from src.project.csp.checker import check, replay  # noqa: E402
from src.project.csp.model import (DEFER, VehicleState, daily_instance, make_instance, simulate_trip,  # noqa: E402
                                   stress_instance)
from src.project.instance import PROJECT  # noqa: E402

SMALL = PROJECT.with_(fleet_size=2, vehicle_capabilities=(("standard", "cold_chain", "fragile"), ("standard", "fragile")),
                      horizon_slots=4, vehicle_capacity=2, window_width=2)


def _near_cells(k):
    """k destinations with the shortest fuel-aware round trips (all inside the fuel network)."""
    pool = sorted(P.destination_pool(), key=lambda c: (P.fuel_round_trip(c), c))
    return pool[:k]


def _small(spec, slot_len=150.0, bays=None):
    """spec = [(class, first_slot), ...] -> a tiny instance with 2 vehicles, 4 slots, windows of 2, capacity 2."""
    cells = _near_cells(len(spec))
    parcels = tuple(P.Parcel(i, cells[i], cls, f, f + 1) for i, (cls, f) in enumerate(spec))
    return make_instance(parcels, SMALL, name=f"small{len(spec)}-{slot_len}", slot_len=slot_len, bays=bays)


def _brute(inst):
    doms = [inst.domain(p.pid) for p in inst.parcels]
    out = []
    for combo in itertools.product(*doms):
        a = {p.pid: v for p, v in zip(inst.parcels, combo)}
        if check(inst, a).valid:
            out.append(a)
    return out


SPECS = [
    [("standard", 0), ("standard", 0), ("fragile", 1), ("cold_chain", 2)],
    [("cold_chain", 0), ("cold_chain", 0), ("cold_chain", 0), ("standard", 1)],      # 3 cold-chain parcels on one vehicle, cap 2
    [("standard", 0), ("standard", 0), ("standard", 0), ("standard", 0), ("standard", 0)],
    [("fragile", 2), ("standard", 2), ("cold_chain", 1), ("standard", 0), ("standard", 1)],
]


@pytest.mark.parametrize("spec", SPECS)
@pytest.mark.parametrize("variant", [dict(mrv=False, fc=False, lcv=False), dict(mrv=True, fc=False, lcv=False),
                                     dict(mrv=True, fc=True, lcv=False), dict(mrv=True, fc=True, lcv=True)])
def test_backtracking_agrees_with_brute_force(spec, variant):
    inst = _small(spec)
    truth = _brute(inst)
    r = BT.solve(inst, max_seconds=60, **variant)
    if truth:
        assert r.stats.status == "solved" and r.check.valid
    else:
        assert r.stats.status == "no_solution" and r.assignment is None


def test_the_small_specs_include_feasible_and_infeasible_cases():
    found = [bool(_brute(_small(s))) for s in SPECS]
    assert any(found) and not all(found)


@pytest.mark.parametrize("spec", SPECS)
def test_forward_checking_never_removes_a_value_of_a_valid_solution(spec):
    inst = _small(spec)
    for sol in _brute(inst)[:25]:
        b = BT.Backtracker(inst)
        domains, by_vehicle, unassigned = dict(b.static), {}, frozenset(b.static)
        for pid in sorted(sol):                                   # assign the solution in id order, FC after each step
            val = sol[pid]
            assert val in domains[pid]
            by_vehicle = b._with(by_vehicle, pid, val)
            unassigned = unassigned - {pid}
            assert b.consistent(by_vehicle, b._open(domains, unassigned))
            domains, _ = b._forward(by_vehicle, domains, unassigned)
            assert domains is not None
            for q in unassigned:
                assert sol[q] in domains[q]


@pytest.mark.parametrize("spec", SPECS)
def test_min_conflicts_finds_a_valid_schedule_when_one_exists(spec):
    inst = _small(spec)
    if _brute(inst):
        m = MC.solve(inst, max_steps=3000, seed=0)
        assert m.check.valid


# ---------------------------------------------------------------- the checker catches every rule
def test_checker_reports_each_rule():
    inst = _small([("standard", 0), ("standard", 0), ("standard", 0), ("cold_chain", 0)])
    assert check(inst, {0: (0, 2), 1: (0, 0), 2: (1, 0), 3: (0, 1)}).by_rule().get("a")      # slot outside window
    assert check(inst, {0: (0, 0), 1: (1, 0), 2: (1, 1), 3: (1, 1)}).by_rule().get("b")      # cold chain on V1
    assert check(inst, {0: (0, 0), 1: (0, 0), 2: (0, 1), 3: (0, 1)}).by_rule().get("c")      # 4 parcels in one trip, capacity 2
    # (d): two far parcels in one slot of a short slot
    far = sorted(P.destination_pool(), key=lambda c: -P.fuel_round_trip(c))[:2]
    fi = make_instance((P.Parcel(0, far[0], "standard", 0, 1), P.Parcel(1, far[1], "standard", 0, 1)), SMALL, slot_len=150.0)
    assert check(fi, {0: (0, 0), 1: (0, 0)}).by_rule().get("d")
    # (e): both vehicles reload in slot 1 with one bay
    ei = _small([("standard", 0), ("standard", 0), ("standard", 2), ("standard", 2)], slot_len=400.0)
    assert check(ei, {0: (0, 0), 1: (1, 0), 2: (0, 2), 3: (1, 2)}).by_rule().get("e")
    # (f): a destination outside the fuel network cannot be driven to on the tank
    outside = next(c for c in api.city().cells if c not in api.serviceable_cells())
    xi = make_instance((P.Parcel(0, outside, "standard", 0, 1),), SMALL, slot_len=5000.0)
    assert check(xi, {0: (0, 0)}).by_rule().get("f")
    # deferring is only allowed on a max-CSP instance
    assert check(inst, {0: DEFER, 1: (0, 0), 2: (1, 0), 3: (0, 1)}).by_rule().get("defer")


def test_trip_simulation_waits_for_the_slot_and_returns_home():
    inst = _small([("standard", 2)], slot_len=150.0)
    t = simulate_trip(inst, ((2, 0),), 0.0)
    assert t.ok and t.deliveries[0] == pytest.approx(300.0)               # early arrival waits for slot 2
    assert t.route_points[0] == t.route_points[-1] == inst.depot and t.back > 300.0


def test_rescheduling_state_needs_a_bay_and_respects_ready_time():
    vs = (VehicleState(0, ready_time=400.0, first_run_needs_bay=True, min_slot=2), VehicleState(1))
    inst = make_instance((P.Parcel(0, _near_cells(1)[0], "standard", 1, 3),), SMALL, vehicles=vs, slot_len=150.0)
    assert (0, 1) not in inst.domain(0)                                    # V0 cannot deliver before its min slot
    assert check(inst, {0: (0, 2)}).by_rule().get("d")                     # back at 400 > 2*150: too late to reload for slot 2
    assert check(inst, {0: (0, 3)}).valid                                  # reload in slot 2 (ends 450 >= 400), deliver in 3


# ---------------------------------------------------------------- the real instances
def test_daily_instance_is_solved_by_both_methods_and_checked():
    inst = daily_instance(0)
    r = BT.solve(inst, max_seconds=120)
    assert r.stats.status == "solved" and r.check.valid and r.check.scheduled == 31
    m = MC.solve(inst, max_steps=5000, seed=0)
    assert m.check.valid
    again = MC.solve(inst, max_steps=5000, seed=0)
    assert again.assignment == m.assignment and again.steps == m.steps      # seeded: same run twice


def test_counting_bound_of_the_stress_instance():
    st = stress_instance()
    assert st.max_parcels_bound() == 56 and len(st.parcels) == 149
    assert DEFER in st.domain(0) and DEFER not in daily_instance(0).domain(0)


@pytest.mark.parametrize("day", [0, 1, 2])
def test_forward_checking_keeps_whole_real_schedules_alive(day):
    """Soundness on the real map (far parcels, refuelling, fragile detours): take valid schedules found by a DIFFERENT method
    (min-conflicts), assign them in random orders, and check that forward checking never removes a value they need."""
    import numpy as np
    inst = daily_instance(day)
    for seed in range(3):
        sol = MC.solve(inst, max_steps=5000, seed=seed)
        assert sol.check.valid and replay(inst, sol.assignment) == []
        b = BT.Backtracker(inst)
        domains, by_vehicle, unassigned = dict(b.static), {}, frozenset(b.static)
        for pid in np.random.default_rng(seed).permutation(len(inst.parcels)):
            pid = int(pid)
            assert sol.assignment[pid] in domains[pid]
            by_vehicle = b._with(by_vehicle, pid, sol.assignment[pid])
            unassigned = unassigned - {pid}
            assert b.consistent(by_vehicle, b._open(domains, unassigned))
            domains, _ = b._forward(by_vehicle, domains, unassigned)
            assert domains is not None and all(sol.assignment[q] in domains[q] for q in unassigned)


def test_replay_audits_the_solver_schedule_and_notices_broken_ones():
    inst = daily_instance(0)
    a = BT.solve(inst).assignment
    assert replay(inst, a) == []
    assert replay(inst, {pid: (0, inst.by_pid[pid].first) for pid in a})            # everything on V0
    late = dict(a)
    late[0] = (a[0][0], inst.by_pid[0].last + 1)                                     # one parcel outside its window
    assert replay(inst, late)


@pytest.mark.slow
def test_stress_instance_proved_unsolvable_and_min_conflicts_stays_within_the_bound():
    r = BT.solve(stress_instance(allow_defer=False), max_assignments=200_000, max_seconds=300)
    assert r.stats.status == "no_solution"
    m = MC.solve(stress_instance(), max_steps=10_000, seed=0)
    assert not m.check.violations and 0 < m.check.scheduled <= 56 and replay(stress_instance(), m.assignment) == []

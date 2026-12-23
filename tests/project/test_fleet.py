"""Project Stages 5 and 6 (Task 4): baseline, day simulation, disruptions, configurations."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.project import api, city, parcels  # noqa: E402
from src.project.fleet import day_sim as S  # noqa: E402
from src.project.fleet.baseline import round_robin  # noqa: E402
from src.project.fleet.compare import t_ci  # noqa: E402
from src.project.instance import PROJECT  # noqa: E402

QUIET = dict(rival=False, slips=False, delays=False, disruptions=False)


@pytest.fixture(scope="module")
def full_day():
    """Day 0 in C1 with everything switched on, trace kept."""
    return S.run_day(0, S.C1, trace=True)


def test_round_robin_respects_capacity_and_capabilities():
    ps = parcels.generate("daily", 0)
    trips = round_robin(ps, PROJECT, range(3))
    by = {p.pid: p for p in ps}
    assert sorted(p for t in trips.values() for load in t for p in load) == [p.pid for p in ps]
    assert all(len(load) <= PROJECT.vehicle_capacity for t in trips.values() for load in t)
    assert all(PROJECT.can_carry(v, by[p].cls) for v, t in trips.items() for load in t for p in load)


def test_a_quiet_day_keeps_the_schedule():
    """No slips, rival, delays or disruptions: the CSP promises every parcel on time, and the simulation must keep that promise."""
    r = S.run_day(0, S.Setup("quiet", risk=False, **QUIET))
    assert r.on_time_rate == 1.0 and r.helps == r.interceptions == r.replans == r.reschedules == 0
    _, method, status, plan = r.schedules[0]
    assert (method, status) == ("backtracking", "solved") and {p: v for p, (v, _) in plan.items()} == r.by_van


def test_the_same_day_twice_is_identical(full_day):
    again = S.run_day(0, S.C1)
    assert again.summary() == full_day.summary() and again.delivered == full_day.delivered


def test_each_disruption_fires_in_its_slot_and_reschedules(full_day):
    r = full_day
    assert r.reschedules == 3 and len(r.schedules) == 4
    assert [round(c / r.slot) for c, *_ in r.schedules] == [0, 3, 4, 8]
    for text, slot in (("S2 is closed", 3), ("V0 breaks down", 4), ("rival swarm", 8)):
        assert any(text in e and c == slot * r.slot for c, e in r.events), text


def test_after_the_breakdown_v0_delivers_nothing_and_cold_chain_is_reported(full_day):
    r, by = full_day, {p.pid: p for p in full_day.parcels}
    assert all(t <= 4 * r.slot for p, t in r.delivered.items() if r.by_van[p] == 0)
    assert r.unservable and all(by[p].cls == "cold_chain" and p not in r.delivered for p in r.unservable)
    assert all(PROJECT.can_carry(v, by[p].cls) for p, v in r.by_van.items())           # rule (b) holds in every reschedule


def test_no_parcel_is_delivered_early_or_twice_and_closed_road_stays_empty(full_day):
    r, by = full_day, {p.pid: p for p in full_day.parcels}
    assert all(t >= by[p].first * r.slot for p, t in r.delivered.items())
    shut = city.segment_cells(2)
    seen = {}
    for clock, vid, cell, *_ in r.trace:
        if cell in shut and clock > 3 * r.slot + 60:
            assert seen.get(vid) in shut, "a van drove onto the closed segment"       # leaving it is allowed
        seen[vid] = cell


def test_a_van_caught_on_a_closing_road_can_leave_it():
    for cell in city.segment_cells(2):
        sim = S.DaySim(0, S.Setup("caught", risk=False, **{**QUIET, "disruptions": True}))
        sim.run(until=0.5 * sim.slot)
        van = sim.vans[1]
        assert van.state == "driving"
        van.van.pos, van.van.fuel = cell, 200.0
        sim.closed = city.segment_cells(2)
        sim._head_for_next(van, fresh=False)
        for _ in range(12):
            sim._step(van)
        assert van.van.pos not in sim.closed and van.van.helps == 0 and van.van.ctx.model.closed == sim.closed


def test_route_cost_adds_up_from_the_trace_without_fragile_parcels():
    ps = tuple(p for p in parcels.generate("daily", 0) if p.cls == "standard")[:8]
    r = S.DaySim(0, S.Setup("audit", risk=False, disruptions=False), trace=True, parcel_list=ps).run()
    from src.project import api
    ct = api.city()
    drive = sum(8.0 if out == "wait" else ct.terrain[cell] for _, _, cell, _, out, _ in r.trace)
    assert r.route_cost == pytest.approx(drive + S.HELP_TIME * r.helps) and len(r.delivered) == 8


def test_c2_with_lambda_zero_is_c1():
    pc = PROJECT.with_(risk_lambda=0.0)
    a, b = S.run_day(1, S.C1, pc), S.run_day(1, S.C2, pc)
    assert a.delivered == b.delivered and a.route_cost == b.route_cost


def test_student_interval():
    m, h = t_ci([1, 2, 3, 4])
    assert m == 2.5 and h == pytest.approx(2.054, abs=0.001)


def test_comparison_runs_in_batches_and_finishes(monkeypatch):
    """Regression: replacing pool workers with max_tasks_per_child hung the 30-day run. Two small batches must come back complete, in order."""
    from src.project.fleet import compare
    monkeypatch.setattr(compare, "BATCH", 4)
    df = compare.play([0], workers=2)                    # 6 jobs = one batch of 4 and one of 2
    assert list(df.config) == ["C0", "C1", "C2"] * 2 and list(df.disruptions) == [True] * 3 + [False] * 3
    assert df[df.disruptions].reschedules.eq(3).all()


@pytest.mark.parametrize("day,cfg", [(0, "C2"), (3, "C0"), (3, "C2"), (4, "C0"), (7, "C1")])
def test_independent_audit_of_whole_days(day, cfg):
    """Every move, tank, load, delivery, the bay and the breakdown, rechecked from the raw trace. On days 3 and 4 a van used to deliver a
    parcel after its breakdown, because a delivery that had to wait for the window was booked in advance."""
    from src.project.fleet.audit import audit
    assert audit(S.run_day(day, S.SETUPS[cfg], trace=True)) == []


def test_the_audit_notices_manipulated_days(full_day):
    """An audit that never complains would be worthless: change one thing at a time and it must object."""
    import copy
    from src.project.fleet.audit import audit
    assert audit(full_day) == []
    pid, t = next(iter(full_day.delivered.items()))

    def broken(change):
        r = copy.deepcopy(full_day)
        change(r)
        return audit(r)
    i = next(k for k, x in enumerate(full_day.trace) if x[4] == "ok" and k > 50)
    x = full_day.trace[i]
    assert broken(lambda r: r.trace.__setitem__(i, (*x[:2], (0, 0), *x[3:])))                            # a van jumps
    assert broken(lambda r: r.trace.__setitem__(i, (*x[:3], x[3] + 1, *x[4:])))                          # one unit of fuel too much
    assert broken(lambda r: r.events.append((11 * r.slot, "V0 delivers parcel 0 (standard) on time")))   # a broken van delivers
    assert broken(lambda r: r.delivered.pop(pid))                                                        # a delivery is missing
    assert broken(lambda r: r.delivered.__setitem__(pid, 10 ** 6))                                       # a late parcel counted as on time


def test_tape_is_the_same_day_as_the_trace():
    """The recording behind the animated map: same moves, no gap or overlap in time, every delivery at the right place, rival on streets."""
    r = S.run_day(0, S.C2, trace=True)
    ct, tape = api.city(), r.tape
    assert [(round(e, 1), v, c, f, o) for _, e, v, c, f, o, *_ in tape.steps] == [x[:5] for x in r.trace]
    for v in range(3):
        mine = [x for x in tape.steps if x[2] == v]
        assert all(a[1] <= b[0] + 1e-9 for a, b in zip(mine, mine[1:]))
        assert mine[-1][6] <= r.route_cost and all(a[6] <= b[6] for a, b in zip(mine, mine[1:]))
        times = [t for t, w, *_ in tape.phases if w == v]
        assert times == sorted(times)
        for t, w, cells in tape.plans:                                                  # a plan starts where the van is and follows the streets
            if w == v:
                assert all(b in ct.out[a] for a, b in zip(cells, cells[1:]))
    assert sum(x[7] for x in tape.steps) == r.interceptions and sum(x[5] == "slip" for x in tape.steps) > 0
    broke = next(t for t, e in r.events if "breaks down" in e)
    assert [p for t, v, p, _ in tape.phases if v == 0 and t >= broke] == ["down"]
    pos = r.rival_start
    for _, what in tape.rival:                                                          # one cell per move, two moves per turn after the swarm
        for c in (what if isinstance(what, tuple) else ()):
            assert c == pos or c in ct.out[pos]
            pos = c
    assert max(len(w) for _, w in tape.rival if isinstance(w, tuple)) == 2
    assert S.run_day(0, S.C2).tape is None                                              # nothing is recorded unless asked for

"""Project Stage 1: plan/cost API, fuel-aware legs, road segments, districts, parcels, project config."""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src import config as C  # noqa: E402
from src.project import api, city, parcels  # noqa: E402
from src.project.instance import PROJECT  # noqa: E402

DEPOT = C.DEFAULT.start
STOPS = C.DEFAULT.stops


# ---------------------------------------------------------------- plan(start, goals) reproduces the OEL
def test_plan_reproduces_the_oel_optimum_418_and_its_twist_off_variants():
    full = api.plan(DEPOT, STOPS, fragile_goals=[C.DEFAULT.fragile_stop])
    assert full.solved and full.cost == 418 and full.expanded == 4355            # same as OEL A* with the own heuristic
    assert set(full.order) == set(STOPS) and full.route[0] == DEPOT
    assert api.plan(DEPOT, STOPS, fragile_goals=[C.DEFAULT.fragile_stop], use_fuel=False).cost == 407
    assert api.plan(DEPOT, STOPS).cost == 359                                     # no fragile parcel
    assert api.route_cost(full.route, fragile_goals=[C.DEFAULT.fragile_stop]) == 418


def test_plan_route_is_legal_under_the_fuel_rules():
    r = api.plan(DEPOT, STOPS, fragile_goals=[C.DEFAULT.fragile_stop])
    ct = api.city()
    fuel = ct.capacity
    for a, b in zip(r.route, r.route[1:]):
        assert b in ct.out[a]                                                     # one-way respected
        fuel -= ct.terrain[b]
        assert fuel >= 0
        if b in ct.stations:
            fuel = ct.capacity
    assert r.burn == sum(ct.terrain[c] for c in r.route[1:])


def test_plan_round_trip_and_partial_tank():
    r = api.plan(DEPOT, [STOPS[0]], return_home=True)
    assert r.solved and r.route[-1] == DEPOT and r.cost >= api.cost(DEPOT, STOPS[0]) + api.cost(STOPS[0], DEPOT)
    low = api.plan(STOPS[0], [STOPS[1]], fuel=10)
    high = api.plan(STOPS[0], [STOPS[1]])
    assert low.cost >= high.cost                                                  # less fuel never makes it cheaper


def test_plan_rejects_unreachable_or_closed_goals():
    blocked = next(tuple(map(int, c)) for c in np.argwhere(C.INSTANCE.grid < 0))
    assert not api.plan(DEPOT, [blocked]).solved
    closed = api.CostModel(closed=frozenset({STOPS[0]}))
    assert not api.plan(DEPOT, [STOPS[0]], model=closed).solved


# ---------------------------------------------------------------- cost(a, b)
def test_cost_is_directed_and_matches_its_path():
    a, b = DEPOT, (14, 24)
    assert api.cost(a, b) != api.cost(b, a)                                       # one-way streets make it asymmetric
    p = api.path(a, b)
    ct = api.city()
    assert p[0] == a and p[-1] == b and api.cost(a, b) == sum(ct.terrain[c] for c in p[1:])
    assert api.cost(a, a) == 0


def test_cost_obeys_the_triangle_inequality_on_a_sample():
    rng = np.random.default_rng(0)
    pool = parcels.destination_pool()
    for _ in range(60):
        x, y, z = (pool[int(i)] for i in rng.integers(len(pool), size=3))
        assert api.cost(x, z) <= api.cost(x, y) + api.cost(y, z) + 1e-9


def test_cost_models_only_raise_costs():
    pool = parcels.destination_pool()
    seg0 = city.segment_cells(0)
    flat = api.RiskLayer("test-1.5", np.full(C.INSTANCE.grid.shape, 1.5))
    for b in pool[::40]:
        plain = api.cost(DEPOT, b)
        assert api.cost(DEPOT, b, api.CostModel(closed=seg0)) >= plain
        assert api.cost(DEPOT, b, api.CostModel(fragile=True)) >= plain
        assert api.cost(DEPOT, b, api.CostModel(risk=flat)) == pytest.approx(1.5 * plain)
    with pytest.raises(ValueError):
        api.RiskLayer("bad", np.full(C.INSTANCE.grid.shape, 0.9))


# ---------------------------------------------------------------- fuel-aware legs
def _replay_leg(a, b, start_fuel, lg):
    ct = api.city()
    cells = lg.cells(a, b)
    fuel = ct.capacity if start_fuel is None or a in ct.stations else start_fuel
    total = 0
    for x, y in zip(cells, cells[1:]):
        assert y in ct.out[x]
        fuel -= ct.terrain[y]
        total += ct.terrain[y]
        assert fuel >= 0, "leg runs dry"
        if y in ct.stations:
            fuel = ct.capacity
    return total, fuel


def test_every_day0_leg_is_drivable_and_keeps_the_reserve():
    ct = api.city()
    P = parcels.generate("daily", 0)
    pairs = [(ct.depot, p.dest, None) for p in P] + [(p.dest, q.dest, api.reserve(p.dest)) for p in P[:8] for q in P[:8] if p != q]
    for a, b, f in pairs:
        lg = api.leg(a, b, f)
        assert lg.ok, (a, b, f)
        total, left = _replay_leg(a, b, f, lg)
        assert total == pytest.approx(lg.burn)                   # the burn it reports is the burn you really drive
        assert lg.cost == pytest.approx(lg.burn)                 # plain model: cost of a cell = its terrain cost = fuel
        assert left >= lg.arrive_fuel - 1e-9                     # accounting is conservative (crossing a station only helps)
        assert lg.arrive_fuel >= api.reserve(b) - 1e-9           # reserve rule
        assert lg.cost >= api.cost(a, b) - 1e-9                  # never cheaper than the tank-free path


def test_leg_is_impossible_from_an_empty_tank_far_from_stations():
    far = max(parcels.destination_pool(), key=lambda c: api.reserve(c))
    target = max(parcels.destination_pool(), key=lambda c: api.cost(far, c))
    assert not api.leg(far, target, fuel=0).ok


def test_serviceable_cells_are_exactly_the_fuel_reachable_ones():
    ct = api.city()
    ok = api.serviceable_cells()
    assert 0 < len(ok) < len(ct.cells)
    for c in list(ok)[::25]:
        assert api.leg(ct.depot, c).ok
    outside = [c for c in ct.cells if c not in ok]
    assert all(min(api.burn(s, c) for s in ct.stations) + api.reserve(c) > ct.capacity for c in outside[::25])


# ---------------------------------------------------------------- segments and districts
def test_four_disjoint_segments_that_keep_the_city_strongly_connected():
    segs = city.segments()
    assert [s.index for s in segs] == [0, 1, 2, 3]
    cells = [c for s in segs for c in s.cells]
    assert len(cells) == len(set(cells)) == 4 * city.SEGMENT_LEN
    ct = api.city()
    assert not set(cells) & set(ct.stations)
    for s in segs:
        assert all(int(ct.grid[c]) == 0 for c in s.cells)                         # road cells
        assert city._strongly_connected_without(ct, s.cells)
        assert all(c in ct.cells and api.cost(DEPOT, c) < api.INF for c in s.cells)
    assert segs[0].traffic >= segs[1].traffic >= segs[2].traffic >= segs[3].traffic


def test_closing_the_disrupted_segment_keeps_every_destination_reachable():
    d = PROJECT.disruption("road_closure")
    closed = api.CostModel(closed=city.segment_cells(d.target))
    for p in parcels.generate("daily", 0):
        assert api.cost(DEPOT, p.dest, closed) < api.INF and api.cost(p.dest, DEPOT, closed) < api.INF


def test_districts_partition_the_city():
    ds = city.districts()
    allc = [c for cells in ds.values() for c in cells]
    assert len(allc) == len(set(allc)) == len(api.city().cells)
    assert city.district_of((0, 17)) == "north" and city.district_of((33, 17)) == "south"
    assert city.district_of((17, 0)) == "west" and city.district_of((17, 33)) == "east"


# ---------------------------------------------------------------- parcels and the project config
def test_parcels_are_deterministic_and_valid():
    a, b = parcels.generate("daily", 0), parcels.generate.__wrapped__("daily", 0)
    assert a == b and len(a) == PROJECT.parcels_per_day
    assert parcels.generate("daily", 1) != a
    stress = parcels.generate("stress")
    assert len(stress) == PROJECT.stress_parcels
    pool = set(parcels.destination_pool())
    for p in a + stress:
        assert p.dest in pool and p.cls in ("standard", "fragile", "cold_chain")
        assert 0 <= p.first <= p.last < PROJECT.horizon_slots and p.last - p.first + 1 == PROJECT.window_width
    assert not pool & set(city.all_segment_cells()) and api.city().depot not in pool


def test_project_config_matches_the_generator_and_validates():
    assert PROJECT.validate() == []
    assert PROJECT.capable_vehicles("cold_chain") == (0,)
    assert PROJECT.capable_vehicles("fragile") == (0, 1, 2)
    assert PROJECT.disruption("vehicle_breakdown").target == 0
    assert set(PROJECT.class_probabilities()) == {"standard", "fragile", "cold_chain"}
    assert PROJECT.with_(charging_bays=0).validate() and PROJECT.with_(risk_lambda=-1).validate()


def test_slot_length_rule():
    assert parcels.slot_length() == 495.0                                      # D-1 rule on day 0 (recorded in DECISIONS.md)
    assert parcels.slot_length(PROJECT.with_(slot_length=300)) == 300.0


def test_a_fragile_drive_falls_back_to_the_shortest_way_when_the_smooth_one_does_not_fit_the_tank():
    """With just enough fuel for the plain way, a fragile drive must still be possible, priced as the fragile price of the cells driven."""
    ct, m, used = api.city(), api.CostModel(fragile=True), 0
    ps = parcels.destination_pool()[::4]
    for a in ps:
        for b in ps:
            fuel = api.burn(a, b) + api.reserve(b)
            if a == b or fuel > ct.capacity or not api.leg(a, b, fuel).ok:
                continue
            lg = api.leg(a, b, fuel, m)
            assert lg.ok
            cells = lg.cells(a, b, m)
            assert lg.cost == sum(m.step(ct, x) for x in cells[1:]) and lg.burn == sum(ct.terrain[x] for x in cells[1:])
            used += lg.paths is not None
    assert used > 0

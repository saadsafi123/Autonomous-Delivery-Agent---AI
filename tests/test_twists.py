import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src import config as C
from src.twists.base import PRUNED, TwistStack
from src.twists.build import build_stack
from src.twists.fuel import FuelTwist, burn_on_slip, make_dead_fn
from src.twists.graph import bfs_reach, component, free_neighbours, is_strongly_connected
from src.twists.one_way import generate_one_way
from src.twists.verify import ucs_tour

CFG = C.DEFAULT
GRID = C.INSTANCE.grid


# ---------------- graph helpers ----------------
def test_strong_connectivity_detects_a_broken_graph():
    # 0 -> 1 -> 2 -> 0 is a cycle (strongly connected); dropping 2 -> 0 breaks it
    out = {0: {1}, 1: {2}, 2: {0}}
    rev = {1: {0}, 2: {1}, 0: {2}}
    assert is_strongly_connected(out, rev, 0, {0, 1, 2})
    out[2].discard(0); rev[0].discard(2)
    assert not is_strongly_connected(out, rev, 0, {0, 1, 2})


# ---------------- one-way streets ----------------
@pytest.fixture(scope="module")
def one_way():
    return generate_one_way(GRID, CFG.start, 0.25, "one_way")


def test_one_way_is_deterministic(one_way):
    again = generate_one_way(GRID, CFG.start, 0.25, "one_way")
    assert again[0] == one_way[0] and again[1] == one_way[1]


def test_one_way_seed_matters(one_way):
    other = generate_one_way(GRID, CFG.start, 0.25, "one_way:other")
    assert other[0] != one_way[0]


def test_one_way_actual_fraction_recorded(one_way):
    forb, info = one_way
    assert info["oriented"] == len(forb)
    assert info["actual_fraction"] == pytest.approx(len(forb) / info["pairs"])
    assert info["actual_fraction"] <= 0.25 + 1e-9
    assert info["actual_fraction"] > 0.15          # sanity: the twist is really present


def test_one_way_edges_are_valid_and_never_both_directions(one_way):
    forb, _ = one_way
    for a, b in forb:
        assert b in free_neighbours(GRID, a)
        assert (b, a) not in forb                  # a road is never closed both ways


def test_one_way_graph_stays_strongly_connected(one_way):
    """Independent re-check: rebuild the directed graph from the forbidden set."""
    forb, _ = one_way
    comp = component(GRID, CFG.start)
    out = {c: {n for n in free_neighbours(GRID, c) if (c, n) not in forb} for c in comp}
    rev = {c: set() for c in comp}
    for a, nbs in out.items():
        for b in nbs:
            rev[b].add(a)
    assert is_strongly_connected(out, rev, CFG.start, comp)
    # strong connectivity => every key point reaches every other (any delivery order is possible)
    keys = [CFG.start, *CFG.stops]
    for k in keys:
        assert all(t in bfs_reach(out, k) for t in keys)


def test_one_way_rejects_orientation_that_breaks_connectivity():
    # a straight corridor: closing any direction disconnects it, so nothing may become one-way
    grid = [[0, 0, 0, 0, 0]]
    forb, info = generate_one_way(grid, (0, 0), 0.5, "one_way")
    assert forb == frozenset() and info["actual_fraction"] == 0.0 and info["rejected"] > 0


def test_one_way_changes_transitions():
    stack = build_stack(CFG.with_(fuel_limit=False))
    plain = build_stack(CFG.with_(fuel_limit=False, one_way_streets=False))
    forb = stack.get("one_way_streets").forbidden
    a, b = next(iter(forb))
    assert b in [m[0] for m in plain.moves(a, plain.initial_extras())]
    assert b not in [m[0] for m in stack.moves(a, stack.initial_extras())]


# ---------------- fuel twist: unit rules ----------------
def test_fuel_rules_unit():
    t = FuelTwist(capacity=100, stations={(0, 0), (5, 5)})
    assert t.init_extra() == 100
    assert t.next_extra((1, 1), (1, 2), 8, 50) == 42           # burns the entered cell's cost
    assert t.next_extra((1, 1), (1, 2), 8, 7) is PRUNED         # cannot afford
    assert t.next_extra((1, 1), (1, 2), 8, 8) == 0              # exactly enough is fine
    assert t.next_extra((5, 4), (5, 5), 9, 20) == 100           # station => full tank
    assert burn_on_slip(50, 8) == 42                            # slipped move still burns fuel
    assert burn_on_slip(5, 8) is None


# ---------------- fuel twist: feasibility on our instance ----------------
@pytest.fixture(scope="module")
def solved():
    stack = build_stack(CFG)
    base = build_stack(CFG.with_(fuel_limit=False))
    dead = make_dead_fn(stack, base, CFG)
    con = ucs_tour(stack, CFG.start, CFG.stops, CFG.return_to_depot, dead_fn=dead, want_path=True)
    unc = ucs_tour(base, CFG.start, CFG.stops, CFG.return_to_depot, want_path=True)
    return stack, base, con, unc


def test_fuel_twist_feasible_and_binding(solved):
    stack, _, con, unc = solved
    info = stack.get("fuel_limit_with_charging_stations").info
    assert con["found"] and info["feasible"]
    assert unc["cost"] > CFG.fuel_capacity          # fuel-free optimum cannot be done on one tank
    assert con["cost"] >= unc["cost"]               # constraints never make the plan cheaper
    assert info["fuel_optimum"] == con["cost"]


def test_stations_include_depot_and_count(solved):
    stack, *_ = solved
    st = stack.get("fuel_limit_with_charging_stations").stations
    assert CFG.start in st and len(st) == CFG.n_stations + 1


def test_fuel_plan_replays_legally(solved):
    """Walk the found plan with an independent fuel simulation: never below 0, visits all stops."""
    stack, _, con, _ = solved
    stations = stack.get("fuel_limit_with_charging_stations").stations
    path, fuel, total, seen = con["path"], CFG.fuel_capacity, 0, set()
    out_ok = stack.get("one_way_streets")
    for a, b in zip(path, path[1:]):
        assert b in free_neighbours(GRID, a) and (a, b) not in out_ok.forbidden
        cost = stack.terrain_cost(b)
        assert fuel >= cost
        fuel = CFG.fuel_capacity if b in stations else fuel - cost
        total += cost
        seen.add(b)
    assert total == con["cost"]
    assert set(CFG.stops) <= seen


def test_fuel_not_binding_raises():
    with pytest.raises(RuntimeError):
        build_stack(CFG.with_(fuel_capacity=1000))


def test_station_selection_is_deterministic(solved):
    stack, *_ = solved
    again = build_stack(CFG).get("fuel_limit_with_charging_stations")
    assert again.stations == stack.get("fuel_limit_with_charging_stations").stations


def test_return_to_depot_flag_is_feasible_and_costs_more(solved):
    _, _, con, _ = solved
    cfg = CFG.with_(return_to_depot=True)
    stack = build_stack(cfg)
    base = build_stack(cfg.with_(fuel_limit=False))
    res = ucs_tour(stack, cfg.start, cfg.stops, True, dead_fn=make_dead_fn(stack, base, cfg), want_path=True)
    assert res["found"] and res["path"][-1] == cfg.start
    assert res["cost"] > con["cost"]


# ---------------- config switches and third-twist hook ----------------
def test_twists_off_gives_plain_grid():
    plain = build_stack(CFG.with_(one_way_streets=False, fuel_limit=False))
    assert plain.twists == []
    cell = CFG.start
    assert sorted(m[0] for m in plain.moves(cell, ())) == sorted(free_neighbours(GRID, cell))


def test_third_twist_hook_disabled_by_default_and_noop_when_enabled():
    assert CFG.third_twist is False
    assert all(t.name != "third_twist" for t in build_stack(CFG.with_(fuel_limit=False)).twists)
    on = build_stack(CFG.with_(fuel_limit=False, third_twist=True))
    off = build_stack(CFG.with_(fuel_limit=False))
    assert on.get("third_twist") is not None
    for cell in [CFG.start, CFG.stops[0]]:
        a = [(n, c) for n, c, _ in on.moves(cell, on.initial_extras())]
        b = [(n, c) for n, c, _ in off.moves(cell, off.initial_extras())]
        assert a == b


def test_slip_probability_override_does_not_touch_defaults():
    c = CFG.with_(slip_probability=0.5)
    assert c.slip_probability == 0.5 and CFG.slip_probability == 0.2

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src import config as C
from src.twists.base import TwistStack
from src.twists.build import build_stack
from src.twists.fuel import make_dead_fn
from src.twists.graph import component, free_neighbours
from src.twists.third import FragileTwist, build_third, check_fragile_exposure, resolve_fragile_stop
from src.twists.verify import delivery_order, reverse_dists, solve_tour, ucs_tour

CFG = C.DEFAULT
GRID = C.INSTANCE.grid
ON = CFG.with_(fragile_enabled=True)     # the default
OFF = CFG.with_(fragile_enabled=False)   # explicit twist-off comparison
ON_FF = ON.with_(fuel_limit=False)          # fuel-free versions are fast
OFF_FF = OFF.with_(fuel_limit=False)
ROUGH = {2, 3}                              # mud, ford


def rough_cell_with_free_neighbour():
    """(a, b): b is a rough cell next to a."""
    for a in sorted(component(GRID, CFG.start)):
        for b in free_neighbours(GRID, a):
            if int(GRID[b]) in ROUGH:
                return a, b
    raise AssertionError("no rough cell on the grid")


# ---------------- config ----------------
def test_config_defaults():
    assert CFG.fragile_enabled is True                        # on by default (all three twists are part of the instance)
    assert CFG.fragile_multiplier == 2 and CFG.rough_terrains == ("mud", "ford")
    assert CFG.fragile_stop in CFG.stops


def test_fragile_stop_is_seeded_and_deterministic():
    pick = C.INSTANCE.stops[int(C.derived_rng("fragile").integers(len(C.INSTANCE.stops)))]
    assert C.FRAGILE_STOP == pick == CFG.fragile_stop
    assert C.derived_rng("fragile").integers(3) == C.derived_rng("fragile").integers(3)
    picks = {C.derived_rng(f"fragile:{i}").integers(3) for i in range(30)}
    assert len(picks) > 1                                     # the tag really drives the choice


def test_fallback_when_stops_change_live():
    stops = ((5, 5), (6, 6), (7, 7))
    cfg = CFG.with_(stops=stops, fragile_stop=(21, 24))       # old fragile stop is no longer a stop
    s1, src = resolve_fragile_stop(cfg)
    assert src == "derived-fallback" and s1 in stops and resolve_fragile_stop(cfg)[0] == s1
    assert resolve_fragile_stop(CFG)[1] == "config"


def test_build_validation():
    with pytest.raises(ValueError):
        build_third(CFG.with_(fragile_multiplier=0.5))        # < 1 would break admissibility
    with pytest.raises(ValueError):
        build_third(CFG.with_(rough_terrains=("lava",)))


# ---------------- flag off == old behaviour ----------------
def test_flag_off_has_no_fragile_twist_and_old_numbers():
    assert build_stack(OFF_FF).get("fragile_cargo") is None
    assert ucs_tour(build_stack(OFF_FF), CFG.start, CFG.stops)["cost"] == 323   # Stage 0 number
    assert solve_tour(OFF)["cost"] == 359                                      # two-twist number with fuel


def test_multiplier_one_is_a_noop():
    one = build_stack(OFF_FF.with_(fragile_enabled=True, fragile_multiplier=1))
    off = build_stack(OFF_FF)
    a, _ = rough_cell_with_free_neighbour()
    assert [(n, c) for n, c, _ in one.moves(a, one.initial_extras(), 0)] == \
           [(n, c) for n, c, _ in off.moves(a, off.initial_extras(), 0)]


# ---------------- the cost rule ----------------
def test_cost_depends_on_delivered_set():
    a, b = rough_cell_with_free_neighbour()
    stack = build_stack(ON_FF)
    bit = CFG.stops.index(CFG.fragile_stop)
    ex = stack.initial_extras()
    cost = lambda mask: {n: c for n, c, _ in stack.moves(a, ex, mask)}
    terrain = stack.terrain_cost(b)
    assert cost(0)[b] == 2 * terrain                           # carrying: double
    assert cost(1 << bit)[b] == terrain                        # fragile delivered: normal
    other = [i for i in range(3) if i != bit][0]
    assert cost(1 << other)[b] == 2 * terrain                  # delivering a DIFFERENT stop does not help
    for n, c in cost(0).items():                               # smooth cells never change
        if int(GRID[n]) not in ROUGH:
            assert c == stack.terrain_cost(n)


def test_multiplier_and_rough_terrain_are_configurable():
    a, b = rough_cell_with_free_neighbour()
    for mult in (3, 5):
        st = build_stack(ON_FF.with_(fragile_multiplier=mult))
        assert {n: c for n, c, _ in st.moves(a, st.initial_extras(), 0)}[b] == mult * st.terrain_cost(b)
    only_mud = build_stack(ON_FF.with_(rough_terrains=("mud",))).get("fragile_cargo")
    ford = next(c for c in sorted(component(GRID, CFG.start)) if int(GRID[c]) == 3)
    mud = next(c for c in sorted(component(GRID, CFG.start)) if int(GRID[c]) == 2)
    assert only_mud.is_rough(ford) is False and only_mud.is_rough(mud) is True


def test_surcharge_unit_on_tiny_grid():
    grid = [[0, 2, 3, 1]]                                      # road, mud, ford, grass
    tw = FragileTwist(grid, (0, 3), 0, 2, {2, 3})
    assert tw.step_cost((0, 0), (0, 1), 8, None, 0) == 16      # mud doubled
    assert tw.step_cost((0, 1), (0, 2), 9, None, 0) == 18      # ford doubled
    assert tw.step_cost((0, 2), (0, 3), 7, None, 0) == 7       # grass unaffected
    assert tw.step_cost((0, 0), (0, 1), 8, None, 1) == 8       # delivered -> normal


def test_costs_never_below_plain_terrain():
    """Admissibility argument: the twist only raises costs (for every cell and delivered mask)."""
    st = build_stack(ON_FF)
    for a in sorted(component(GRID, CFG.start))[::25]:
        for mask in range(8):
            for n, c, _ in st.moves(a, st.initial_extras(), mask):
                assert c >= st.terrain_cost(n)


# ---------------- cost-only: no extra fuel, no bigger state ----------------
def test_twist_is_stateless_and_adds_no_fuel_burn():
    st_on, st_off = build_stack(ON), build_stack(OFF)
    assert st_on.get("fragile_cargo").init_extra() is None
    fo = st_on.twists.index(st_on.get("fuel_limit_with_charging_stations"))
    ff = st_off.twists.index(st_off.get("fuel_limit_with_charging_stations"))
    a, b = rough_cell_with_free_neighbour()
    on = {n: (c, e[fo]) for n, c, e in st_on.moves(a, st_on.initial_extras(), 0)}
    off = {n: (c, e[ff]) for n, c, e in st_off.moves(a, st_off.initial_extras(), 0)}
    assert on[b][1] == off[b][1]                               # same fuel left after the move
    assert on[b][0] > off[b][0]                                # but a higher travel cost
    assert set(on) == set(off)                                 # same legal moves


def test_state_space_size_unchanged():
    on = ucs_tour(build_stack(ON_FF), CFG.start, CFG.stops, explore_all=True)
    off = ucs_tour(build_stack(OFF_FF), CFG.start, CFG.stops, explore_all=True)
    assert on["distinct_states"] == off["distinct_states"]     # no new state dimension


# ---------------- composition: fuel and one-way unchanged ----------------
def test_one_way_and_fuel_identical_with_twist_on():
    on, off = build_stack(ON), build_stack(OFF)
    assert on.get("one_way_streets").forbidden == off.get("one_way_streets").forbidden
    f_on, f_off = on.get("fuel_limit_with_charging_stations"), off.get("fuel_limit_with_charging_stations")
    assert f_on.stations == f_off.stations and f_on.capacity == f_off.capacity
    for k in ("attempt", "binds", "min_fuel_needed"):
        assert f_on.info[k] == f_off.info[k]
    assert [t.name for t in on.twists] == ["one_way_streets", "fragile_cargo", "fuel_limit_with_charging_stations"]
    assert isinstance(on, TwistStack)


def test_stranded_pruning_ignores_the_surcharge():
    """Fuel burn is terrain cost, so the dead-state test must not change when fragile is on."""
    st_on, st_off = build_stack(ON), build_stack(OFF)
    d_on = make_dead_fn(st_on, build_stack(ON.with_(fuel_limit=False)), ON)
    d_off = make_dead_fn(st_off, build_stack(OFF_FF), OFF)
    fpos_on = st_on.twists.index(st_on.get("fuel_limit_with_charging_stations"))
    fpos_off = st_off.twists.index(st_off.get("fuel_limit_with_charging_stations"))
    cells = sorted(component(GRID, CFG.start))[::13]
    for cell in cells:
        for mask in (0, 1, 3, 7):
            for fuel in (5, 20, 60, 120, 160):
                e_on = [None] * 3; e_on[fpos_on] = fuel
                e_off = [None] * 2; e_off[fpos_off] = fuel
                assert d_on(cell, mask, tuple(e_on)) == d_off(cell, mask, tuple(e_off))


def test_reverse_dists_terrain_metric_ignores_surcharge():
    cells = component(GRID, CFG.start)
    t = CFG.stops[0]
    plain = reverse_dists(build_stack(OFF_FF), [t], cells)[t]
    on_terrain = reverse_dists(build_stack(ON_FF), [t], cells, metric="terrain")[t]
    on_travel = reverse_dists(build_stack(ON_FF), [t], cells)[t]
    assert on_terrain == plain
    assert any(on_travel[c] > plain[c] for c in plain)         # travel metric does see the surcharge


# ---------------- verification numbers ----------------
def test_tour_cost_on_vs_off_and_feasibility_with_fuel():
    off_ff, on_ff = solve_tour(OFF_FF), solve_tour(ON_FF)
    assert off_ff["cost"] == 323 and on_ff["cost"] == 407      # default fragile stop (21,24), x2
    off, on = solve_tour(OFF), solve_tour(ON)
    assert off["cost"] == 359 and on["found"] and on["cost"] == 418   # full delivery still feasible
    assert on["cost"] > off["cost"]


def test_delivery_order_can_change_fuel_free():
    off = solve_tour(OFF_FF)
    on3 = solve_tour(ON_FF.with_(fragile_multiplier=3))
    assert delivery_order(off["path"], list(CFG.stops)) == [(27, 23), (14, 24), (21, 24)]
    assert delivery_order(on3["path"], list(CFG.stops)) == [(14, 24), (21, 24), (27, 23)]


def test_delivery_order_can_change_with_fuel_when_first_stop_fragile():
    cfg = ON.with_(fragile_stop=(27, 23))
    off, on = solve_tour(OFF), solve_tour(cfg)
    assert on["found"]
    assert delivery_order(off["path"], list(CFG.stops))[0] != (27, 23)
    assert delivery_order(on["path"], list(CFG.stops))[0] == (27, 23)   # fragile parcel now delivered first


def test_default_parameters_do_not_change_the_order_only_the_cost():
    off, on = solve_tour(OFF_FF), solve_tour(ON_FF)
    assert delivery_order(off["path"], list(CFG.stops)) == delivery_order(on["path"], list(CFG.stops))
    assert on["cost"] - off["cost"] == 84


# ---------------- check_fragile_exposure ----------------
def _replay_cost(stack, path, stops):
    """Independent replay through TwistStack.moves with the delivered mask updated."""
    mask, total, ex = 0, 0, stack.initial_extras()
    for a, b in zip(path, path[1:]):
        c = next(c for n, c, _ in stack.moves(a, ex, mask) if n == b)
        total += c
        if b in stops:
            mask |= 1 << stops.index(b)
    return total


def test_exposure_matches_search_and_independent_replay():
    res = solve_tour(ON_FF)
    ex = check_fragile_exposure(res["path"], ON_FF)
    assert ex["route_cost"] == res["cost"] == _replay_cost(build_stack(ON_FF), res["path"], list(CFG.stops))
    plain = sum(int(C.cost_of(int(GRID[c]))) for c in res["path"][1:])
    assert ex["route_cost"] - ex["damage_cost"] == plain
    assert ex["damage_cost"] == 84 and ex["delivered"] and ex["delivered_at_step"] == ex["cells_carrying"]
    assert ex["rough_cells"] > 0


def test_exposure_stops_counting_after_delivery():
    res = solve_tour(ON_FF)
    path = res["path"]
    step = path.index(CFG.fragile_stop)                         # first arrival at the fragile stop
    ex_all = check_fragile_exposure(path, ON_FF)
    ex_cut = check_fragile_exposure(path[:step + 1], ON_FF)
    assert ex_cut["damage_cost"] == ex_all["damage_cost"]       # nothing after delivery is charged
    assert ex_cut["delivered_at_step"] == step


def test_exposure_not_carrying_when_starting_at_the_fragile_stop():
    a, b = rough_cell_with_free_neighbour()
    cfg = ON_FF.with_(stops=((a[0], a[1]), *CFG.stops[:2]), fragile_stop=a)
    ex = check_fragile_exposure([a, b], cfg)
    assert ex["damage_cost"] == 0 and ex["rough_cells"] == 0 and ex["delivered"]


def test_exposure_partial_route_and_errors():
    a, b = rough_cell_with_free_neighbour()
    ex = check_fragile_exposure([a, b], ON_FF)
    assert ex["rough_cells"] == 1 and ex["damage_cost"] == C.cost_of(int(GRID[b])) and not ex["delivered"]
    with pytest.raises(ValueError):
        check_fragile_exposure([a, (a[0] + 5, a[1])], ON_FF)    # not adjacent
    with pytest.raises(ValueError):
        check_fragile_exposure([], ON_FF)
    blocked = next((n for c in [(r, k) for r in range(34) for k in range(34)] if GRID[c] >= 0
                    for n in [(c[0], c[1] + 1)] if n[1] < 34 and GRID[n] == -1), None)
    with pytest.raises(ValueError):
        check_fragile_exposure([(blocked[0], blocked[1] - 1), blocked], ON_FF)

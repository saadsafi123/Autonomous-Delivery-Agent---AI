import itertools
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src import config as C
from src.heuristics import OwnHeuristic, baseline_farthest, baseline_nearest, mst_weight
from src.search.astar import astar
from src.search.problem import DeliveryProblem
from src.search.state_graph import check_heuristic, cross_check_ucs, exact_cost_to_go, explore
from src.search.ucs import ucs
from src.twists.base import TwistStack
from src.twists.fuel import FuelTwist
from src.twists.graph import component
from src.twists.one_way import OneWayTwist, generate_one_way
from src.twists.third import FragileTwist

INF = float("inf")


def tiny(grid, start, stops, twists=(), ret=False):
    stack = TwistStack(np.array(grid, dtype=np.int8), list(twists))
    return DeliveryProblem(stack, start, stops, ret, label="tiny")


ROW7 = [[0] * 7]          # start (0,0); A=(0,2); B=(0,6); every move costs 5


# ------------------------------------------------------------------ components, hand-computed
def test_distance_tables_and_precompute_time():
    p = tiny(ROW7, (0, 0), [(0, 2), (0, 6)])
    h = OwnHeuristic(p)
    assert h.d((0, 0), (0, 2)) == 10 and h.d((0, 2), (0, 6)) == 20 and h.d((0, 6), (0, 0)) == 30
    assert h.precompute_seconds > 0 and h.table_entries > 0


def test_h_values_hand_computed():
    p = tiny(ROW7, (0, 0), [(0, 2), (0, 6)])
    h = OwnHeuristic(p)
    s0 = p.initial_state()
    assert h(s0) == 30                                    # nearest 10 + MST(A,B) 20 (= farthest 30 too)
    assert h(((0, 2), 1, None)) == 20                     # A delivered: only B left
    assert h(((0, 6), 3, None)) == 0                      # all delivered, no return


def test_return_to_depot_adds_the_way_home():
    p = tiny(ROW7, (0, 0), [(0, 2), (0, 6)], ret=True)
    h = OwnHeuristic(p)
    # nearest 10 + MST over {A, B, depot} (D-A 10 + A-B 20 = 30) = 40; farthest max(10, 30, 0) = 30
    assert h(p.initial_state()) == 40
    assert h(((0, 6), 3, None)) == 30                     # everything delivered: exact distance home
    assert h(((0, 2), 3, None)) == 10
    assert ucs(p).cost == 60 and h(p.initial_state()) <= 60


def test_component_switches():
    p = tiny(ROW7, (0, 0), [(0, 2), (0, 6)])
    s0 = p.initial_state()
    assert OwnHeuristic(p, mst=False, farthest=False)(s0) == 10          # nearest only
    assert OwnHeuristic(p, nearest=False, farthest=False)(s0) == 20      # MST only
    assert OwnHeuristic(p, nearest=False, mst=False)(s0) == 30           # farthest only
    assert OwnHeuristic(p, nearest=False, mst=False, farthest=False)(s0) == 0
    assert OwnHeuristic(p, mst=False)(s0) == 30                          # max(nearest 10, farthest 30)
    assert OwnHeuristic(p).name() == "own(nearest+mst+farthest)"
    assert OwnHeuristic(p, refuel=True).name().endswith("refuel)")


def test_mst_matches_brute_force_and_edge_cases():
    rng = np.random.default_rng(7)
    for _ in range(25):
        n = int(rng.integers(2, 6))
        w = {}
        for a, b in itertools.combinations(range(n), 2):
            w[(a, b)] = w[(b, a)] = int(rng.integers(1, 30))
        best = min(sum(w[e] for e in edges)
                   for edges in itertools.combinations(list(itertools.combinations(range(n), 2)), n - 1)
                   if len({v for e in edges for v in e}) == n and _is_tree(n, edges))
        assert mst_weight(range(n), lambda a, b: w[(a, b)]) == best
    assert mst_weight([], lambda a, b: 1) == 0 and mst_weight(["x"], lambda a, b: 1) == 0
    assert mst_weight([1, 2], lambda a, b: INF) == INF


def _is_tree(n, edges):
    parent = list(range(n))

    def find(x):
        while parent[x] != x:
            x = parent[x]
        return x
    for a, b in edges:
        ra, rb = find(a), find(b)
        if ra == rb:
            return False
        parent[ra] = rb
    return True


def test_symmetrisation_uses_the_cheaper_direction():
    # one-way row 0 (no leftward moves): going right is cheap, coming back must detour through row 1
    grid = [[0] * 4, [0] * 4]
    forbidden = {((0, c + 1), (0, c)) for c in range(3)}
    p = tiny(grid, (0, 0), [(0, 1), (0, 3)], [OneWayTwist(forbidden)])
    h = OwnHeuristic(p)
    a, b = (0, 1), (0, 3)
    assert h.d(a, b) == 10 and h.d(b, a) > h.d(a, b)
    assert h._sym(a, b) == h._sym(b, a) == 10


def test_refuel_term_unit():
    row = [[0] * 9]
    p = tiny(row, (0, 0), [(0, 8)], [FuelTwist(100, {(0, 0)})])
    plain, refuel = OwnHeuristic(p), OwnHeuristic(p, refuel=True)
    low = ((0, 6), 0, 5)          # 5 fuel left, the stop is 10 away: cannot reach it without a refuel
    assert plain(low) == 10
    assert refuel(low) == 30 + 40            # to the depot station (30), then depot -> stop (40)
    enough = ((0, 6), 0, 10)                 # fuel covers the nearest leg: the term does not fire
    assert refuel(enough) == plain(enough) == 10
    assert refuel(((0, 6), 0, None)) == 10   # fuel twist off: never fires
    assert refuel.refuel_triggers == 1
    # the refuel-aware bound never drops below the plain one
    for pos in range(9):
        for fuel in (0, 5, 20, 99):
            assert refuel(((0, pos), 0, fuel)) >= plain(((0, pos), 0, fuel))


# ------------------------------------------------------------------ baselines
def test_baselines_values():
    p = tiny(ROW7, (0, 0), [(0, 2), (0, 6)])
    b1, b2 = baseline_nearest(p), baseline_farthest(p)
    assert b1(p.initial_state()) == 5 * 2 and b2(p.initial_state()) == 5 * 6
    assert baseline_nearest(tiny(ROW7, (0, 0), [(0, 2)], ret=True))(((0, 2), 1, None)) == 10


# ------------------------------------------------------------------ exhaustive checks on the real instance
@pytest.fixture(scope="module")
def real():
    p = DeliveryProblem.from_config()
    g = explore(p)
    return p, g, exact_cost_to_go(g)


@pytest.mark.slow
def test_state_graph_size_matches_twist_verification(real):
    _, g, hstar = real
    assert len(g.states) == 239_919                       # same count as the Part A flood
    assert hstar[0] == 418                                # backward Dijkstra agrees with UCS/A*


def provably_consistent(flags):
    """Consistency is proved (docs/oel/part_b_heuristic_proof.md) when the nearest-leg term is present, or when the MST
    term is absent. MST without the nearest leg is only admissible."""
    return flags.get("nearest", True) or not flags.get("mst", True)


CONSISTENT = [{}, {"refuel": True}, {"farthest": False}, {"mst": False}, {"mst": False, "farthest": False},
              {"nearest": False, "mst": False}]


@pytest.mark.parametrize("flags", CONSISTENT)
def test_own_heuristic_admissible_and_consistent_on_every_state_and_edge(real, flags):
    p, g, hstar = real
    assert provably_consistent(flags)
    rep = check_heuristic(g, OwnHeuristic(p, **flags), hstar)
    assert rep["admissibility_violations"] == 0, rep
    assert rep["consistency_violations"] == 0, rep          # also reports the largest violation if any
    assert rep["h_start"] <= 418


@pytest.mark.parametrize("flags,violations,largest", [({"nearest": False}, 365, 39),
                                                      ({"nearest": False, "farthest": False}, 1257, 125)])
def test_mst_without_nearest_leg_is_admissible_but_inconsistent(real, flags, violations, largest):
    """Honest finding from the ablation: dropping the nearest-leg term keeps h admissible but breaks
    consistency. A* still returns the optimum because ours re-opens a state when a cheaper path appears."""
    p, g, hstar = real
    assert not provably_consistent(flags)
    h = OwnHeuristic(p, **flags)
    rep = check_heuristic(g, h, hstar)
    assert rep["admissibility_violations"] == 0
    assert rep["consistency_violations"] == violations
    assert rep["max_consistency_violation"] == largest
    assert astar(p, h).cost == 418


def test_baselines_admissible_on_every_state(real):
    p, g, hstar = real
    for h in (baseline_nearest(p), baseline_farthest(p)):
        assert check_heuristic(g, h, hstar)["admissibility_violations"] == 0


def test_start_value_versus_true_optimum(real):
    p, g, hstar = real
    h = OwnHeuristic(p)
    assert h(p.initial_state()) == 304 < hstar[0] == 418    # a tight-ish lower bound (73%)
    assert OwnHeuristic(p, refuel=True)(p.initial_state()) == 304


def test_own_dominates_both_baselines_pointwise(real):
    p, g, _ = real
    own, b1, b2 = OwnHeuristic(p), baseline_nearest(p), baseline_farthest(p)
    for s in g.states[::37]:
        assert own(s) >= b1(s) and own(s) >= b2(s)


@pytest.mark.slow
def test_exact_cost_to_go_sample_of_200_states_against_forward_ucs(real):
    """200 reachable states over several delivered sets, fuel levels and station neighbourhoods:
    a FORWARD ucs from each gives the exact cost-to-go; h must not exceed it."""
    p, g, hstar = real
    h = OwnHeuristic(p)
    stations = p.stack.get("fuel_limit_with_charging_stations").stations
    rng = C.derived_rng("test:200states")
    # for every delivered set (not the full one) take the 150 states closest to finishing, then sample from them
    by_mask = {m: sorted((i for i, st in enumerate(g.states) if st[1] == m and 0 < hstar[i] < INF),
                         key=lambda i: hstar[i])[:150] for m in range(0, 7)}
    near = [i for i, s in enumerate(g.states) if 0 < hstar[i] <= 160 and
            any(abs(s[0][0] - a) + abs(s[0][1] - b) <= 2 for a, b in stations)]
    low = [i for i, s in enumerate(g.states) if 0 < hstar[i] <= 160 and s[2] is not None and s[2] < 25]
    pick = []
    for m in range(0, 7):
        n = 6 if m == 0 else 20
        pick += [by_mask[m][int(j)] for j in rng.choice(len(by_mask[m]), min(n, len(by_mask[m])), replace=False)]
    pick += [near[int(j)] for j in rng.choice(len(near), 40, replace=False)]
    pick += [low[int(j)] for j in rng.choice(len(low), 40, replace=False)]
    pick = sorted(set(pick))
    assert len(pick) >= 200
    assert len({g.states[i][1] for i in pick}) >= 6                          # many delivered sets
    assert len({g.states[i][2] for i in pick}) >= 30                         # many fuel levels
    assert any(g.states[i][0] in stations for i in pick) or len(near) > 0
    assert cross_check_ucs(p, g, hstar, pick) == []                          # backward table == forward UCS
    for i in pick:
        assert h(g.states[i]) <= hstar[i] + 1e-9


# ------------------------------------------------------------------ return to depot, exhaustively
def test_return_to_depot_admissible_and_consistent_without_fuel():
    cfg = C.DEFAULT.with_(fuel_limit=False, return_to_depot=True)
    p = DeliveryProblem.from_config(cfg)
    g = explore(p)
    hstar = exact_cost_to_go(g)
    for flags in ({}, {"mst": False}, {"nearest": False}, {"farthest": False}, {"refuel": True}):
        rep = check_heuristic(g, OwnHeuristic(p, **flags), hstar)
        assert rep["admissibility_violations"] == 0, (flags, rep)
        if provably_consistent(flags):
            assert rep["consistency_violations"] == 0, (flags, rep)
    assert ucs(p).cost == hstar[0] and OwnHeuristic(p)(p.initial_state()) <= hstar[0]


@pytest.mark.slow
def test_return_to_depot_with_fuel_stations():
    cfg = C.DEFAULT.with_(return_to_depot=True)
    p = DeliveryProblem.from_config(cfg)
    g = explore(p)
    hstar = exact_cost_to_go(g)
    for flags in ({}, {"refuel": True}):
        rep = check_heuristic(g, OwnHeuristic(p, **flags), hstar)
        assert rep["admissibility_violations"] == 0 and rep["consistency_violations"] == 0, (flags, rep)


# ------------------------------------------------------------------ fuzz: random small instances
def random_problem(i):
    rng = C.derived_rng(f"fuzz:{i}")
    n = 6
    grid = rng.choice(4, size=(n, n), p=[0.4, 0.3, 0.2, 0.1]).astype(np.int8)
    grid[rng.random((n, n)) < 0.15] = -1
    free = [tuple(map(int, c)) for c in np.argwhere(grid >= 0)]
    start = free[int(rng.integers(len(free)))]
    comp = sorted(component(grid, start))
    picks = [comp[int(j)] for j in rng.choice(len(comp), 6, replace=False)]
    stops = [c for c in picks if c != start][:3]
    forbidden, _ = generate_one_way(grid, start, 0.3, f"fuzz-one-way:{i}")
    frag = FragileTwist(grid, stops[0], 0, 2, {2, 3})
    stations = {start, picks[4], picks[5]}
    fuel = FuelTwist(int(rng.integers(45, 90)), stations)
    stack = TwistStack(grid, [OneWayTwist(forbidden), frag, fuel])
    return DeliveryProblem(stack, start, stops, bool(i % 2), label=f"fuzz {i}")


@pytest.mark.parametrize("i", range(10))
def test_fuzz_random_instances_every_variant_admissible_and_consistent(i):
    p = random_problem(i)
    g = explore(p)
    hstar = exact_cost_to_go(g)
    for flags in ({}, {"refuel": True}, {"mst": False}, {"nearest": False}, {"farthest": False},
                  {"mst": False, "farthest": False}, {"nearest": False, "mst": False}):
        rep = check_heuristic(g, OwnHeuristic(p, **flags), hstar)
        assert rep["admissibility_violations"] == 0, (i, flags, rep["max_admissibility_violation"])
        if provably_consistent(flags):
            assert rep["consistency_violations"] == 0, (i, flags, rep["max_consistency_violation"])


def test_fuzz_instances_are_not_trivial():
    """Make sure the fuzz exercises the refuel term and real completions, not just empty graphs."""
    triggered = solvable = 0
    for i in range(10):
        p = random_problem(i)
        h = OwnHeuristic(p, refuel=True)
        g = explore(p)
        solvable += exact_cost_to_go(g)[0] < INF
        for s in g.states:
            h(s)
        triggered += h.refuel_triggers > 0
    assert solvable >= 5 and triggered >= 5


# ------------------------------------------------------------------ A* comparison on the real instance
@pytest.fixture(scope="module")
def runs(real):
    p, _, _ = real
    return {"own": astar(p, OwnHeuristic(p)), "own+refuel": astar(p, OwnHeuristic(p, refuel=True)),
            "b1": astar(p, baseline_nearest(p)), "b2": astar(p, baseline_farthest(p)), "ucs": ucs(p)}


@pytest.mark.slow
def test_every_heuristic_returns_the_optimum_418(runs):
    for name, r in runs.items():
        assert r.solved and r.cost == 418, name


def test_own_heuristic_expands_far_fewer_nodes(runs):
    assert runs["own"].expanded == 4_355
    assert runs["own"].expanded < runs["b2"].expanded < runs["b1"].expanded
    assert runs["own"].expanded < runs["ucs"].expanded / 5
    assert runs["own+refuel"].expanded < runs["own"].expanded    # refuel term helps (3,064)


def test_precompute_time_is_separate_from_search_time(real):
    p, _, _ = real
    h = OwnHeuristic(p)
    r = astar(p, h)
    assert h.precompute_seconds > 0 and r.runtime > 0
    assert h.calls > 0


# ------------------------------------------------------------------ weighted A*
def test_weighted_astar_never_beats_optimal_and_w1_equals_astar(real):
    p, _, _ = real
    h = OwnHeuristic(p)
    assert astar(p, h, weight=1.0).cost == 418
    for w in (1.5, 2, 3, 5):
        r = astar(p, h, weight=w)
        assert r.solved and r.cost >= 418
        assert r.expanded < 4_355                                      # faster than optimal A*
    # honest: at the defaults none of these weights actually loses optimality
    assert all(astar(p, h, weight=w).cost == 418 for w in (1.5, 2, 3, 5))


@pytest.mark.slow
def test_weighted_astar_real_case_returns_a_worse_plan():
    """Not constructed: the fragile parcel is the first stop (27,23), a valid instance variant."""
    cfg = C.DEFAULT.with_(fragile_stop=(27, 23))
    p = DeliveryProblem.from_config(cfg)
    h = OwnHeuristic(p)
    opt, fast = astar(p, h), astar(p, h, weight=1.5)
    assert opt.cost == ucs(p).cost == 413
    assert fast.cost == 462 > opt.cost                                  # +11.9%
    assert fast.expanded < opt.expanded                                 # 1,321 vs 3,852
    assert p.replay(fast.path)[0] == fast.cost                          # the plan is legal, just worse

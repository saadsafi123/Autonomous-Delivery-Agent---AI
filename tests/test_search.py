import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src import config as C
from src.search.astar import astar
from src.search.bfs import bfs
from src.search.common import measure
from src.search.dfs_dls import dls
from src.search.greedy import greedy
from src.search.ids import ids
from src.search.placeholder import manhattan_min_cost
from src.search.problem import DeliveryProblem, reduced_config, reduced_problem
from src.search.ucs import ucs
from src.twists.base import TwistStack
from src.twists.build import build_stack
from src.twists.fuel import FuelTwist
from src.twists.graph import free_neighbours
from src.twists.one_way import OneWayTwist
from src.twists.third import FragileTwist, check_fragile_exposure

# terrain codes: 0 road (5), 1 grass (7), 2 mud (8), 3 ford (9)  [our instance's table]


def tiny(grid, start, stops, twists=(), ret=False):
    stack = TwistStack(np.array(grid, dtype=np.int8), list(twists))
    return DeliveryProblem(stack, start, stops, ret, label="tiny")


def all_algos(p):
    h = manhattan_min_cost(p)
    return {"BFS": bfs(p), "UCS": ucs(p), "A*": astar(p, h), "Greedy": greedy(p, h)}


# --------------------------- hand-made grids with known answers ---------------------------
# Row 0: S F F F G   (F = ford 9)     Row 1: all road
# direct route along row 0: 4 moves, 9+9+9+5 = 32.   detour via row 1: 6 moves, 5*6 = 30.
TRAP = [[0, 3, 3, 3, 0], [0, 0, 0, 0, 0]]


def test_bfs_fewest_moves_is_not_cost_optimal():
    p = tiny(TRAP, (0, 0), [(0, 4)])
    b, u = bfs(p), ucs(p)
    assert (b.moves, b.cost) == (4, 32)            # fewest moves, but expensive
    assert (u.moves, u.cost) == (6, 30)            # cheapest has MORE moves
    assert b.cost > u.cost and b.moves < u.moves


def test_greedy_is_not_optimal():
    p = tiny(TRAP, (0, 0), [(0, 4)])
    g = greedy(p, manhattan_min_cost(p))
    assert g.solved and g.cost == 32 > ucs(p).cost == 30


def test_ucs_and_astar_agree_with_admissible_placeholder():
    p = tiny(TRAP, (0, 0), [(0, 4)])
    assert ucs(p).cost == astar(p, manhattan_min_cost(p)).cost == 30


def test_two_stops_open_grid_known_answer():
    p = tiny([[0] * 3] * 3, (0, 0), [(0, 2), (2, 0)])
    for name, r in all_algos(p).items():
        assert r.solved, name
    assert ucs(p).cost == 30 and ucs(p).moves == 6      # (0,0)->(0,2)->(2,0): 2 + 4 moves of cost 5
    assert bfs(p).moves == 6 and astar(p, manhattan_min_cost(p)).cost == 30
    assert ids(p).moves == 6 and ids(p).cost == 30


def test_return_to_depot_adds_the_way_home():
    p = tiny([[0] * 3] * 3, (0, 0), [(0, 2), (2, 0)], ret=True)
    r = ucs(p)
    assert r.cost == 40 and r.path[-1] == (0, 0)        # 6 moves + 2 back, all cost 5
    assert astar(p, manhattan_min_cost(p)).cost == 40


def test_start_on_a_stop_and_trivial_goal():
    p = tiny([[0, 0]], (0, 0), [(0, 0)])
    for r in (bfs(p), ucs(p), ids(p), dls(p, 3)):
        assert r.solved and r.cost == 0 and r.moves == 0 and r.path == [(0, 0)]


def test_one_way_forces_a_longer_route():
    grid = [[0, 0, 0], [0, 0, 0]]
    free = tiny(grid, (0, 0), [(0, 2)])
    assert ucs(free).cost == 10
    ow = OneWayTwist({((0, 1), (0, 2))})                # may not step (0,1) -> (0,2)
    p = tiny(grid, (0, 0), [(0, 2)], [ow])
    r = ucs(p)
    assert r.cost == 20 and r.moves == 4                # must go round via row 1
    assert all(x.cost == 20 for x in (astar(p, manhattan_min_cost(p)), ids(p)))


def test_fuel_needs_the_station_and_no_solution_without_it():
    row = [[0] * 6]
    with_station = tiny(row, (0, 0), [(0, 5)], [FuelTwist(20, {(0, 0), (0, 2)})])
    r = ucs(with_station)
    assert r.solved and r.cost == 25                    # 5 moves x 5; refuel at (0,2)
    no_station = tiny(row, (0, 0), [(0, 5)], [FuelTwist(20, {(0, 0)})])
    for algo in (ucs, bfs):
        out = algo(no_station)
        assert out.status == "no_solution", algo.__name__   # 4 moves is all one tank allows
    assert astar(no_station, manhattan_min_cost(no_station)).status == "no_solution"


def test_fragile_surcharge_stops_after_the_fragile_stop_is_delivered():
    grid = [[0, 0, 2, 0]]                               # A=(0,1) fragile, mud at (0,2), B=(0,3)
    frag = FragileTwist(np.array(grid, dtype=np.int8), (0, 1), 0, 3, {2})
    p = tiny(grid, (0, 0), [(0, 1), (0, 3)], [frag])
    r = ucs(p)
    assert r.path == [(0, 0), (0, 1), (0, 2), (0, 3)]
    assert r.cost == 5 + 8 + 5                          # 3 moves; mud costs 8, NOT 24: A was already delivered
    # same grid, but the fragile parcel is the LAST stop: the mud is crossed while carrying it
    frag_last = FragileTwist(np.array(grid, dtype=np.int8), (0, 3), 1, 3, {2})
    q = tiny(grid, (0, 0), [(0, 1), (0, 3)], [frag_last])
    assert ucs(q).cost == 5 + 24 + 5                    # mud crossed while carrying the fragile parcel


def test_fragile_changes_the_cheapest_route():
    grid = [[0, 2, 0], [0, 0, 0]]
    plain = tiny(grid, (0, 0), [(0, 2)])
    assert ucs(plain).cost == 13 and ucs(plain).moves == 2          # mud 8 + road 5
    frag = FragileTwist(np.array(grid, dtype=np.int8), (0, 2), 0, 3, {2})
    p = tiny(grid, (0, 0), [(0, 2)], [frag])
    r = ucs(p)
    assert r.cost == 20 and r.moves == 4                            # mud now 24: detour via row 1 (4 x 5)
    assert astar(p, manhattan_min_cost(p)).cost == 20


# --------------------------- DLS / IDS behaviour ---------------------------
def test_dls_cutoff_and_depth_limit():
    p = tiny([[0] * 6], (0, 0), [(0, 5)])
    assert dls(p, 4).status == "cutoff"
    r = dls(p, 5)
    assert r.solved and r.moves == 5


def test_dls_finds_a_path_that_need_not_be_best():
    p = tiny(TRAP, (0, 0), [(0, 4)])
    r = dls(p, 12)
    assert r.solved and r.moves <= 12 and r.cost >= 30


def test_ids_returns_fewest_moves_and_matches_bfs_moves():
    p = tiny(TRAP, (0, 0), [(0, 4)])
    r = ids(p)
    assert r.solved and r.moves == bfs(p).moves == 4 and r.extra["depth"] == 4
    assert [lim for lim, _ in r.extra["iterations"]] == [0, 1, 2, 3, 4]


def test_ids_path_check_never_repeats_a_state_on_its_path():
    p = tiny([[0] * 4] * 4, (0, 0), [(3, 3)])
    r = ids(p)
    assert r.solved and len(set(r.path)) == len(r.path)


def test_dls_path_check_avoids_loops_on_the_current_path():
    p = tiny([[0] * 3] * 3, (0, 0), [(2, 2)])
    with_check = dls(p, 6, path_check=True)
    without = dls(p, 6, path_check=False)
    assert with_check.solved and len(set(with_check.path)) == len(with_check.path)
    assert without.solved and len(set(without.path)) < len(without.path)   # wandered back onto itself
    # on an exhaustive search (goal behind a wall) the check also saves work
    wall = tiny([[0, 0, -1, 0]] * 3, (0, 0), [(0, 3)])
    a, b = dls(wall, 7, path_check=True), dls(wall, 7, path_check=False)
    # with the check the 6 reachable cells are exhausted (longest simple path is 5 moves < 7), so DLS can
    # PROVE there is no solution; without it, loops run into the depth limit and it can only say "cutoff"
    assert a.status == "no_solution" and b.status == "cutoff" and b.expanded > a.expanded


def test_ids_exhausts_and_reports_max_depth():
    p = tiny([[0, -1, 0]], (0, 0), [(0, 2)])           # goal walled off
    assert ids(p, max_depth=5).status in ("no_solution", "max_depth")
    assert ucs(p).status == "no_solution" and bfs(p).status == "no_solution"


# --------------------------- caps ---------------------------
def test_node_cap_and_time_cap():
    big = tiny([[0] * 40] * 40, (0, 0), [(39, 39), (0, 39)])
    r = ucs(big, max_nodes=50)
    assert r.status == "cap_nodes" and r.expanded == 50 and r.hit_cap
    r = bfs(big, max_seconds=0.0)
    assert r.status == "cap_time"
    for algo, args in ((ids, ()), (greedy, (manhattan_min_cost(big),)), (astar, (manhattan_min_cost(big),))):
        assert algo(big, *args, max_nodes=10).status == "cap_nodes"
    assert dls(big, 60, max_nodes=10).status == "cap_nodes"


def test_peak_memory_measured():
    p = tiny([[0] * 6] * 6, (0, 0), [(5, 5)])
    r = measure(ucs, p)
    assert r.solved and r.peak_memory_kb > 0 and r.runtime >= 0


# --------------------------- determinism ---------------------------
def test_every_algorithm_is_deterministic():
    p = tiny(TRAP, (0, 0), [(0, 4)])
    h = manhattan_min_cost(p)
    runs = {"BFS": lambda: bfs(p), "UCS": lambda: ucs(p), "A*": lambda: astar(p, h),
            "Greedy": lambda: greedy(p, h), "IDS": lambda: ids(p), "DLS": lambda: dls(p, 7)}
    for name, run in runs.items():
        a, b = run(), run()
        assert (a.path, a.cost, a.expanded, a.generated, a.peak_stored) == \
               (b.path, b.cost, b.expanded, b.generated, b.peak_stored), name


# --------------------------- IDS memory is O(depth) ---------------------------
def test_ids_peak_stored_is_linear_in_depth_while_bfs_grows():
    peaks = []
    for k in (4, 8, 12):
        q = reduced_problem(n_moves=k)
        r = ids(q)
        assert r.solved and r.moves == k
        peaks.append((k, r.peak_stored, bfs(q).peak_stored))
    for k, ids_stored, _ in peaks:
        assert ids_stored <= 4 * (k + 1)                 # at most (branching 4) x (depth + 1) records
    assert peaks[-1][2] > peaks[-1][1]                   # BFS keeps more than IDS


# --------------------------- the real instance ---------------------------
@pytest.fixture(scope="module")
def full():
    p = DeliveryProblem.from_config()
    h = manhattan_min_cost(p)
    return p, h, {"UCS": ucs(p), "A*": astar(p, h), "Greedy": greedy(p, h), "BFS": bfs(p)}


@pytest.mark.slow
def test_real_instance_ucs_and_astar_match_verify(full):
    from src.twists.verify import solve_tour
    p, h, res = full
    verify = solve_tour(C.DEFAULT)
    assert res["UCS"].cost == res["A*"].cost == verify["cost"] == 418
    assert res["UCS"].expanded == verify["expanded"]       # same algorithm, same node count
    assert res["A*"].expanded < res["UCS"].expanded        # the heuristic helps


def test_real_instance_bfs_and_greedy_report_both_cost_and_moves(full):
    _, _, res = full
    assert res["BFS"].solved and res["BFS"].cost >= 418
    assert res["BFS"].moves <= res["UCS"].moves            # BFS minimises moves, not cost
    assert res["Greedy"].solved and res["Greedy"].cost >= 418


def test_real_instance_paths_replay_to_their_stated_cost(full):
    p, _, res = full
    for name, r in res.items():
        cost, final = p.replay(r.path)
        assert cost == r.cost, name
        assert p.is_goal(final), name


def test_real_instance_replay_independent_check_fuel_and_fragile(full):
    """Re-derive the cost by hand from the path: terrain + fragile damage; fuel never below zero."""
    p, _, res = full
    r = res["UCS"]
    stations = p.stack.get("fuel_limit_with_charging_stations").stations
    fuel, terrain = C.DEFAULT.fuel_capacity, 0
    for a, b in zip(r.path, r.path[1:]):
        assert b in free_neighbours(C.INSTANCE.grid, a)
        c = p.stack.terrain_cost(b)
        assert fuel >= c
        fuel = C.DEFAULT.fuel_capacity if b in stations else fuel - c
        terrain += c
    assert terrain + check_fragile_exposure(r.path, C.DEFAULT)["damage_cost"] == r.cost


def test_real_instance_search_is_deterministic(full):
    p, h, res = full
    again = astar(p, h)
    assert (again.path, again.cost, again.expanded) == (res["A*"].path, res["A*"].cost, res["A*"].expanded)


def test_real_instance_dls_and_ids_do_not_finish_within_a_small_cap():
    p = DeliveryProblem.from_config()
    assert ids(p, max_nodes=20_000).status == "cap_nodes"
    assert dls(p, 54, max_nodes=20_000).status == "cap_nodes"


def test_placeholder_heuristic_admissible_and_consistent_on_real_instance(full):
    p, h, res = full
    assert h(p.initial_state()) <= res["UCS"].cost
    # consistency: h(s) <= cost(s, s') + h(s') on a sample of real transitions
    frontier, seen, checked = [p.initial_state()], set(), 0
    while frontier and checked < 4000:
        s = frontier.pop(0)
        if s in seen:
            continue
        seen.add(s)
        for t, c in p.successors(s):
            assert h(s) <= c + h(t)
            checked += 1
            frontier.append(t)


# --------------------------- reduced problems ---------------------------
def test_reduced_config_is_deterministic_and_the_right_distance():
    a, b = reduced_config(n_moves=8), reduced_config(n_moves=8)
    assert a == b and len(a.stops) == 1 and a.fuel_limit is False and a.fragile_stop == a.stops[0]
    assert reduced_config(n_moves=8).start != reduced_config(n_moves=10).start
    q = reduced_problem(n_moves=8)
    assert bfs(q).moves >= 8 and ids(q).moves == 8        # fewest legal moves is exactly the ring distance


def test_reduced_one_way_streets_are_the_same_as_the_full_problem():
    full_ow = build_stack(C.DEFAULT).get("one_way_streets").forbidden
    assert build_stack(reduced_config(n_moves=8)).get("one_way_streets").forbidden == full_ow


def test_reduced_problem_all_algorithms_solve_and_costs_agree():
    q = reduced_problem(n_moves=10)
    h = manhattan_min_cost(q)
    res = {"UCS": ucs(q), "A*": astar(q, h), "BFS": bfs(q), "IDS": ids(q), "Greedy": greedy(q, h),
           "DLS": dls(q, 10)}
    assert all(r.solved for r in res.values())
    assert res["UCS"].cost == res["A*"].cost
    assert min(r.cost for r in res.values()) == res["UCS"].cost
    for r in res.values():
        assert q.replay(r.path)[0] == r.cost

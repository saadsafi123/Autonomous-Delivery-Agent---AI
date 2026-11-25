import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src import config as C
from src.heuristics import OwnHeuristic, baseline_farthest
from src.search import stage3 as S
from src.search.astar import astar
from src.search.bfs import bfs
from src.search.dfs_dls import dls
from src.search.greedy import greedy
from src.search.ids import ids
from src.search.problem import DeliveryProblem, reduced_config, reduced_problem, _bfs_moves
from src.search.ucs import ucs
from src.twists.base import TwistStack
from src.twists.build import build_stack


# ------------------------------------------------------------------ memory budget hooks
def test_every_algorithm_reports_memory_limit():
    q = reduced_problem(n_moves=12)
    h = OwnHeuristic(q)
    assert ucs(q, max_stored=10).status == "memory_limit"
    assert bfs(q, max_stored=10).status == "memory_limit"
    assert astar(q, h, max_stored=5).status == "memory_limit"
    assert greedy(q, h, max_stored=5).status == "memory_limit"
    assert dls(q, 12, max_stored=2).status == "memory_limit"
    assert ids(q, max_stored=2).status == "memory_limit"
    assert ucs(q, max_stored=10).solved is False
    assert ucs(q, max_stored=10_000).solved


def test_budget_formula():
    assert S.memory_budget(10) == 44 and S.memory_budget(0) == 4


@pytest.mark.parametrize("n_stops,k", [(1, 8), (1, 12), (1, 16), (2, 12), (2, 16)])
def test_ids_fits_the_budget_and_returns_the_fewest_moves(n_stops, k):
    q = reduced_problem(n_moves=k, n_stops=n_stops)
    fewest = bfs(q).moves
    budget = S.memory_budget(fewest)
    r = ids(q, max_stored=budget)
    assert r.solved and r.moves == fewest                 # depth-optimal
    assert r.peak_stored <= budget
    assert q.replay(r.path)[0] == r.cost                  # legal path


def test_where_astar_and_friends_do_not_fit_while_ids_does():
    q = reduced_problem(n_moves=16, n_stops=2)            # fewest moves 16 -> budget 68
    budget = S.memory_budget(bfs(q).moves)
    far = baseline_farthest(q)
    assert ids(q, max_stored=budget).solved
    assert ucs(q, max_stored=budget).status == "memory_limit"
    assert bfs(q, max_stored=budget).status == "memory_limit"
    assert astar(q, far, max_stored=budget).status == "memory_limit"      # A* with the weak baseline


def test_astar_with_own_heuristic_fits_everywhere_we_tried_and_ids_pays_in_time():
    """Honest result: a strong heuristic keeps A* memory about as small as IDS; the price of IDS is time."""
    for n_stops, k in ((1, 20), (2, 20)):
        q = reduced_problem(n_moves=k, n_stops=n_stops)
        budget = S.memory_budget(bfs(q).moves)
        a = astar(q, OwnHeuristic(q), max_stored=budget)
        i = ids(q, max_stored=budget)
        assert a.solved and i.solved
        assert i.expanded > 100 * a.expanded              # IDS re-expands: orders of magnitude more work
        assert i.cost >= a.cost                           # IDS is depth-optimal, not cost-optimal


# ------------------------------------------------------------------ two-stop reduced problems
def test_two_stop_reduced_config():
    a = reduced_config(n_moves=8, n_stops=2)
    assert a == reduced_config(n_moves=8, n_stops=2)       # deterministic
    assert len(a.stops) == 2 and a.fragile_stop == a.stops[0] and a.fuel_limit is False
    stack = build_stack(a.with_(stops=(a.stops[0],)))
    assert _bfs_moves(stack, a.stops[0])[a.stops[1]] == 3   # second stop 3 moves beyond the first
    assert _bfs_moves(stack, a.stops[0], reverse=True)[a.start] == 8
    assert len(reduced_config(n_moves=8).stops) == 1
    with pytest.raises(ValueError):
        reduced_config(n_moves=8, n_stops=3)


def test_from_state_starts_the_search_elsewhere():
    q = reduced_problem(n_moves=8)
    r = ucs(q)
    mid = (r.path[3], 0, None)
    sub = q.from_state(mid)
    assert sub.initial_state() == mid and q.initial_state() != mid
    assert ucs(sub).cost < r.cost


# ------------------------------------------------------------------ experiment outputs
@pytest.fixture(scope="module")
def small():
    q = reduced_problem(n_moves=6, n_stops=2)
    checks, xinfo = S.heuristic_checks(q, n_cross=6)
    comp, ablation = S.heuristic_comparison(q)
    sc = [("tiny scenario", reduced_config(n_moves=6, n_stops=2))]
    weighted, skipped = S.weighted_experiment(weights=(1.5, 3), scenarios=sc)
    memory = S.memory_experiment(depths=(4, 8))
    return checks, xinfo, comp, ablation, weighted, skipped, memory


def test_small_checks_and_comparison_are_consistent(small):
    checks, xinfo, comp, ablation, weighted, _, _ = small
    assert (checks["admissibility_violations"] == 0).all() and (checks["consistency_violations"] == 0).all()
    assert xinfo["cross_check_disagreements"] == 0
    assert comp["cost"].nunique() == 1 and comp["status"].eq("solved").all()    # every heuristic is optimal
    assert (comp["precompute_s"] >= 0).all() and comp.loc[comp["heuristic"].str.startswith("own"), "precompute_s"].gt(0).all()
    assert len(ablation) == 8
    assert (weighted["cost"] >= weighted["optimal_cost"]).all()


def test_memory_table_columns_and_budget(small):
    memory = small[-1]
    assert set(memory["algorithm"]) == {"IDS", "A* (own h)", "A* (baseline 2)", "UCS", "BFS"}
    ids_rows = memory[memory["algorithm"] == "IDS"]
    assert (ids_rows["status_with_budget"] == "solved").all() and ids_rows["within_budget"].all()
    assert (memory["budget"] == memory["depth"].map(S.memory_budget)).all()


def test_stage3_tables_and_figures_carry_the_stamp(small, tmp_path, monkeypatch):
    import matplotlib.figure as mf
    texts, orig = [], mf.Figure.savefig

    def spy(self, *a, **k):
        texts.extend(t.get_text() for t in self.texts)
        return orig(self, *a, **k)

    monkeypatch.setattr(mf.Figure, "savefig", spy)
    checks, xinfo, comp, ablation, weighted, skipped, memory = small
    S.save_tables(checks, xinfo, comp, ablation, weighted, skipped, memory, tmp_path)
    S.save_figures(comp, weighted, memory, tmp_path)
    s = C.stamp()
    for name in ("stage3_comparison.md", "stage3_checks.csv", "stage3_heuristics.csv", "stage3_weighted.csv",
                 "stage3_memory.csv", "stage3_ablation_preview.csv"):
        assert s in (tmp_path / "tables" / name).read_text(encoding="utf8"), name
    assert texts.count(s) == 3
    for name in ("stage3_heuristics.png", "stage3_weighted.png", "stage3_memory.png"):
        assert (tmp_path / "figures" / name).stat().st_size > 5000


def test_scenario_list_is_deterministic_and_covers_the_variants():
    a, b = S.scenario_configs(), S.scenario_configs()
    assert [n for n, _ in a] == [n for n, _ in b] and [c for _, c in a] == [c for _, c in b]
    names = " ".join(n for n, _ in a)
    assert "(default)" in names and "fuel capacity 120" in names and "random stops seed 5" in names
    assert len(a) == 9 + 2 + 6

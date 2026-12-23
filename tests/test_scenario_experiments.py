"""Fast tests for Part E: scenarios, ablation variants, aggregation helpers, run_all CLI, viva overrides. No network, no long searches."""
import json
import subprocess
import sys

import pandas as pd
import pytest

from src import config as C

ROOT = C.ROOT


# ---------------------------------------------------------------- scenarios
def test_scenario_zero_is_the_assigned_instance():
    from experiments.scenarios import make_scenario
    s = make_scenario(0)
    assert s.cfg == C.DEFAULT and s.discarded == 0 and s.tag == "scn0"


def test_cached_scenarios_are_valid_and_varied():
    from experiments import scenarios as S
    cache = S._load_cache()
    if len(cache) < 29:
        pytest.skip("scenario cache not built yet (python -m experiments.scenarios 30)")
    recs = [cache[str(i)] for i in range(1, 30)]
    assert {len(r["stops"]) for r in recs} == {3, 4, 5}                       # 3 to 5 stops, all sizes occur
    assert len({tuple(r["start"]) for r in recs}) > 20                         # the depot varies
    assert all(tuple(r["fragile"]) in map(tuple, r["stops"]) for r in recs)    # the fragile stop is one of the stops
    comp = S.component(C.INSTANCE.grid, C.DEFAULT.start)
    for r in recs:                                                             # every cell reachable from the depot's area, all distinct
        cells = [tuple(r["start"])] + [tuple(x) for x in r["stops"]]
        assert len(set(cells)) == len(cells) and all(c in comp for c in cells)
    assert len({r["station_tag"] for r in recs}) == len(recs)                  # independent station draws


def test_scenario_candidates_are_deterministic():
    from experiments.scenarios import _candidate
    from src.twists.graph import component
    cells = sorted(component(C.INSTANCE.grid, C.DEFAULT.start))
    a = _candidate(7, C.derived_rng("scenario:7"), 0, cells)
    b = _candidate(7, C.derived_rng("scenario:7"), 0, cells)
    assert a == b and 3 <= len(a.stops) <= 5


def test_scenario_cache_round_trip():
    from experiments import scenarios as S
    cfg = C.DEFAULT.with_(start=(29, 15), stops=((27, 23), (14, 24), (21, 24), (5, 5)), fragile_stop=(5, 5), station_tag="x", station_attempt=3, station_attempts=1)
    s = S.Scenario(5, cfg, "scn5", 2, ["a", "b"])
    back = S._from_record(json.loads(json.dumps(S._record(s))))
    assert back.cfg == cfg and back.discarded == 2


def test_station_tag_changes_stations_but_default_is_unchanged():
    from src.twists.fuel import _pick_stations
    from src.twists.graph import component
    cells = component(C.INSTANCE.grid, C.DEFAULT.start)
    base = _pick_stations(C.DEFAULT, 0, cells)
    again = _pick_stations(C.DEFAULT.with_(station_tag=""), 0, cells)
    other = _pick_stations(C.DEFAULT.with_(station_tag="s1.0"), 0, cells)
    assert base == again and base != other


# ---------------------------------------------------------------- ablation variants
def test_every_ablation_variant_is_admissible_on_a_reduced_problem():
    """Exhaustive check on a small problem (the full-instance check is in the experiment itself)."""
    from experiments.ablation import VARIANTS
    from src.search.problem import reduced_problem
    from src.search.state_graph import check_heuristic, exact_cost_to_go, explore
    p = reduced_problem(n_moves=6, n_stops=2)
    g = explore(p)
    hstar = exact_cost_to_go(g)
    for name, make in VARIANTS.items():
        rep = check_heuristic(g, make(p), hstar)
        assert rep["admissibility_violations"] == 0, name


def test_manhattan_variant_is_weaker_or_equal_to_full():
    from experiments.ablation import VARIANTS
    from src.search.problem import reduced_problem
    from src.search.state_graph import explore
    p = reduced_problem(n_moves=6, n_stops=2)
    full, man = VARIANTS["full"](p), VARIANTS["manhattan tables"](p)
    assert all(man(s) <= full(s) + 1e-9 for s in explore(p).states)


def test_on_path_violation_counter_detects_an_overestimate():
    from experiments.ablation import on_path_violations, path_states
    from src.search.astar import astar
    from src.search.problem import reduced_problem
    from src.heuristics import OwnHeuristic
    p = reduced_problem(n_moves=6)
    h = OwnHeuristic(p)
    r = astar(p, h)
    assert on_path_violations(p, h, r.path, r.cost) == 0
    assert on_path_violations(p, lambda s: 10 ** 6, r.path, r.cost) > 0           # an absurd heuristic is flagged
    assert path_states(p, r.path)[-1][1] == r.cost


# ---------------------------------------------------------------- aggregation helpers
def test_fmt_ci_and_rate():
    from experiments.common import fmt_ci, fmt_rate
    assert fmt_ci([]) == "-"
    assert fmt_ci([5.0]) == "5.0"
    assert fmt_ci([1.0, 3.0]).startswith("2.0 ±")
    assert fmt_rate(0, 30).startswith("0/30 = 0% [0,")


def test_partb_aggregate_counts_dnf_and_worse_plans():
    from experiments.partb import ALGOS, aggregate
    rows = []
    for a in ALGOS:
        for sc in range(3):
            rows.append({"scenario": sc, "algorithm": a, "status": "solved" if not (a == "UCS" and sc == 2) else "cap_nodes",
                         "cost": 100.0 + (5 if (a.startswith("Weighted") and sc == 0) else 0), "expanded": 10 + sc, "runtime_s": 0.1, "peak_mem_kb": 5.0,
                         "gap_pct": 5.0 if (a.startswith("Weighted") and sc == 0) else 0.0})
    agg = aggregate(pd.DataFrame(rows)).set_index("algorithm")
    assert agg.loc["UCS", "DNF (cap)"] == 1 and agg.loc["UCS", "finished"] == 2
    assert agg.loc["Weighted A* w=1.5 (own h)", "worse_plans"] == 1


def test_partc_head_to_head_counts():
    from experiments.partc import head_to_head
    rows = []
    for sc, (g, n) in enumerate([("win", "loss"), ("draw", "draw"), ("loss", "win")]):
        rows.append({"scenario": sc, "agent": "game agent", "slip": 0.05, "stay": 0, "paired": g})
        rows.append({"scenario": sc, "agent": "naive follower", "slip": 0.05, "stay": 0, "paired": n})
    h = head_to_head(pd.DataFrame(rows)).iloc[0]
    assert (h["game agent better"], h["same outcome"], h["naive follower better"]) == (1, 1, 1)


def test_failure_summary_handles_missing_tables(tmp_path):
    from experiments.failure import rows_for
    assert rows_for(tmp_path) == [{"failure mode": "fuel stranding / standoff", "how often": "not available", "source table": "E_game_scenarios_games"}]


# ---------------------------------------------------------------- run_all and viva
def _run(*args, timeout=120):
    return subprocess.run([sys.executable, str(ROOT / "run_all.py"), *args], cwd=ROOT, capture_output=True, text=True, timeout=timeout,
                          env={**__import__("os").environ, "PYTHONUTF8": "1"})


def test_run_all_list_names_every_section():
    r = _run("--list")
    assert r.returncode == 0
    for name in ("a_world", "a_twists", "b_search", "b_heuristic", "c_game", "c_diagnose", "d_llm", "d_fault", "e_scenarios", "e_ablation", "e_game", "e_failure"):
        assert name in r.stdout


def test_run_all_rejects_overrides_without_viva_and_unknown_sections():
    assert _run("--slip", "0.5").returncode != 0
    assert _run("--only", "nonsense").returncode != 0


def test_viva_parameter_parsing():
    import run_all
    from src.viva import params_from_args
    # build the parser through main's own definition by calling it with --list-free viva args
    ap_args = ["--viva", "--slip", "0.5", "--stops", "10,10;14,24;21,24", "--fragile-stop", "14,24", "--no-fuel", "--no-one-way",
               "--rival-depth", "3", "--stay", "0", "--capacity", "100"]
    captured = {}

    import src.viva as viva
    orig = viva.run_viva
    viva.run_viva = lambda a: captured.setdefault("p", params_from_args(a)) and 0
    try:
        assert run_all.main(ap_args) == 0
    finally:
        viva.run_viva = orig
    p = captured["p"]
    assert p["slip"] == 0.5 and p["stops"] == [(10, 10), (14, 24), (21, 24)] and p["fragile_stop"] == (14, 24)
    assert p["fuel"] is False and p["one_way"] is False and p["rival_depth"] == 3 and p["rival_max_stay"] == 0 and p["capacity"] == 100


def test_viva_rejects_a_blocked_stop_with_exit_code_2():
    import numpy as np
    blocked = tuple(int(x) for x in np.argwhere(C.INSTANCE.grid == C.BLOCKED)[0])
    r = _run("--viva", "--stops", f"{blocked[0]},{blocked[1]};14,24")
    assert r.returncode == 2 and "blocked" in r.stdout


def test_viva_start_override_moves_the_depot_and_bad_cells_are_rejected():
    from types import SimpleNamespace
    from src import config as C
    from src.ui_backend import make_config, param_problems
    from src.viva import params_from_args
    base = dict(slip=None, stops=None, start=None, fragile_stop=None, capacity=None, no_fuel=False, no_one_way=False, no_fragile=False,
                rival_depth=None, stay=None)
    p = params_from_args(SimpleNamespace(**{**base, "start": "10,10"}))
    assert make_config(p).start == (10, 10)
    assert make_config(params_from_args(SimpleNamespace(**base))) == C.DEFAULT
    assert param_problems(params_from_args(SimpleNamespace(**{**base, "start": "99,3"})))          # outside the grid
    assert param_problems(params_from_args(SimpleNamespace(**{**base, "stops": "50,50"})))


def test_partial_run_does_not_touch_the_full_run_log(tmp_path, monkeypatch):
    import run_all
    monkeypatch.setattr(run_all, "ROOT", tmp_path)
    monkeypatch.setattr(run_all, "run_section", lambda *a: (0, 0.0, []))
    (tmp_path / "report").mkdir()
    (tmp_path / "report" / "run_log.txt").write_text("full run", encoding="utf-8")
    assert run_all.main(["--only", "a_world"]) == 0
    assert (tmp_path / "report" / "run_log.txt").read_text(encoding="utf-8") == "full run"

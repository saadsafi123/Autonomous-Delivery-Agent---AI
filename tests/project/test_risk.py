"""Project Stage 3 (Task 3): simulator, counted tables, exact inference, rejection sampling, risk-aware costs."""
import itertools
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src import config as C  # noqa: E402
from src.project import api, city, parcels  # noqa: E402
from src.project.instance import PROJECT  # noqa: E402
from src.project.risk import exact, risk_costs  # noqa: E402
from src.project.risk import world_sim as W  # noqa: E402
from src.project.risk.network import COL, N_RUNS, PARENTS, count_cpt, learned  # noqa: E402
from src.project.risk.rejection import rejection_sample  # noqa: E402


def _brute(net, target, evidence):
    """Exact answer by adding up the joint probability of all 3*2^5 worlds (no pgmpy)."""
    tot = np.zeros(len(W.STATES[target]))
    for world in itertools.product(*(range(len(W.STATES[n])) for n in W.NODES)):
        if any(world[COL[k]] != W.STATES[k].index(v) for k, v in evidence.items()):
            continue
        p = 1.0
        for n in W.NODES:
            p *= net.cpt[n][tuple(world[COL[q]] for q in PARENTS[n]) + (world[COL[n]],)]
        tot[world[COL[target]]] += p
    return dict(zip(W.STATES[target], tot / tot.sum()))


def test_network_has_the_required_nodes_and_enough_runs():
    assert {"weather", "rush_hour", "congestion", "delay", *PROJECT.bn_extra_causes} == set(W.NODES)
    assert N_RUNS >= 2000 and learned().n_runs == N_RUNS


def test_counting_matches_a_hand_count():
    # columns: weather, rush, event, fatigue, congestion, delay
    data = np.array([[0, 1, 0, 0, 1, 1], [0, 1, 0, 0, 1, 0], [0, 1, 0, 0, 0, 0], [1, 0, 0, 0, 0, 0]])
    t, k = count_cpt(data, "congestion", alpha=1)
    assert list(k[0, 1, 0]) == [1, 2] and t[0, 1, 0, 1] == pytest.approx(3 / 5)        # (2+1)/(3+2)
    assert t[2, 1, 1, 0] == 0.5                                                          # never seen: uniform, not 0/0


def test_tables_are_distributions_close_to_the_hidden_truth():
    net = learned()
    for n in W.NODES:
        assert np.allclose(net.cpt[n].sum(axis=-1), 1)
        assert np.abs(net.cpt[n] - W.true_cpt(n)).mean() < 0.04


def test_root_causes_are_independent_in_the_simulator():
    """The network has no arrow between the roots, although slots change both rush hour and fatigue."""
    d = W.simulate(20_000, "independence test")
    for a, b in itertools.combinations(("weather", "rush_hour", "public_event", "driver_fatigue"), 2):
        assert abs(np.corrcoef(d[:, COL[a]], d[:, COL[b]])[0, 1]) < 0.025


@pytest.mark.parametrize("target,evidence", [("delay", {"weather": "rain", "rush_hour": "yes"}), ("public_event", {"congestion": "high"}),
                                             ("weather", {"delay": "yes", "driver_fatigue": "no"}), ("delay", {})])
def test_pgmpy_answers_equal_full_enumeration(target, evidence):
    truth, got = _brute(learned(), target, evidence), exact.engine().query(target, evidence)
    assert got == pytest.approx(truth, abs=1e-9)


def test_explaining_away():
    q = exact.engine().query
    prior = q("public_event", {})["yes"]
    jam = q("public_event", {"congestion": "high"})["yes"]
    jam_rush = q("public_event", {"congestion": "high", "rush_hour": "yes"})["yes"]
    assert prior < jam_rush < jam


def test_rejection_sampling_converges_and_reports_rejections():
    net, ev = learned(), {"weather": "rain", "rush_hour": "yes"}
    truth = exact.engine().query("delay", ev)["yes"]
    e = rejection_sample(net, "delay", "yes", ev, 100_000, C.derived_rng("test:rejection"))
    assert abs(e.p - truth) < 4 * e.std_error and 0 < e.accepted < e.drawn == 100_000
    assert e.accepted / e.drawn == pytest.approx(net.cpt["weather"][1] * net.cpt["rush_hour"][1], abs=0.01)


def test_risk_layer_is_one_plus_lambda_p():
    cond = risk_costs.day_conditions(1)
    layer = risk_costs.risk_layer(cond, 8)
    for z, cells in city.zones().items():
        c = next(iter(cells))
        assert layer.mult[c] == pytest.approx(1 + PROJECT.risk_lambda * cond.p_delay(z, 8))
    assert layer.mult.min() >= 1
    flat = risk_costs.risk_layer(cond, 8, PROJECT.with_(risk_lambda=0.0))
    depot = api.city().depot
    for p in parcels.generate("daily", 0)[:6]:
        assert api.leg(depot, p.dest, model=api.CostModel(risk=flat)).cost == api.leg(depot, p.dest).cost     # lambda 0 = plain


def test_missing_sensor_is_left_out_of_the_evidence_and_the_day_is_reproducible():
    cond = risk_costs.day_conditions(0)
    known = [k for k, up in cond.sensor.items() if up]
    missing = [k for k, up in cond.sensor.items() if not up]
    assert known and missing
    assert "congestion" in cond.evidence(*known[0]) and "congestion" not in cond.evidence(*missing[0])
    again = risk_costs.day_conditions.__wrapped__(0)
    assert again.congestion == cond.congestion and again.event == cond.event and again.rush == cond.rush


def test_risk_changes_at_least_one_route_and_the_new_route_is_cheaper_under_risk():
    from src.project.risk.experiments import route_changes
    _, b = route_changes(2)
    assert b is not None and b["a"] != b["b"] and b["rb"] < b["ra"] and b["tb"] >= b["ta"]


def test_exact_planner_accepts_the_risk_layer():
    """api.plan (OEL A*) under risk: the OEL heuristic stays admissible, so it must match brute-force Dijkstra on a one-goal trip."""
    m = api.CostModel(risk=risk_costs.risk_layer(risk_costs.day_conditions(1), 8))
    goal = parcels.generate("daily", 0)[3].dest
    r = api.plan(api.city().depot, [goal], model=m, use_fuel=False)
    assert r.solved and r.cost == pytest.approx(api.cost(api.city().depot, goal, m))

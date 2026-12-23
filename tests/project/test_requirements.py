"""ACCEPTANCE CHECK: one test per instruction of the project PDF.      python -m pytest tests/project/test_requirements.py -v

The tests read the saved results (report/project/) and recompute the important numbers from raw data or with a second method."""
import math
import re
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import oel_instance  # noqa: E402
from src import config as C  # noqa: E402
from src.project import api, parcels  # noqa: E402
from src.project.instance import PROJECT  # noqa: E402

OUT = ROOT / "report" / "project"
EXT = oel_instance.make_project_extension(C.CMS_IDS)


def table(name) -> pd.DataFrame:
    return pd.read_csv(OUT / "tables" / f"{name}.csv", comment="#")


# ------------------------------------------------------------------------------------------ sections 1 and 3
def test_s1_plan_returns_a_route_and_cost_returns_the_travel_cost():
    a, goal = C.DEFAULT.start, C.DEFAULT.stops[0]
    r = api.plan(a, [goal])
    assert r.route[0] == a and r.route[-1] == goal and api.cost(a, goal) == sum(api.city().terrain[c] for c in api.path(a, goal)[1:])


def test_s3_1_all_settings_come_from_the_generator():
    p = PROJECT
    assert (p.fleet_size, p.vehicle_capacity, p.parcels_per_day, p.stress_parcels, p.horizon_slots, p.window_width, p.charging_bays, p.risk_lambda) == tuple(
        EXT[k] for k in ("fleet_size", "vehicle_capacity", "parcels_per_day", "stress_test_parcels", "horizon_slots", "time_window_width_slots", "charging_bays", "risk_lambda"))
    assert [list(v) for v in p.vehicle_capabilities] == EXT["vehicle_capabilities"] and list(p.bn_extra_causes) == EXT["bn_extra_causes"]
    assert [(d.slot, d.kind, d.target) for d in p.disruptions] == [(e["slot"], e["type"], e["target"]) for e in EXT["disruptions"]]


def test_s3_3_names_and_ids_are_on_every_saved_output_and_on_the_console():
    for f in OUT.rglob("*"):
        if f.suffix in (".md", ".csv", ".txt") and not {"quick", "viva"} & set(f.parts):
            assert C.stamp() in f.read_text(encoding="utf-8", errors="replace"), f
    for name, cms in C.MEMBERS:
        assert f"{name} ({cms})" in C.stamp()
    r = subprocess.run([sys.executable, "run_all.py", "--list"], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    assert C.stamp() in r.stdout


def test_s3_3_every_figure_is_stamped(monkeypatch, tmp_path):
    """All project figures go through save_fig, which writes the stamp into the image."""
    from src.project import output
    p = output.plt()
    fig, _ = p.subplots()
    monkeypatch.setattr(p, "close", lambda *_: None)
    output.save_fig(fig, tmp_path, "x.png")
    assert C.stamp() in [t.get_text() for t in fig.texts]
    for f in (ROOT / "src" / "project").rglob("*.py"):
        assert "savefig(" not in f.read_text(encoding="utf-8"), f"{f} saves a figure without the stamp helper"


# ------------------------------------------------------------------------------------------ Task 1
def test_t1_1_window_game_with_the_rival_of_our_instance():
    from src.sim import BlockerRival
    assert C.DEFAULT.window_size == 7 and C.DEFAULT.rival_type == C.INSTANCE.adversary == "blocker" == BlockerRival.name
    assert C.DEFAULT.rival_depth == C.INSTANCE.adversary_depth == 5


def test_t1_2_evaluation_uses_at_least_four_features_and_was_tuned():
    from src.project.rival.drive import TUNED
    active = 2 + sum(v > 0 for v in TUNED.values())                     # distance and fragile surcharge have fixed weight 1
    assert C.DEFAULT.w_heuristic > 0 and C.DEFAULT.w_fragile > 0 and active >= 4
    assert len(table("T1_weight_tuning")) == 16


def test_t1_3_slip_probability_of_the_instance_and_replanning():
    assert C.DEFAULT.slip_probability == C.INSTANCE.slip_probability == 0.2
    t = table("T1_replanning").set_index("slip")
    assert t.loc[0.0, "drives with a replan"].startswith("0/") and float(t.loc[0.2, "driving time / plan (total)"]) > 1


def test_t1_report_nodes_at_each_depth_games_and_intervals():
    n = table("T1_node_counts")
    assert list(n.depth) == [1, 2, 3, 4, 5] and (n["Alpha-Beta + our ordering"] <= n["Minimax"]).all() and n["same value"].all()
    for _, r in table("T1_games").iterrows():
        k = {o: int(r[o].split("/")[0]) for o in ("win", "draw", "loss")}
        assert sum(k.values()) == r.games >= 30
        for o in k:                                                    # recompute the Wilson interval
            p, m, z = k[o] / r.games, r.games, 1.96
            mid, half = (p + z * z / (2 * m)) / (1 + z * z / m), z * math.sqrt(p * (1 - p) / m + z * z / (4 * m * m)) / (1 + z * z / m)
            lo, hi = map(int, re.search(r"\[(\d+), (\d+)\]", r[o]).groups())
            assert abs(lo - 100 * max(0, mid - half)) <= 0.51 and abs(hi - 100 * min(1, mid + half)) <= 0.51


# ------------------------------------------------------------------------------------------ Task 2
def test_t2_1_constraint_table_has_rules_a_to_f():
    t = table("T2_constraints")
    assert list(t.rule) == list("abcdef") and "fuel" in t.meaning.iloc[5]


def test_t2_2_daily_instance_with_backtracking_mrv_and_forward_checking():
    from src.project.csp import backtracking as BT
    from src.project.csp.checker import replay
    from src.project.csp.model import daily_instance
    inst = daily_instance(0)
    r = BT.solve(inst)                                                  # default solver = MRV + forward checking
    assert r.method == "BT+MRV+FC" and len(r.assignment) == EXT["parcels_per_day"] and replay(inst, r.assignment) == []


def test_t2_3_whole_stress_instance_with_min_conflicts():
    t = table("T2_stress_days")
    assert t.served.sum() == EXT["stress_test_parcels"] == len(parcels.generate("stress")) and (t["rules broken"] == 0).all() and (t.replay == "ok").all()


def test_t2_report_assignments_and_run_time_of_each_method_on_both_instances():
    t = table("T2_csp_methods")
    assert {(i.split()[0], "min-conflicts" if m.startswith("min") else "backtracking") for i, m in zip(t.instance, t.method)} == {
        (i, m) for i in ("daily", "stress") for m in ("backtracking", "min-conflicts")}
    assert (t["assignments tried"] > 0).all() and (t["run time s"] >= 0).all()


# ------------------------------------------------------------------------------------------ Task 3
def test_t3_1_network_nodes_runs_and_tables_by_counting():
    from src.project.risk.network import COL, N_RUNS, PARENTS, learned
    from src.project.risk.world_sim import NODES, simulate
    assert set(NODES) == {"weather", "rush_hour", "congestion", "delay", *EXT["bn_extra_causes"]} and N_RUNS >= 2000
    d, net = simulate(N_RUNS), learned()
    for node in NODES:                                                  # count again with pandas (+1 smoothing)
        g = pd.DataFrame(d, columns=NODES).groupby([*PARENTS[node], node]).size() if PARENTS[node] else pd.Series(np.bincount(d[:, COL[node]]))
        for idx in np.ndindex(net.cpt[node].shape):
            row = [g.get((*idx[:-1], s) if PARENTS[node] else s, 0) + 1 for s in range(net.cpt[node].shape[-1])]
            assert net.cpt[node][idx] == pytest.approx(row[idx[-1]] / sum(row))
    assert (OUT / "figures" / "T3_network.png").exists()


def test_t3_2_exact_queries_explaining_away_and_rejection_sampling():
    q = table("T3_queries").set_index("question")["exact answer"]
    val = {k.split()[0]: float(v) for k, v in q.items()}
    assert len(val) >= 3 and val["Q4b"] < val["Q4a"]
    s = table("T3_sampling_vs_exact")
    assert set(s.samples) == {1000, 100_000}
    err = s.assign(e=s["mean absolute error (95 % CI)"].str.split(" ").str[0].astype(float)).pivot(index="question", columns="samples", values="e")
    assert (err[100_000] < err[1000]).all()


def test_t3_3_risk_aware_cost_formula_and_a_route_that_changes():
    from src.project.risk import risk_costs
    from src.project import city
    cond = risk_costs.day_conditions(1)
    m, c = api.CostModel(risk=risk_costs.risk_layer(cond, 4)), (25, 6)
    assert m.step(api.city(), c) == pytest.approx(api.city().terrain[c] * (1 + EXT["risk_lambda"] * cond.p_delay(city.zone_of(c), 4)))
    assert table("T3_route_changes")["routes changed by risk"].sum() > 0 and (OUT / "figures" / "T3_route_change.png").exists()


# ------------------------------------------------------------------------------------------ Task 4
def test_t4_1_every_disrupted_day_is_rescheduled_three_times():
    t = table("T4_config_runs")
    assert (t[t.disruptions].reschedules == 3).all() and (t[~t.disruptions].reschedules == 0).all()
    assert len(t) == 180 and (t.audit_problems == 0).all()               # every move of every day rechecked by the independent audit
    log = " ".join(table("T4_day_log").event)
    for text in ("morning schedule", "is closed", "breaks down", "rival swarm", "schedule after road_closure", "schedule after vehicle_breakdown"):
        assert text in log


def test_t4_2_four_tools_ten_requests_checked_arguments_and_failure_notes():
    from src.project.dispatcher import run, tools
    assert set(tools.TOOL_NAMES) == {"plan_route", "simulate", "reschedule", "query_risk"} and len(run.REQUESTS) == 10
    texts = " ".join(r["text"].lower() for r in run.REQUESTS)
    assert "deliver stop 3 first" in texts and "east corridor risky now" in texts          # the two examples of the PDF
    kinds = set(table("T4_dispatcher_failures").kind)
    assert any("invented value" in k for k in kinds) and len(table("T4_dispatcher_runs")) == 10


def test_t4_3_three_configurations_ten_days_mean_and_interval():
    from scipy import stats
    runs, comp = table("T4_config_runs"), table("T4_config_comparison")
    for (cfg, dis), d in runs.groupby(["config", "disruptions"]):
        assert d.day.nunique() == len(d) >= 10
        row = comp[(comp.configuration == cfg) & (comp.days == ("3 disruptions" if dis else "normal day"))].iloc[0]
        for col, lab, k in (("on_time", "on-time rate %", 100), ("route_cost", "total route cost", 1), ("interceptions", "rival interceptions", 1)):
            x = k * d[col]
            half = stats.t.ppf(0.975, len(x) - 1) * x.std(ddof=1) / math.sqrt(len(x))
            m, h = map(float, row[lab].split(" ± "))
            assert m == pytest.approx(x.mean(), abs=0.11) and h == pytest.approx(half, abs=0.11)


# ------------------------------------------------------------------------------------------ sections 5 and 6
def test_s5_no_forbidden_library_is_imported():
    bad = re.compile(r"^\s*(?:import|from)\s+(networkx|simpleai|aima\w*|constraint|ortools|gym|gymnasium|easyAI)\b", re.M)
    for d in ("src", "app", "experiments", "report"):
        for f in (ROOT / d).rglob("*.py"):
            assert not bad.search(f.read_text(encoding="utf-8")), f
    for f in (ROOT / "src").rglob("*.py"):                              # pgmpy only in the file for exact inference
        assert "import" not in (re.search(r"^.*\bpgmpy\b.*$", f.read_text(encoding="utf-8"), re.M) or [""])[0] or f.name == "exact.py", f


def test_s6_deliverables_are_there():
    import run_all
    for f in ("README.md", "requirements.txt", "run_all.py", "app/control_tower.py", "report/project/report/Project_report.pdf", "docs/project/viva_guide.md"):
        assert (ROOT / f).exists(), f
    assert [n for n in run_all.NAMES if n[0] == "t"] == ["t0_city", "t1_rival", "t2_csp", "t3_risk", "t4_days", "t4_dispatcher", "t5_report"]
    ui = (ROOT / "app" / "control_tower.py").read_text(encoding="utf-8")
    assert all(f'"{t}"' in ui for t in ("Live day", "Schedule & routes", "Risk", "Rival game", "Dispatcher"))      # map, routes, schedule, risk values, rival, dispatcher


def test_s6_report_has_8_to_10_pages_and_the_required_parts():
    pages = len(re.findall(rb"/Type\s*/Page[^s]", (OUT / "report" / "Project_report.pdf").read_bytes()))
    assert 8 <= pages <= 10, pages
    from docx import Document
    doc = Document(str(OUT / "report" / "Project_report.docx"))
    text = "\n".join(p.text for p in doc.paragraphs).lower()
    for need in ("peas", "constraints of the fleet", "bayesian network", "nodes searched", "how often slips", "explaining away", "rejection sampling", "a route that changes because of risk",
                 "when does each method work better", "c0, c1 and c2 over 30 days", "failures of the language model", "limitations", "ethics"):
        assert need in text, need
    ps = [p.text for p in doc.paragraphs]
    i = next(k for k, p in enumerate(ps) if p.endswith("Ethics"))
    j = next(k for k, p in enumerate(ps) if k > i and p.endswith("Conclusion"))
    assert len(" ".join(ps[i + 1:j]).split()) >= 400                    # half a page of this two-column layout (plus a table)

"""Project Stage 9: the live-change mode (run_all.py --viva) and the one command."""
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import run_all  # noqa: E402
from src.project import viva  # noqa: E402
from src.project.fleet.day_sim import time_factor  # noqa: E402


def _python(code, **env):
    r = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=dict(os.environ, PYTHONUTF8="1", **env), capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr[-600:]
    return r.stdout


def test_options_become_overrides():
    city, proj = viva.overrides(viva.parser().parse_args(["--slip", "0.1", "--depot", "10,19", "--no-fuel", "--bays", "2", "--breakdown", "1"]))
    assert city == {"slip_probability": 0.1, "start": [10, 19], "fuel_limit": False}
    assert proj["charging_bays"] == 2 and proj["disruptions"] == [[3, "road_closure", 2], [4, "vehicle_breakdown", 1], [8, "rival_swarm", 2]]
    assert viva.overrides(viva.parser().parse_args([])) == ({}, {})


def test_a_change_reaches_every_module():
    out = _python("from src import config as C; from src.project import api; from src.project.instance import PROJECT; from src.project.csp.model import daily_instance;"
                  "print(C.DEFAULT.slip_probability, PROJECT.oel.slip_probability, api.city().depot, daily_instance(0).depot, daily_instance(0).bays[0], PROJECT.disruptions[1].target)",
                  TOWER_CITY=json.dumps({"slip_probability": 0.1, "start": [10, 19]}), TOWER_PROJECT=json.dumps({"charging_bays": 2, "disruptions": [[3, "road_closure", 2], [4, "vehicle_breakdown", 1]]}))
    assert out.split("\n")[0] == "0.1 0.1 (10, 19) (10, 19) 2 1"


def test_impossible_settings_give_a_message_and_not_a_crash():
    for args, text in ((["--depot", "10,20"], "that cell is blocked"), (["--bays", "0"], "at least one depot bay"), (["--closure", "7"], "segments are 0 to 3"), (["--parcels", "0"], "at least one parcel"),
                       (["--slip", "1.5"], "slip probability is a chance")):
        r = subprocess.run([sys.executable, "run_all.py", "--viva", *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
        assert r.returncode == 2 and text in r.stdout and "Traceback" not in r.stderr


def test_time_factor_returns_the_measured_points_exactly():
    assert time_factor(0.20) == 2.4 and time_factor(0.0) == 1.0 and 1.3 < time_factor(0.15) < 2.4 and time_factor(0.5) > 4.3


def test_every_task_has_a_section_in_the_one_command():
    assert run_all.NAMES == ["t0_city", "t1_rival", "t2_csp", "t3_risk", "t4_days", "t4_dispatcher", "t5_report"]


def test_a_partial_run_keeps_the_complete_log(tmp_path, monkeypatch):
    """Without --only the log is run_log.txt; a partial run writes another file."""
    monkeypatch.setattr(run_all, "ROOT", tmp_path)
    monkeypatch.setattr(run_all, "run_section", lambda *a: (0, 0.0, []))
    out = tmp_path / "report"
    assert run_all.main(["--only", "t0_city"]) == 0
    assert (out / "run_log_partial.txt").exists() and not (out / "run_log.txt").exists()
    assert run_all.main([]) == 0
    assert (out / "run_log.txt").exists()


def test_a_day_without_the_fuel_twist_passes_the_audit():
    """--no-fuel used to crash: the audit added the canister to a tank that does not exist."""
    out = _python("from src.project.fleet.day_sim import run_day, C1; from src.project.fleet.audit import audit; from src.project import api;"
                  "r = run_day(0, C1, trace=True); print(api.city().capacity, len(r.delivered) > 20, audit(r))", TOWER_CITY=json.dumps({"fuel_limit": False}))
    assert out.strip().splitlines()[-1] == "None True []"


def test_a_small_tank_only_gets_customers_that_a_van_can_reach():
    """--tank 120 used to crash: some stations cannot be reached from the depot any more, but parcels were still sent to places that only they could serve."""
    out = _python("import math; from src.project import api, parcels as P; ps = P.generate('daily', 0);"
                  "print(api.city().capacity, all(P.fuel_round_trip(p.dest) < math.inf for p in ps), P.slot_length() < 1000)", TOWER_CITY=json.dumps({"fuel_capacity": 120}))
    assert out.strip().splitlines()[-1] == "120 True True"


def test_the_audit_follows_a_changed_breakdown_and_closure():
    out = _python("from src.project.fleet.day_sim import run_day, C2; from src.project.fleet.audit import audit; r = run_day(0, C2, trace=True);"
                  "t = next(t for t, e in r.events if 'V1 breaks down' in e); print(audit(r), any(v == 1 and c > t + 300 for c, v, *_ in r.trace))",
                  TOWER_PROJECT=json.dumps({"charging_bays": 2, "disruptions": [[3, "road_closure", 0], [4, "vehicle_breakdown", 1]]}))
    assert out.strip().splitlines()[-1] == "[] False"


def test_a_van_that_breaks_down_during_its_last_step_does_not_deliver():
    """Found with --tank 120 (short slots): V0 started its step before the breakdown, arrived after it and still handed the parcel over."""
    out = _python("from src.project.fleet.day_sim import run_day, C2; from src.project.fleet.audit import audit; print(audit(run_day(1, C2, trace=True)))", TOWER_CITY=json.dumps({"fuel_capacity": 120}))
    assert out.strip().splitlines()[-1] == "[]"

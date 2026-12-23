"""Project Stage 9: the live-change mode (run_all.py --viva-project) and the one command."""
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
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
    for args, text in ((["--depot", "10,20"], "that cell is blocked"), (["--bays", "0"], "at least one depot bay")):
        r = subprocess.run([sys.executable, "run_all.py", "--viva-project", *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
        assert r.returncode == 2 and text in r.stdout and "Traceback" not in r.stderr


def test_time_factor_returns_the_measured_points_exactly():
    assert time_factor(0.20) == 2.4 and time_factor(0.0) == 1.0 and 1.3 < time_factor(0.15) < 2.4 and time_factor(0.5) > 4.3


def test_every_task_has_a_section_in_the_one_command():
    assert [n for n in run_all.NAMES if n[0] == "t"] == ["t0_city", "t1_rival", "t2_csp", "t3_risk", "t4_days", "t4_dispatcher", "t5_report"]


def test_project_run_writes_its_own_complete_log(tmp_path, monkeypatch):
    """--project-only is a complete run of the project (log run_log.txt); with --only it is a partial one."""
    monkeypatch.setattr(run_all, "ROOT", tmp_path)
    monkeypatch.setattr(run_all, "run_section", lambda *a: (0, 0.0, []))
    out = tmp_path / "report" / "project"
    assert run_all.main(["--project-only", "--only", "t0_city"]) == 0
    assert (out / "run_log_partial.txt").exists() and not (out / "run_log.txt").exists()
    assert run_all.main(["--project-only"]) == 0
    assert (out / "run_log.txt").exists()

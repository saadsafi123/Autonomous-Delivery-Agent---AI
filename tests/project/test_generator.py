"""Project Stage 0: the new instructor generator (adds --project) must leave the OEL instance unchanged
and give the project extension recorded in progress/project_instance.json."""
import importlib.util
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import oel_instance  # noqa: E402  (the NEW generator in the repo root)
from src import config as C  # noqa: E402


def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_new_generator_gives_the_same_oel_instance_as_the_original():
    old = _load(ROOT / "docs" / "specs" / "oel_original" / "oel_instance.py", "oel_instance_original")
    inst_old, grid_old = old.make_instance(C.CMS_IDS)
    inst_new, grid_new = oel_instance.make_instance(C.CMS_IDS)
    assert inst_old == inst_new
    assert np.array_equal(grid_old, grid_new)
    assert inst_new["instance_id"] == C.EXPECTED_INSTANCE_ID


def test_project_extension_matches_the_recorded_instance():
    recorded = json.loads((ROOT / "progress" / "project_instance.json").read_text(encoding="utf-8"))
    ext = oel_instance.make_project_extension(C.CMS_IDS)
    assert ext == recorded["project_extension"]
    assert ext["fleet_size"] == 3 and ext["vehicle_capacity"] == 4
    assert ext["parcels_per_day"] == 31 and ext["stress_test_parcels"] == 149
    assert ext["horizon_slots"] == 12 and ext["charging_bays"] == 1 and ext["risk_lambda"] == 1.43
    assert ext["bn_extra_causes"] == ["driver_fatigue", "public_event"]
    assert [(e["slot"], e["type"], e["target"]) for e in ext["disruptions"]] == [
        (3, "road_closure", 2), (4, "vehicle_breakdown", 0), (8, "rival_swarm", 2)]


def test_project_extension_does_not_depend_on_id_order():
    assert oel_instance.make_project_extension(list(reversed(C.CMS_IDS))) == oel_instance.make_project_extension(C.CMS_IDS)

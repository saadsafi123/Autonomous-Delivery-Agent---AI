"""The instructor's generator gives our OEL city and the project settings recorded in progress/project_instance.json."""
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import oel_instance  # noqa: E402
from src import config as C  # noqa: E402


def test_the_generator_still_gives_our_oel_city():
    """The project generator must not change the OEL part: same ID, same grid (its checksum), same start, stops, costs and rival."""
    inst, grid = oel_instance.make_instance(C.CMS_IDS)
    assert inst["instance_id"] == C.EXPECTED_INSTANCE_ID == "b4af44b6"
    assert grid.shape == (34, 34) and hashlib.sha256(grid.astype("int64").tobytes()).hexdigest()[:16] == "ba746cce8cd6f55f"
    assert [tuple(inst["start"]), *map(tuple, inst["delivery_stops"])] == [(29, 15), (27, 23), (14, 24), (21, 24)]
    assert inst["terrain_cost"] == {"road": 5, "grass": 7, "mud": 8, "ford": 9} and (inst["adversary"], inst["adversary_search_depth"], inst["slip_probability"]) == ("blocker", 5, 0.2)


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

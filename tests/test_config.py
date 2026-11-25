import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src import config as C


def test_instance_id_matches_spec():
    # if this fails the numpy version differs from the instructor's: STOP and report it
    assert C.INSTANCE.instance_id == C.EXPECTED_INSTANCE_ID
    assert C.INSTANCE.n == 34 and C.INSTANCE.obstacle_density == 0.256
    assert C.INSTANCE.terrain_cost == {"road": 5, "grass": 7, "mud": 8, "ford": 9}
    assert C.INSTANCE.start == (29, 15)
    assert C.INSTANCE.stops == ((27, 23), (14, 24), (21, 24))
    assert (C.INSTANCE.adversary, C.INSTANCE.adversary_depth, C.INSTANCE.slip_probability) == ("blocker", 5, 0.2)
    assert set(C.INSTANCE.twists) == {"one_way_streets", "fuel_limit_with_charging_stations"}


def test_stamp_has_every_member():
    s = C.stamp()
    for name, cms in C.MEMBERS:
        assert name in s and cms in s


def test_derived_rng_deterministic_and_independent():
    a1 = C.derived_rng("x").integers(0, 10**9, 5).tolist()
    a2 = C.derived_rng("x").integers(0, 10**9, 5).tolist()
    b = C.derived_rng("y").integers(0, 10**9, 5).tolist()
    assert a1 == a2 and a1 != b


def test_config_override_and_defaults():
    assert C.DEFAULT.return_to_depot is False
    c = C.DEFAULT.with_(slip_probability=0.5)
    assert c.slip_probability == 0.5 and C.DEFAULT.slip_probability == 0.2
    assert C.DEFAULT.one_way_streets and C.DEFAULT.fuel_limit

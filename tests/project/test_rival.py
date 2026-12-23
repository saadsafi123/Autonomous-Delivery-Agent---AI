"""Project Stage 4 (Task 1): the OEL game code driving the fleet's vans."""
import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src import config as C  # noqa: E402
from src.game.alphabeta import alphabeta  # noqa: E402
from src.game.game import WindowGame  # noqa: E402
from src.game.minimax import SearchStats, minimax  # noqa: E402
from src.project import api, city, parcels  # noqa: E402
from src.project.rival import drive as D  # noqa: E402
from src.project.rival import experiments as E  # noqa: E402

KEY = D.cfg_key(C.DEFAULT)


def test_without_slips_and_rival_a_drive_is_exactly_its_plan():
    for g in range(12):
        a, b, _, m = E.make_game("test", g)
        van, _ = D.play_drive(C.DEFAULT, a, b, None, C.derived_rng("t"), model=m, slip=0.0)
        lg = api.leg(a, b, None, m)
        assert van.pos == b and van.clock == lg.burn and van.cost == lg.cost and van.helps == 0


def test_alphabeta_equals_minimax_on_fleet_positions_and_searches_fewer_nodes():
    nodes = {"mm": 0, "ab": 0}
    for g in range(6):
        a, b, rival, m = E.make_game("test", g)
        ctx = D.drive_context(m, KEY)
        cells = api.leg(a, b, None, m).cells(a, b, m)
        i = max(1, cells.index(rival) - 2)                       # two cells before the rival
        game = WindowGame(ctx, C.DEFAULT, cells[i], 0, 150.0, b, None, ordering="own", dist_field=ctx.field(b))
        root = game.root(cells[i], rival, 0, 150.0, 0, 0)
        s1, s2 = SearchStats(), SearchStats()
        v1, _ = minimax(game, root, 4, s1)
        v2, _ = alphabeta(game, root, 4, stats=s2)
        assert v1 == pytest.approx(v2)
        nodes["mm"] += s1.nodes
        nodes["ab"] += s2.nodes
    assert nodes["ab"] < 0.6 * nodes["mm"]


def test_distances_match_the_planner_and_respect_closures():
    dest = parcels.generate("daily", 0)[4].dest
    ctx = D.drive_context(api.PLAIN, KEY)
    for p in parcels.generate("daily", 0)[:8]:
        assert ctx.dist(p.dest, dest) == api.cost(p.dest, dest)
    closed = city.segment_cells(2)
    shut = D.drive_context(api.CostModel(closed=closed), KEY)
    assert all(n not in closed for c in shut.cells for n in shut.neighbours(c))


def test_every_slip_triggers_a_new_plan():
    a, b, _, m = E.make_game("test", 3)
    van, drv = D.play_drive(C.DEFAULT, a, b, None, C.derived_rng("slippy"), model=m, slip=0.3)
    assert van.slips > 0 and van.slips - 1 <= drv.replans <= van.slips      # the slip that lands on the goal needs none


def test_rival_gives_up_after_its_hunt_budget_so_every_game_ends():
    a, b, rival, m = E.make_game("test", 1)
    for use_game in (True, False):
        van, _ = D.play_drive(C.DEFAULT, a, b, rival, C.derived_rng("x"), use_game=use_game, model=m)
        assert van.pos == b and van.turns < 600
    r = D.Rival(D.drive_context(m, KEY), C.DEFAULT, rival)
    r.left = 0
    assert not r.active


def test_swarm_gives_the_rival_two_moves():
    ctx = D.drive_context(api.PLAIN, KEY)
    van = D.Van(ctx, C.derived_rng("x"), 0.0, C.DEFAULT, pos=api.city().depot)
    van.target = (14, 24)
    far = (12, 19)
    before = ctx.distance_field(van.pos)[far]
    one, two = D.Rival(ctx, C.DEFAULT, far), D.Rival(ctx, C.DEFAULT, far)
    one.reply(van, van.target, 1)
    two.reply(van, van.target, 2)
    assert before - ctx.distance_field(van.pos)[one.pos] == 1 and before - ctx.distance_field(van.pos)[two.pos] == 2


def test_outcome_bands_and_tuned_weights_match_the_saved_table():
    assert [E.outcome(c, 100, True) for c in (125, 126, 200, 201)] == ["win", "draw", "draw", "loss"] and E.outcome(50, 100, False) == "loss"
    f = C.ROOT / "report" / "project" / "tables" / "T1_weight_tuning.csv"
    t = pd.read_csv(f, comment="#")
    chosen = t[t.chosen == "yes"]
    assert len(chosen) == 1 and {k: float(chosen.iloc[0][k]) for k in D.TUNED} == D.TUNED
    assert chosen.iloc[0]["features used"] >= 4 and all(v > 0 for v in D.TUNED.values())          # the task asks for at least four features

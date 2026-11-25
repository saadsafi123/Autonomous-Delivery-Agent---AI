"""Stage 4 tests: game search, slips, evaluation weights, outcomes.  Slow ones are marked @pytest.mark.slow."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src import config as C
from src.game.alphabeta import alphabeta
from src.game.context import get_context
from src.game.evaluation import FEATURES, Weights, weights_from_config
from src.game.game import WindowGame, manhattan
from src.game.minimax import INF, SearchStats, minimax
from src.game.stage4 import mean_ci, node_counts, sample_positions, wilson
from src.sim import GameAgent, NaiveAgent, World, classify, rival_start_for, run_episode

CFG = C.DEFAULT
CFG0 = CFG.with_(fuel_reserve=0.0)       # plain slip-free plan (the default fuel reserve makes plans longer than 418)


@pytest.fixture(scope="module")
def ctx():
    return get_context(CFG)


# ------------------------------------------------------------ a hand-made game tree with a known value
class Tree:
    """Textbook tree (Russell & Norvig fig. 5.2): MAX over three MIN nodes with leaves
    (3,12,8) (2,4,6) (14,5,2).  Minimax value = 3.  Nodes are nested tuples; leaves are numbers."""
    def __init__(self, order=None):
        self.order = order

    def is_max(self, s):
        return s[0] == "max"

    def is_terminal(self, s):
        return not isinstance(s[1], list)

    def evaluate(self, s):
        return s[1]

    def children(self, s):
        kids = [(i, c) for i, c in enumerate(s[1])]
        return kids if self.order is None or s[0] != "max" else [kids[i] for i in self.order]   # reorder at the root only


def textbook():
    mn = lambda *v: ("min", [("leaf", x) for x in v])   # noqa: E731
    return ("max", [mn(3, 12, 8), mn(2, 4, 6), mn(14, 5, 2)])


def test_textbook_tree_value_and_move():
    v, m = minimax(Tree(), textbook(), 5)
    assert v == 3 and m == 0
    for order in (None, [2, 1, 0], [1, 2, 0]):
        v2, _ = alphabeta(Tree(order), textbook(), 5)
        assert v2 == 3


def test_alphabeta_prunes_on_textbook_tree():
    a, b = SearchStats(), SearchStats()
    minimax(Tree(), textbook(), 5, a)
    alphabeta(Tree(), textbook(), 5, stats=b)
    assert a.nodes == 13 and b.nodes < a.nodes      # 13 nodes without pruning; textbook order skips 2 leaves


def test_alphabeta_order_changes_pruning_not_value():
    # MIN nodes tried as (2,4,6), (14,5,2), (3,12,8): alpha stays 2 and every cutoff test fails -> nothing is pruned
    worst, best = SearchStats(), SearchStats()
    v1, _ = alphabeta(Tree([1, 2, 0]), textbook(), 5, stats=worst)
    v2, _ = alphabeta(Tree([0, 1, 2]), textbook(), 5, stats=best)
    assert v1 == v2 == 3 and worst.nodes == 13 and best.nodes == 11


# ------------------------------------------------------------ minimax == alpha-beta on real positions
def test_minimax_alphabeta_agree_on_many_random_positions(ctx):
    positions = sample_positions(CFG, 14, tag="test_agree")
    for (pos, mask, fuel), wp, rival in positions:
        for depth in (2, 3, 4):
            vals = set()
            for order in ("default", "own", "reverse"):
                g = WindowGame(ctx, CFG, pos, mask, fuel, wp, rival, ordering=order)
                root = g.root(pos, rival, 0, fuel, mask)
                vals.add(minimax(g, root, depth)[0])
                vals.add(alphabeta(g, root, depth)[0])
            assert len(vals) == 1, (pos, wp, rival, depth, vals)


def test_agree_with_rival_to_move(ctx):
    for (pos, mask, fuel), wp, rival in sample_positions(CFG, 6, tag="test_agree2"):
        g = WindowGame(ctx, CFG, pos, mask, fuel, wp, rival, ordering="own")
        root = g.root(pos, rival, 1, fuel, mask)
        assert minimax(g, root, 3)[0] == alphabeta(g, root, 3)[0]


def test_own_ordering_prunes_more_than_worst(ctx):
    df = node_counts(CFG, 6, depths=[4])
    r = df.iloc[0]
    assert r.same_value
    assert r.ab_own <= r.ab_default <= r.minimax
    assert r.ab_own < r.ab_reverse


# ------------------------------------------------------------ a real hand-checkable position
def test_known_value_two_steps_from_the_waypoint(ctx):
    """No rival, the waypoint is two moves away along the optimal route: the game value is exactly minus
    (cost of those two steps + what is left after the waypoint)."""
    path, st0 = ctx.optimal_path, ctx.problem.initial_state()
    wp = ctx.waypoints(path, st0[1])[0]
    k = path.index(wp)
    _, state = ctx.problem.replay(path[:k - 1])            # agent two moves before the waypoint
    two_steps, _ = ctx.problem.replay(path[:k + 1])
    one_step_cost, _ = ctx.problem.replay(path[:k - 1])
    g = WindowGame(ctx, CFG, state[0], state[1], state[2], wp, None, ordering="own")
    root = g.root(state[0], None, 0, state[2], state[1])
    v, move = alphabeta(g, root, CFG.rival_depth)
    assert move == path[k - 1]
    assert v == -(two_steps - one_step_cost + g.rest)
    assert minimax(g, root, CFG.rival_depth)[0] == v


def test_rival_cannot_enter_agent_cell_and_agent_cannot_enter_rival_cell(ctx):
    for (pos, mask, fuel), wp, rival in sample_positions(CFG, 6, tag="test_cells"):
        g = WindowGame(ctx, CFG, pos, mask, fuel, wp, rival)
        assert all(c[1][0] != rival for c in g.children(g.root(pos, rival, 0, fuel, mask)))
        assert all(c[1][1] != pos for c in g.children(g.root(pos, rival, 1, fuel, mask)))
        assert all(c in g.cells for _, ch in g.children(g.root(pos, rival, 0, fuel, mask)) for c in (ch[0],))


def test_window_is_size_x_size_inside_grid(ctx):
    g = WindowGame(ctx, CFG, (0, 0), 0, 160, CFG.stops[0], None)
    r0, c0, r1, c1 = g.bounds
    assert (r1 - r0, c1 - c0) == (7, 7) and r0 == 0 and c0 == 0
    g = WindowGame(ctx, CFG.with_(window_size=5), (33, 33), 0, 160, CFG.stops[0], None)
    assert g.bounds[2] - g.bounds[0] == 5 and g.bounds[2] == 34


# ------------------------------------------------------------ evaluation weights come from the config
def test_evaluation_weights_loaded_from_config():
    w = weights_from_config(CFG.with_(w_rival=7.5, w_fuel=0.25, w_fragile=2.0, w_mobility=9.0, w_heuristic=1.5))
    assert w == Weights(heuristic=1.5, rival=7.5, fuel=0.25, fragile=2.0, mobility=9.0)
    assert len(FEATURES) >= 4 and len(w.as_tuple()) == len(FEATURES)


def test_changing_a_weight_changes_the_evaluation(ctx):
    (pos, mask, fuel), wp, rival = sample_positions(CFG, 3, tag="test_w")[1]
    base = WindowGame(ctx, CFG, pos, mask, fuel, wp, rival)
    heavy = WindowGame(ctx, CFG.with_(w_rival=100.0, w_mobility=100.0), pos, mask, fuel, wp, rival)
    # a state far from the waypoint, rival on our path -> the penalised features are non-zero
    st = base.root(pos, rival, 0, fuel, mask)
    f = base.features(st)
    assert len(f) == len(FEATURES) and all(x >= 0 for x in f)
    if f[1] or f[4]:
        assert heavy.evaluate(st) < base.evaluate(st)
    assert base.w.rival == CFG.w_rival and heavy.w.rival == 100.0


def test_default_weights_are_the_best_tuning_row():
    best = Path(__file__).resolve().parents[1] / "report" / "tables" / "stage4_tuning_best.json"
    if not best.exists():
        pytest.skip("tuning table not generated yet")
    b = json.loads(best.read_text())
    for k, v in b.items():
        assert getattr(CFG, k) == v, f"Config.{k} should be {v} (best row of the tuning grid)"


# ------------------------------------------------------------ slips
def test_slip_zero_reaches_optimum_without_rival():
    r = run_episode(CFG0, GameAgent, slip=0.0, with_rival=False)
    assert r.reason == "delivered" and r.cost == get_context(CFG).optimal_cost and r.slips == 0 and r.replans == 0


def test_slip_determinism_under_seed():
    a = run_episode(CFG, GameAgent, slip=0.2, with_rival=False, seed_tag="t:det", trace=True)
    b = run_episode(CFG, GameAgent, slip=0.2, with_rival=False, seed_tag="t:det", trace=True)
    c = run_episode(CFG, GameAgent, slip=0.2, with_rival=False, seed_tag="t:other", trace=True)
    assert a.trace == b.trace and a.cost == b.cost and a.slips == b.slips
    assert a.trace != c.trace


def test_slip_semantics_move_to_other_legal_neighbour_and_burn_fuel(ctx):
    """Always slipping: the agent never enters the intended cell, enters another legal one, pays its cost and fuel."""
    import numpy as np
    w = World(ctx, None, C.derived_rng("slip:test_sem"), 1.0, CFG.wait_cost)
    legal = w.legal()
    assert len(legal) >= 2
    intended = legal[0][0]
    fuel0 = w.fuel
    w.rng = np.random.default_rng(0)
    out = w.agent_step(intended)
    assert out == "slip" and w.slips == 1 and w.pos != intended
    assert w.pos in [o[0] for o in legal]
    cost, new_fuel = next((o[1], o[2]) for o in legal if o[0] == w.pos)
    assert w.cost == cost and w.fuel == new_fuel and w.fuel is not None
    assert w.fuel < fuel0 or w.pos in ctx.stations


def test_no_slip_when_only_one_legal_move(ctx):
    w = World(ctx, None, C.derived_rng("slip:test_one"), 1.0, CFG.wait_cost)
    w.pos = next(c for c in ctx.cells if len(ctx.moves0(c, 0)) == 1)
    only = ctx.moves0(w.pos, 0)[0][0]
    assert w.agent_step(only) == "ok" and w.pos == only and w.slips == 0


def test_slip_rate_is_close_to_config_probability(ctx):
    import numpy as np
    n, slips = 3000, 0
    w = World(ctx, None, np.random.default_rng(1), 0.2, CFG.wait_cost)
    for _ in range(n):
        w.pos, w.fuel, w.mask = ctx.problem.initial_state()[0], 160, 0
        w.agent_step(w.legal()[0][0])
    # start cell has several neighbours so slips are always possible
    assert abs(w.slips / n - 0.2) < 0.03


def test_replan_after_every_slip():
    r = run_episode(CFG, GameAgent, slip=0.2, with_rival=False, seed_tag="t:replan")
    assert r.replans == r.slips


def test_game_agent_and_naive_agree_when_nothing_disturbs_them():
    a = run_episode(CFG0, GameAgent, slip=0.0, with_rival=False)
    b = run_episode(CFG0, NaiveAgent, slip=0.0, with_rival=False)
    assert a.cost == b.cost == get_context(CFG).optimal_cost


def test_rival_blocks_a_cell_and_agent_waits_or_detours():
    path = get_context(CFG).optimal_path
    r = run_episode(CFG0.with_(rival_max_stay=0), GameAgent, rival_start=path[10], slip=0.0, seed_tag="t:blk")
    assert r.reason == "delivered" and r.cost >= get_context(CFG).optimal_cost


# ------------------------------------------------------------ outcomes and statistics
def test_classify_thresholds(ctx):
    opt = ctx.optimal_cost
    assert classify(ctx, CFG, 1.25 * opt, True) == "win"
    assert classify(ctx, CFG, 1.25 * opt + 1, True) == "draw"
    assert classify(ctx, CFG, 2 * opt, True) == "draw"
    assert classify(ctx, CFG, 2 * opt + 1, True) == "loss"
    assert classify(ctx, CFG, 10, False) == "loss"
    assert classify(ctx, CFG.with_(b1_factor=1.0), 1.1 * opt, True) == "draw"      # B1, B2 are config fields


def test_wilson_interval():
    lo, hi = wilson(15, 30)
    assert 0.33 < lo < 0.36 and 0.64 < hi < 0.67
    assert wilson(0, 30)[0] == 0 and 0.10 < wilson(0, 30)[1] < 0.13
    assert wilson(30, 30)[1] == 1
    m, h = mean_ci([1.0, 2.0, 3.0])
    assert m == 2.0 and h > 0


def test_rival_start_seeded_and_overridable():
    assert rival_start_for(CFG, "a") == rival_start_for(CFG, "a")
    assert rival_start_for(CFG.with_(rival_start=(1, 1)), "a") == (1, 1)
    ctx_ = get_context(CFG)
    assert rival_start_for(CFG, "a") in ctx_.cells


def test_rival_depth_comes_from_instance():
    assert CFG.rival_depth == C.INSTANCE.adversary_depth == 5
    assert CFG.slip_probability == C.INSTANCE.slip_probability == 0.2


@pytest.mark.slow
def test_thirty_games_run_and_are_reproducible():
    from src.game.stage4 import play, summarise
    a = summarise(play(CFG, 30, slip=0.0, tag="test30"))
    b = summarise(play(CFG, 30, slip=0.0, tag="test30"))
    assert a == b and a["n"] == 30 and abs(a["win"] + a["draw"] + a["loss"] - 1) < 1e-9


@pytest.mark.slow
def test_live_changes_rerun_without_fuel_rule_and_with_other_slip_and_stops():
    """Viva scenario: flip a twist flag / change slip / move a stop and everything still runs."""
    c1 = CFG0.with_(fuel_limit=False)
    r1 = run_episode(c1, GameAgent, slip=0.0, with_rival=False)
    assert r1.reason == "delivered" and r1.cost == get_context(c1).optimal_cost and r1.fuel_left is None
    c2 = CFG.with_(stops=((27, 23), (14, 24)), slip_probability=0.5)
    r2 = run_episode(c2, GameAgent, rival_start=rival_start_for(c2, "live"), seed_tag="live")
    assert r2.delivered <= 2 and r2.reason in ("delivered", "stranded", "over_budget", "timeout")


# ------------------------------------------------------------ bounded rival patience (Stage 4b)
def test_rival_stay_children_respect_the_limit(ctx):
    (pos, mask, fuel), wp, rival = sample_positions(CFG, 3, tag="test_stay")[0]
    for limit in (0, 1, 2):
        c = CFG.with_(rival_max_stay=limit)
        g = WindowGame(ctx, c, pos, mask, fuel, wp, rival)
        for stay in range(limit + 2):
            kids = g.children(g.root(pos, rival, 1, fuel, mask, stay))
            stays = [k for k in kids if k[0] == rival]
            assert bool(stays) == (stay < limit)                       # may stand still only while under the limit
            assert all(k[1][6] == (stay + 1 if k[0] == rival else 0) for k in kids if k[0] is not None)


def test_minimax_alphabeta_agree_with_patience_counter(ctx):
    for limit in (0, 1, 2, C.UNLIMITED_STAY):
        c = CFG.with_(rival_max_stay=limit)
        for (pos, mask, fuel), wp, rival in sample_positions(CFG, 5, tag="test_stay2"):
            for stay in (0, 1):
                g = WindowGame(ctx, c, pos, mask, fuel, wp, rival, ordering="own")
                for turn in (0, 1):
                    root = g.root(pos, rival, turn, fuel, mask, stay)
                    assert minimax(g, root, 4)[0] == alphabeta(g, root, 4)[0]


@pytest.mark.parametrize("limit", [0, 1, 2])
def test_simulated_rival_never_exceeds_its_stay_limit(limit):
    path = get_context(CFG).optimal_path
    seen = 0
    for i, start in enumerate((path[10], path[20], path[30])):
        r = run_episode(CFG.with_(rival_max_stay=limit), GameAgent, rival_start=start, slip=0.0, seed_tag=f"t:stay{i}")
        seen = max(seen, r.max_stay_seen)
        assert r.max_stay_seen <= limit
    if limit == 0:
        assert seen == 0


def test_world_forces_rival_to_move_after_limit(ctx):
    import numpy as np
    w = World(ctx, (24, 14), np.random.default_rng(0), 0.0, 8.0, 2)
    w.pos = (29, 15)
    for _ in range(2):
        w.rival_step((24, 14))
    assert w.rival == (24, 14) and w.rival_stay == 2
    w.rival_step((24, 14))                       # third stay is refused: it must move
    assert w.rival != (24, 14) and w.rival_stay == 0


def test_loss_cause_rules():
    from src.sim import EpisodeResult, loss_cause
    mk = lambda outcome, reason, turns, waits: EpisodeResult(outcome, reason, 0, turns, 0, waits, 0, 0, 0, 0, None)  # noqa: E731
    assert loss_cause(mk("win", "delivered", 50, 0)) is None
    assert loss_cause(mk("loss", "stranded", 50, 40)) == "fuel"
    assert loss_cause(mk("loss", "over_budget", 100, 60)) == "deadlock"
    assert loss_cause(mk("loss", "over_budget", 100, 10)) == "budget"


def test_default_fuel_reserve_is_the_chosen_one():
    best = Path(__file__).resolve().parents[1] / "report" / "tables" / "stage4_reserve_best.json"
    if not best.exists():
        pytest.skip("reserve tuning table not generated yet")
    assert CFG.fuel_reserve == json.loads(best.read_text())["fuel_reserve"]


def test_stay_limit_config_values():
    assert CFG.rival_max_stay == 2 and C.UNLIMITED_STAY >= 10 ** 6

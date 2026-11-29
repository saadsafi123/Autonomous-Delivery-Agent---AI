"""Part C tests: game search, slips, evaluation weights, outcomes.  Slow ones are marked @pytest.mark.slow."""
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
from src.game.game_experiments import mean_ci, node_counts, sample_positions, wilson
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
    best = Path(__file__).resolve().parents[1] / "report" / "tables" / "C_weight_tuning_best.json"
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
    from src.game.game_experiments import play, summarise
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


# ------------------------------------------------------------ bounded rival patience (Part C)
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
    assert loss_cause(mk("loss", "over_budget", 100, 60)) == "standoff"
    assert loss_cause(mk("loss", "timeout", 600, 5)) == "limit"
    assert loss_cause(mk("loss", "over_budget", 100, 10)) == "budget"


def test_default_fuel_reserve_is_the_chosen_one():
    best = Path(__file__).resolve().parents[1] / "report" / "tables" / "C_reserve_best.json"
    if not best.exists():
        pytest.skip("reserve tuning table not generated yet")
    assert CFG.fuel_reserve == json.loads(best.read_text())["fuel_reserve"]


def test_stay_limit_config_values():
    assert CFG.rival_max_stay == 2 and C.UNLIMITED_STAY >= 10 ** 6


# ------------------------------------------------------------ Part C: diagnosis and fixes
def test_fuel_feature_counts_stations_not_stops_as_refuel_points(ctx):
    """Part C bug: undelivered stops were counted as refuel points, so burning fuel looked bad and waiting looked good."""
    (pos, mask, fuel), wp, rival = sample_positions(CFG, 3, tag="test_reach")[1]
    g = WindowGame(ctx, CFG, pos, 0, fuel, wp, None)               # nothing delivered: 3 undelivered stops
    for c in list(g.cells)[:10]:
        assert g.reach[c] == min(ctx.dist(c, s) for s in ctx.stations)


def test_reserve_applies_on_arrival_and_is_waived_when_already_below():
    from src.game.context import ReserveFuelTwist
    from src.twists.base import PRUNED
    t = ReserveFuelTwist(160, {(0, 0)}, 30)
    assert t.next_extra((1, 1), (0, 0), 15, 40) is PRUNED          # arrives at a station with 25 < 30: not allowed
    assert t.next_extra((1, 1), (0, 0), 5, 40) == 160              # arrives with 35: fine, refuels


def test_reserve_move_rules_precisely():
    from src.game.context import ReserveFuelTwist
    from src.twists.base import PRUNED
    t = ReserveFuelTwist(160, {(0, 0)}, 30)
    assert t.next_extra((1, 1), (2, 2), 8, 50) == 42               # stays above the reserve
    assert t.next_extra((1, 1), (2, 2), 8, 35) is PRUNED           # would drop to 27
    assert t.next_extra((1, 1), (2, 2), 8, 29) == 21               # already below: waived, can still head for fuel


def test_reserve_plan_ladder_gives_the_largest_feasible_margin(ctx):
    st = ctx.problem.initial_state()
    plain = ctx.plan(st, 0)
    big = ctx.plan(st, 90)                       # too large for a 160 tank: relaxed along the ladder, never None
    assert big[0] is not None and big[0] >= plain[0]


def test_blocked_field_excludes_the_cell_and_never_gets_cheaper(ctx):
    path = ctx.optimal_path
    wp = ctx.waypoints(path, 0)[0]
    cell = path[len(path) // 4]
    f = ctx.blocked_field(wp, cell)
    assert cell not in f
    for c, d in list(f.items())[:200]:
        assert d >= ctx.dist(c, wp)


def _agent_at(ctx, idx, rival, standoff_waits=3):
    import numpy as np
    c = CFG0.with_(standoff_waits=standoff_waits)
    _, state = ctx.problem.replay(ctx.optimal_path[:idx + 1])
    w = World(ctx, rival, np.random.default_rng(0), 0.0, c.wait_cost, 10 ** 6)
    w.pos, w.mask, w.fuel = state
    ag = GameAgent(ctx, c)
    ag.reset(w)
    return w, ag


def test_standoff_rule_detours_when_possible_and_waits_when_not(ctx):
    path = ctx.optimal_path
    wp = ctx.waypoints(path, 0)[0]
    span = range(8, path.index(wp) - 3)
    k_open = next((i for i in span if path[i] in ctx.blocked_field(wp, path[i + 1])), None)
    k_corridor = next((i for i in span if path[i] not in ctx.blocked_field(wp, path[i + 1])), None)
    assert k_open is not None and k_corridor is not None
    # open ground: 3 waits in the last 6 turns -> close the rival's cell, steer around it for standoff_hold turns
    w, ag = _agent_at(ctx, k_open, path[k_open + 1])
    w.wait_log = [True, False, True, True]
    ag._standoff(w, wp)
    assert ag.detours == 1 and ag.avoid[0] == path[k_open + 1] and path[k_open] in ag.avoid[2]
    assert ag.commit_until == w.turns + CFG.standoff_hold                      # committed for the hold period
    ag._standoff(w, wp)                                                         # still committed: nothing changes
    assert ag.standoffs == 1
    # not enough waits: nothing happens; rule switched off: nothing happens
    w, ag = _agent_at(ctx, k_open, path[k_open + 1])
    w.wait_log = [True, False, False, False, False, True]
    ag._standoff(w, wp)
    assert ag.detours == 0
    w, ag = _agent_at(ctx, k_open, path[k_open + 1], standoff_waits=0)
    w.wait_log = [True] * 10
    ag._standoff(w, wp)
    assert ag.detours == 0 and ag.avoid is None
    # one-way chokepoint: no detour exists -> keep waiting, do not re-check every turn
    w, ag = _agent_at(ctx, k_corridor, path[k_corridor + 1])
    w.wait_log = [True, True, True]
    ag._standoff(w, wp)
    assert ag.detours == 0 and ag.no_detours == 1 and ag.avoid is None and ag.commit_until > w.turns


def test_agent_walks_past_a_rival_that_never_moves(ctx):
    """Where there is room the window game itself goes around a parked rival; the agent must not stall."""
    path = ctx.optimal_path
    wp = ctx.waypoints(path, 0)[0]
    k = next(i for i in range(8, path.index(wp) - 3) if path[i] in ctx.blocked_field(wp, path[i + 1]))
    w, ag = _agent_at(ctx, k, path[k + 1])
    for _ in range(14):
        w.agent_step(ag.choose(w))
    assert w.waits <= 3 and w.pos != path[k]


def test_simulator_audit_finds_no_double_counting(ctx):
    from src.game.diagnose import audit_trace
    for slip, stay, tag in ((0.2, 2, "t:aud1"), (0.0, 2, "t:aud2"), (0.2, 0, "t:aud3")):
        c = CFG.with_(rival_max_stay=stay)
        r = run_episode(c, GameAgent, rival_start=rival_start_for(c, tag), slip=slip, seed_tag=tag, trace=True)
        assert audit_trace(ctx, c, r.trace, slip) == []


def test_audit_detects_a_planted_double_count(ctx):
    from src.game.diagnose import audit_trace
    r = run_episode(CFG0, GameAgent, slip=0.0, with_rival=False, trace=True)
    bad = [list(t) for t in r.trace]
    bad[5][3] += 7                                  # pretend a step was charged twice
    assert audit_trace(ctx, CFG0, [tuple(t) for t in bad], 0.0) != []


def test_categorize_losses_in_fixed_order():
    from src.game.diagnose import categorize
    mk = lambda outcome, reason, turns, waits: EpisodeResult(outcome, reason, 0, turns, 0, waits, 0, 0, 0, 0, None)  # noqa: E731
    from src.sim import EpisodeResult
    assert categorize(mk("win", "delivered", 50, 0)) is None
    assert categorize(mk("loss", "stranded", 50, 40)) == "fuel"
    assert categorize(mk("loss", "timeout", 600, 400)) == "limit"
    assert categorize(mk("loss", "over_budget", 100, 40)) == "standoff"
    assert categorize(mk("loss", "over_budget", 100, 10)) == "budget"
    assert categorize(mk("loss", "weird", 100, 10)) == "other"


def test_stall_without_waiting_also_triggers_a_commit(ctx):
    """Dithering (moving back and forth, no new best distance to the waypoint) is a stall too."""
    path = ctx.optimal_path
    wp = ctx.waypoints(path, 0)[0]
    w, ag = _agent_at(ctx, 10, None)
    for t in range(2 * CFG.standoff_waits + 1):
        w.turns = t
        w.wait_log.append(False)
        ag._standoff(w, wp)
    assert ag.standoffs == 1 and ag.commit_until > w.turns


def test_commit_mode_never_goes_back_and_waits_when_blocked(ctx):
    path = ctx.optimal_path
    wp = ctx.waypoints(path, 0)[0]
    w, ag = _agent_at(ctx, 10, None)
    ag.commit_until = 10 ** 6
    seen = [ctx.dist(w.pos, wp)]
    while seen[-1] > 0 and len(seen) < 13:
        w.agent_step(ag._greedy(w, wp))
        seen.append(ctx.dist(w.pos, wp))
    assert all(b < a for a, b in zip(seen, seen[1:])), "exact distance to the waypoint must fall every turn"
    # blocked next cell: with the only improving cell occupied, the agent waits instead of wandering
    w, ag = _agent_at(ctx, 10, path[11])
    assert ag._greedy(w, wp) in (None, path[11]) or ctx.dist(ag._greedy(w, wp), wp) < ctx.dist(w.pos, wp) + CFG.wait_cost


def test_detour_is_refused_when_the_tank_cannot_pay(ctx):
    path = ctx.optimal_path
    wp = ctx.waypoints(path, 0)[0]
    w, ag = _agent_at(ctx, 10, path[11])
    w.fuel = 1
    assert not ag._fuel_ok(w, wp, 50)
    w.fuel = 160
    assert ag._fuel_ok(w, wp, 20)


# ------------------------------------------------------------ Part C: paired outcome definition
def test_paired_outcome_thresholds_and_failed_baseline():
    from src.game.paired import paired_cause, paired_outcome
    c = CFG
    assert paired_outcome(c, 125.0, True, 100.0, True) == "win"          # exactly 1.25 x the paired cost
    assert paired_outcome(c, 125.1, True, 100.0, True) == "draw"
    assert paired_outcome(c, 200.0, True, 100.0, True) == "draw"         # exactly 2.0 x
    assert paired_outcome(c, 200.1, True, 100.0, True) == "loss"
    assert paired_outcome(c, 90.0, True, 100.0, True) == "win"           # the rival cannot make a game cheaper, but if it does it is a win
    assert paired_outcome(c, 10.0, False, 100.0, True) == "loss"         # not delivered
    assert paired_outcome(c, 10.0, True, 100.0, False) == "loss"         # baseline failed: loss in both definitions
    assert paired_outcome(c.with_(b1_factor=1.5, b2_factor=3.0), 250.0, True, 100.0, True) == "draw"
    mk = lambda reason, turns, waits: EpisodeResult("loss", reason, 0, turns, 0, waits, 0, 0, 0, 0, None)   # noqa: E731
    from src.sim import EpisodeResult
    assert paired_cause(mk("delivered", 50, 0), "loss", False) == "fuel"        # failed baseline = fuel loss
    assert paired_cause(mk("stranded", 50, 0), "loss", True) == "fuel"
    assert paired_cause(mk("over_budget", 100, 40), "loss", True) == "standoff"
    assert paired_cause(mk("over_budget", 100, 10), "loss", True) == "budget"
    assert paired_cause(mk("delivered", 50, 0), "win", True) is None


def test_paired_baseline_is_the_same_seed_without_rival_and_is_reproducible():
    from src.game.paired import baselines, play_paired
    b1 = baselines(CFG, GameAgent, 0.05, 2)
    b2 = baselines(CFG, GameAgent, 0.05, 2)
    assert [r.cost for r in b1] == [r.cost for r in b2]
    direct = run_episode(CFG, GameAgent, None, 0.05, "eval:0", False, cost_cap=1e12)
    assert direct.cost == b1[0].cost and direct.slips == b1[0].slips
    recs = play_paired(CFG.with_(rival_max_stay=0), GameAgent, 0.0, 2, baselines(CFG, GameAgent, 0.0, 2))
    assert all(r["base_cost"] == 418 and r["base_ok"] for r in recs)           # slip 0, no rival: the plain optimum
    assert all(r["paired"] in ("win", "draw", "loss") and r["absolute"] in ("win", "draw", "loss") for r in recs)


def test_failed_baseline_is_a_fuel_loss_in_both_definitions():
    from src.game.paired import play_paired
    class Dead:                                    # stand-in baseline result: stranded without the rival
        reason, cost = "stranded", 150.0
    recs = play_paired(CFG, GameAgent, 0.2, 1, [Dead()])
    assert recs[0]["paired"] == recs[0]["absolute"] == "loss"
    assert recs[0]["paired_cause"] == recs[0]["absolute_cause"] == "fuel" and not recs[0]["base_ok"]


def test_cost_cap_stops_the_episode_and_defaults_to_b2():
    r = run_episode(CFG0, GameAgent, slip=0.0, with_rival=False, cost_cap=100)
    assert r.reason == "over_budget" and r.cost > 100
    r2 = run_episode(CFG0, GameAgent, slip=0.0, with_rival=False)
    assert r2.reason == "delivered"

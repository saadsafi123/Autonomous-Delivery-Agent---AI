"""Stochastic simulator for full episodes (Part C): slips, the blocker rival, fuel, replanning.  See docs/oel/part_c_rival_game_rules.md.

Turn order: agent moves, then the rival moves. One move = one turn for each.

SLIP SEMANTICS (exact):
  * The agent chooses an intended neighbour among its legal moves (one-way, blocked, affordable fuel, not
    the rival's cell).
  * With probability 1 - slip_probability the intended move happens.
  * With probability slip_probability it SLIPS: the agent instead enters one of the OTHER legal neighbours,
    chosen uniformly at random. That cell's real step cost is paid, its terrain cost is burned as fuel,
    a station refuels, a stop delivers (the physics does not care what was intended).
  * If there is no other legal neighbour the slip cannot happen and the intended move is made.
  * The agent observes the slip afterwards and the planner replans from the new state.
  * Search (Minimax / Alpha-Beta / A*) assumes slip-free moves.

All randomness comes from numpy generators seeded from the CMS IDs (derived_rng), so an episode is reproducible.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from src import config as C
from src.game.alphabeta import alphabeta
from src.game.context import BIG, get_context
from src.game.game import WindowGame
from src.game.minimax import SearchStats


# ------------------------------------------------------------------ the world
class World:
    """Physical state of one episode."""

    def __init__(self, ctx, rival_start, rng, slip, wait_cost, max_stay=0):
        self.ctx, self.rng, self.slip = ctx, rng, slip
        self.wait_cost = wait_cost
        self.pos, self.mask, self.fuel = ctx.problem.initial_state()
        self.rival = tuple(rival_start) if rival_start is not None else None
        self.cost = 0
        self.turns = self.slips = self.waits = 0
        self.wait_log = []                                   # one bool per agent turn: did it wait?
        self.max_stay = max_stay
        self.rival_stay = self.max_stay_seen = 0

    def legal(self):
        """[(next_cell, step_cost, new_fuel)] the agent could physically do now (rival's cell excluded)."""
        ctx = self.ctx
        out = []
        for nxt, cost, terr in ctx.moves0(self.pos, self.mask):
            if nxt == self.rival:
                continue
            if self.fuel is None:
                nf = None
            elif terr > self.fuel:
                continue
            else:
                nf = ctx.capacity if nxt in ctx.stations else self.fuel - terr
            out.append((nxt, cost, nf))
        return out

    def agent_step(self, intended):
        """Apply the agent's intended move (None = wait). Returns 'ok', 'slip', 'wait'."""
        self.turns += 1
        self.wait_log.append(False)
        options = self.legal()
        pick = next((o for o in options if o[0] == intended), None) if intended is not None else None
        if pick is None:                     # None, the current cell, or an illegal/blocked cell = wait
            self.waits += 1
            self.wait_log[-1] = True
            self.cost += self.wait_cost
            return "wait"
        outcome = "ok"
        others = [o for o in options if o[0] != intended]
        if others and self.rng.random() < self.slip:
            pick, outcome = others[int(self.rng.integers(len(others)))], "slip"
            self.slips += 1
        self.pos, self.fuel = pick[0], pick[2]
        self.cost += pick[1]
        self.mask |= self.ctx.bit.get(pick[0], 0)
        return outcome

    def rival_step(self, nxt):
        """Move the rival (nxt = a neighbour), let it stand still (nxt = its own cell) or pass (None).
        Standing still is allowed for at most max_stay consecutive turns; beyond that it is forced to move."""
        if nxt is None:
            return
        legal = [n for n in self.ctx.neighbours(self.rival) if n != self.pos]
        if nxt == self.rival and self.rival_stay < self.max_stay:
            self.rival_stay += 1
            self.max_stay_seen = max(self.max_stay_seen, self.rival_stay)
            return
        if nxt not in legal:                      # over the patience limit (or an illegal wish): take the first legal move
            if not legal:
                return                            # boxed in: forced pass
            nxt = legal[0]
        self.rival, self.rival_stay = nxt, 0

    def delivered_all(self):
        return self.mask == self.ctx.full_mask

    def stranded(self):
        """No affordable move at all, or the tank can reach neither a station nor a stop."""
        ctx = self.ctx
        if self.fuel is not None:
            if not any(self.fuel >= t for _, _, t in ctx.moves0(self.pos, self.mask)):
                return True
        return ctx.is_stranded(self.pos, self.mask, self.fuel)


# ------------------------------------------------------------------ agents
class PlanAgent:
    """Follows an A* plan (src/search/astar.py + own heuristic), replans after every slip.
    Subclasses decide how to pick the next cell toward the current waypoint."""
    name = "plan"

    def __init__(self, ctx, cfg):
        self.ctx, self.cfg = ctx, cfg
        self.replans = self.plan_changes = self.infeasible_replans = 0
        self.nodes = 0
        self.wps = []
        self.next_cells = []

    def reset(self, world):
        self.replans = self.plan_changes = self.infeasible_replans = self.nodes = 0
        self._replan(world, count=False)

    def _replan(self, world, count=True):
        cost, path, _ = self.ctx.plan((world.pos, world.mask, world.fuel), self.cfg.fuel_reserve)
        old = list(self.wps)
        self.path, self.k = path, 0
        self.wps = self.ctx.waypoints(path, world.mask) if path else self._fallback(world)
        if count:
            self.replans += 1
            if old != self.wps:
                self.plan_changes += 1

    def _fallback(self, world):
        """No complete plan exists from here (slips ate the fuel margin): just survive, i.e. head for the
        closest charging station or undelivered stop that the tank can still reach."""
        ctx = self.ctx
        goals = [g for g in list(ctx.stations) + ctx.undelivered(world.mask)
                 if g != world.pos and (world.fuel is None or ctx.dist(world.pos, g) <= world.fuel)]
        return [min(goals, key=lambda g: (ctx.dist(world.pos, g), g))] if goals else []

    def on_slip(self, world):
        self._replan(world)

    def waypoint(self, world):
        """First planned waypoint that still makes sense; replans when the list ran dry or fuel cannot reach it."""
        ctx = self.ctx
        while self.wps and (self.wps[0] == world.pos
                            or (ctx.bit.get(self.wps[0], 0) and world.mask & ctx.bit[self.wps[0]])):
            self.wps.pop(0)
        if (not self.wps and not world.delivered_all()) or (
                self.wps and world.fuel is not None and world.fuel < ctx.dist(world.pos, self.wps[0])):
            self.infeasible_replans += 1
            self._replan(world, count=False)
            while self.wps and self.wps[0] == world.pos:
                self.wps.pop(0)
        return self.wps[0] if self.wps else None

    def choose(self, world):
        raise NotImplementedError


class NaiveAgent(PlanAgent):
    """Baseline: walks the A* path cell by cell and WAITS when the rival stands on the next cell."""
    name = "naive (plan, wait if blocked)"

    def choose(self, world):
        wp = self.waypoint(world)
        if wp is None:
            return None
        # self.k = how far along the plan we are (a plan can revisit a cell, so we cannot search by cell)
        path = self.path
        if not path:                              # no complete plan (see _fallback): wait
            return None
        if self.k + 1 < len(path) and world.pos == path[self.k + 1]:
            self.k += 1
        elif world.pos != path[self.k]:           # pushed off the plan (cannot happen without slips): replan
            self._replan(world, count=False)
            path = self.path
        return path[self.k + 1] if self.k + 1 < len(path) else None


class GameAgent(PlanAgent):
    """Chooses each move by Alpha-Beta search of the window game toward the current waypoint."""
    name = "alpha-beta window game"

    def __init__(self, ctx, cfg, search="alphabeta", ordering="own"):
        super().__init__(ctx, cfg)
        self.search, self.ordering = search, ordering
        self._init_standoff()

    def _init_standoff(self):
        self.avoid = None                  # (cell, until_turn, distance field): rival cell closed during a commit
        self.commit_until = 0              # turn until which the agent follows exact distances instead of searching
        self.best_d, self.best_turn, self.track_wp = float("inf"), 0, None
        self.standoffs = self.detours = self.no_detours = 0

    def reset(self, world):
        super().reset(world)
        self._init_standoff()

    def on_slip(self, world):
        super().on_slip(world)
        self.best_d = float("inf")        # a slip moves us off the route: progress is measured from the new cell

    # ---- standoff handling (Part C) ----
    def _fuel_ok(self, world, wp, d):
        """After a detour of cost d we must still be able to reach a station from the waypoint (as the plan assumed)."""
        if world.fuel is None:
            return True
        after = 0 if wp in self.ctx.stations else min((self.ctx.dist(wp, s) for s in self.ctx.stations), default=0)
        return world.fuel - d >= after

    def _standoff(self, world, wp):
        """Stall rule (Config.standoff_waits = k, 0 = off). The agent is STALLED if in its last 2k turns it waited at
        least k times, or it made no new progress (no new minimum of the exact cost to the waypoint). A stalled agent
        COMMITS for `standoff_hold` turns: it stops searching and takes the move that minimises step cost + exact
        cost to the waypoint (see _greedy), so it cannot dither or wait forever. If the rival stands somewhere that
        matters, its current cell is also closed and the distances avoid it (a detour); if the waypoint cannot be
        reached without that cell (one-way chokepoint) or the tank cannot pay for the detour, there is no detour: the
        agent still commits, waits while the cell is blocked and advances the moment it frees up (the rival's patience
        limit guarantees it does)."""
        k = self.cfg.standoff_waits
        if k <= 0:
            return
        d_now = self.ctx.dist(world.pos, wp)
        if wp != self.track_wp:
            self.track_wp, self.best_d, self.best_turn = wp, d_now, world.turns
        elif d_now < self.best_d:
            self.best_d, self.best_turn = d_now, world.turns
        if self.commit_until > world.turns:
            return
        self.avoid = None
        waited = sum(world.wait_log[-2 * k:]) >= k
        stalled = world.turns - self.best_turn >= 2 * k
        if not (waited or stalled):
            return
        self.standoffs += 1
        self.commit_until = world.turns + self.cfg.standoff_hold
        self.best_turn = world.turns                       # restart the stall clock
        if world.rival is not None:
            field = self.ctx.blocked_field(wp, world.rival)
            if world.pos in field and self._fuel_ok(world, wp, field[world.pos]):
                self.avoid = (world.rival, self.commit_until, field)
                self.detours += 1
            else:
                self.no_detours += 1

    def _greedy(self, world, wp):
        """Commit mode: best legal move by step cost + exact cost to the waypoint; wait if even that is worse than
        waiting one turn. Strictly follows a distance field, so it cannot go back and forth."""
        field = self.avoid[2] if self.avoid else None
        dist = (lambda c: field.get(c, BIG)) if field is not None else (lambda c: self.ctx.dist(c, wp))
        best, best_v = None, None
        for nxt, _, _ in world.legal():
            if self.avoid and nxt == self.avoid[0]:
                continue
            v = self.ctx.stack0.terrain_cost(nxt) + dist(nxt)      # same metric as the distance field (terrain cost)
            if best_v is None or v < best_v:
                best, best_v = nxt, v
        if best is not None and best_v - dist(world.pos) <= self.cfg.wait_cost:      # detour no worse than one wait
            return best
        return None                                          # wait

    def choose(self, world):
        wp = self.waypoint(world)
        if wp is None:
            return None
        self._standoff(world, wp)
        if self.commit_until > world.turns and self.cfg.standoff_waits > 0:
            return self._greedy(world, wp)
        game = WindowGame(self.ctx, self.cfg, world.pos, world.mask, world.fuel, wp, None, ordering=self.ordering)
        rival = world.rival if world.rival in game.cells else None      # a rival outside the window is not in the game
        st = SearchStats()
        root = game.root(world.pos, rival, 0, world.fuel, world.mask, world.rival_stay)
        _, move = alphabeta(game, root, self.cfg.rival_depth, stats=st) if self.search == "alphabeta" else \
            _minimax(game, root, self.cfg.rival_depth, st)
        self.nodes += st.nodes
        return move


def _minimax(game, root, depth, st):
    from src.game.minimax import minimax
    return minimax(game, root, depth, st)


# ------------------------------------------------------------------ the rival
class BlockerRival:
    """MIN player. Inside the agent's window it plays Alpha-Beta (depth = Config.rival_depth plies) on the same
    evaluation, which makes it stand on cells that hurt the agent's best path. Outside the window it walks toward
    the agent's current waypoint (fewest-moves field on the one-way graph)."""
    name = "blocker"

    def __init__(self, ctx, cfg):
        self.ctx, self.cfg = ctx, cfg
        self.nodes = 0

    def choose(self, world, wp):
        if world.rival is None or wp is None:
            return None
        game = WindowGame(self.ctx, self.cfg, world.pos, world.mask, world.fuel, wp, world.rival, ordering="own")
        if world.rival in game.cells:
            st = SearchStats()
            root = game.root(world.pos, world.rival, 1, world.fuel, world.mask, world.rival_stay)
            _, move = alphabeta(game, root, self.cfg.rival_depth, stats=st)
            self.nodes += st.nodes
            return move
        field = self.ctx.distance_field(world.pos)      # walk toward the AGENT (it is the one we want to block)
        cands = [n for n in self.ctx.neighbours(world.rival) if n != world.pos]
        return min(cands, key=lambda n: (field.get(n, 10 ** 9), n), default=None)


# ------------------------------------------------------------------ one episode
@dataclass
class EpisodeResult:
    outcome: str                  # win | draw | loss
    reason: str                   # delivered | over_budget | stranded | timeout
    cost: float
    turns: int
    slips: int
    waits: int
    replans: int
    plan_changes: int
    infeasible_replans: int
    delivered: int
    fuel_left: float | None
    agent_nodes: int = 0
    rival_nodes: int = 0
    min_fuel: float | None = None
    max_stay_seen: int = 0        # longest run of consecutive turns the rival stood still
    detours: int = 0              # standoffs answered with a detour (GameAgent only)
    no_detours: int = 0           # standoffs where no detour existed
    waits_rival_adjacent: int = 0  # waits taken while the rival stood on a neighbouring cell (a physical block)
    standoffs: int = 0            # stall rule firings (GameAgent only)
    trace: list = field(default_factory=list)


STANDOFF_SHARE = 0.30       # a loss with at least this share of the turns spent waiting is a "standoff"


def loss_cause(r):
    """Why a game was lost (None if it was not). Categories fixed before the Part C data, checked in this order:
    fuel     = stranded: the tank cannot reach any station or undelivered stop
    limit    = the hard turn limit Config.max_turns was hit (reason "timeout")
    standoff = waiting turns >= STANDOFF_SHARE of all turns (the agent mostly stood still)
    budget   = cost went over B2 x optimum (delivered or not)
    other    = anything else (should stay empty; it is there so a bug cannot hide)"""
    if r.outcome != "loss":
        return None
    if r.reason == "stranded":
        return "fuel"
    if r.reason == "timeout":
        return "limit"
    if r.turns and r.waits >= STANDOFF_SHARE * r.turns:
        return "standoff"
    if r.reason in ("over_budget", "delivered"):
        return "budget"
    return "other"


def classify(ctx, cfg, cost, delivered_all):
    """win: delivered within B1 x optimum; draw: delivered within B2 x optimum; loss otherwise."""
    if not delivered_all:
        return "loss"
    if cost <= cfg.b1_factor * ctx.optimal_cost:
        return "win"
    return "draw" if cost <= cfg.b2_factor * ctx.optimal_cost else "loss"


def run_episode(cfg, agent_cls=GameAgent, rival_start=None, slip=None, seed_tag="eval:0", with_rival=True,
                trace=False, cost_cap=None, **agent_kw):
    """Play one full episode. The slip RNG is derived from seed_tag, so reruns are identical.
    cost_cap: stop (reason over_budget) once the cost passes it; default B2 x optimum. The paired outcome
    definition (src/game/paired.py) passes max(B2 x paired baseline cost, B2 x optimum)."""
    ctx = get_context(cfg)
    slip = cfg.slip_probability if slip is None else slip
    rng = C.derived_rng(f"slip:{seed_tag}")
    world = World(ctx, rival_start if with_rival else None, rng, slip, cfg.wait_cost, cfg.rival_max_stay)
    agent = agent_cls(ctx, cfg, **agent_kw)
    rival = BlockerRival(ctx, cfg)
    agent.reset(world)
    budget = cfg.b2_factor * ctx.optimal_cost if cost_cap is None else cost_cap
    reason, log = "timeout", []
    min_fuel = world.fuel
    adj_waits = 0
    while world.turns < cfg.max_turns:
        if world.stranded():
            reason = "stranded"
            break
        move = agent.choose(world)
        if (move is None or move == world.pos) and world.rival is not None and world.rival in ctx.neighbours(world.pos):
            adj_waits += 1
        outcome = world.agent_step(move)
        if trace:
            # (cell after the move, rival cell BEFORE its reply, outcome, cost, fuel, intended cell, replans so far, waypoint)
            log.append((world.pos, world.rival, outcome, world.cost, world.fuel, move, agent.replans,
                        agent.wps[0] if agent.wps else None))
        if world.fuel is not None:
            min_fuel = world.fuel if min_fuel is None else min(min_fuel, world.fuel)
        if world.delivered_all():
            reason = "delivered"
            break
        if world.cost > budget:
            reason = "over_budget"
            break
        if outcome == "slip":
            agent.on_slip(world)
        if world.rival is not None:
            wp = agent.waypoint(world)
            world.rival_step(rival.choose(world, wp))
    delivered = world.delivered_all()
    return EpisodeResult(classify(ctx, cfg, world.cost, delivered), reason, world.cost, world.turns, world.slips,
                         world.waits, agent.replans, agent.plan_changes, agent.infeasible_replans,
                         bin(world.mask).count("1"), world.fuel, getattr(agent, "nodes", 0), rival.nodes,
                         min_fuel, world.max_stay_seen, getattr(agent, "detours", 0), getattr(agent, "no_detours", 0), adj_waits,
                         getattr(agent, "standoffs", 0), log)


def rival_start_for(cfg, tag):
    """Seeded rival start: a cell of the no-rival optimal route (not the first 8 moves, not a stop).
    cfg.rival_start overrides it."""
    if cfg.rival_start is not None:
        return tuple(cfg.rival_start)
    ctx = get_context(cfg)
    cells = [c for c in ctx.optimal_path[8:] if c not in ctx.bit]
    return cells[int(C.derived_rng(f"rival_start:{tag}").integers(len(cells)))]

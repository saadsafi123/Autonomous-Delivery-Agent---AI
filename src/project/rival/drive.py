"""One van driving through the city against the rival: the OEL game code (Part C) connected to the fleet.

Reused unchanged from the OEL: WindowGame (7x7 window), Alpha-Beta with our move ordering, the 5-feature evaluation, the slip rule
(World.agent_step), the blocker (BlockerRival) and the stall rule of GameAgent. New here:
  DriveContext  gives those classes the project's city (fixed stations, closures, risk-aware prices) instead of the OEL's three-stop problem
  Van           the OEL World plus a clock, a destination and roadside help
  Driver        plans each drive with api.leg (tank, stations) and REPLANS after every slip; plays the window game when the rival is near

Time: entering a cell takes its terrain cost, waiting takes wait_cost (the OEL's 8). One rival reply follows each move of the van it hunts.
Roadside help (D-23): a van that can no longer reach a station (slips burned its fuel) gets a full tank after HELP_TIME. In the OEL that
ended the game, and at slip 0.20 it ended 23 of 30 games before the rival mattered.
"""
from __future__ import annotations

import heapq
from functools import lru_cache
from types import SimpleNamespace

from src.game.alphabeta import alphabeta
from src.game.context import BIG
from src.game.game import WindowGame
from src.game.minimax import SearchStats
from src.project import api
from src.sim import BlockerRival, GameAgent, World

HELP_TIME = 250.0           # about half a slot: a service car has to come out
CANISTER = 40.0             # emergency fuel on top of the tank: plans never count on it, only slips use it up; refilled at stations
TUNED = {"w_rival": 1.0, "w_fuel": 0.5, "w_mobility": 3.0}     # the chosen row of T1_weight_tuning (D-31, checked by a test)
HUNT = 20                    # rival replies near one van before it gives up (D-24): without it a blocker can hold a van forever


def _reverse_field(ct, target, price, closed, skip=None):
    """{cell: cheapest cost to `target`} by our own reverse Dijkstra; price(cell) = cost of entering it."""
    rev = _reverse_edges(ct)
    f, heap = {target: 0.0}, [(0.0, target)]
    while heap:
        g, v = heapq.heappop(heap)
        if g > f[v]:
            continue
        w = price(v)
        for u in rev[v]:
            if u != skip and g + w < f.get(u, BIG):
                f[u] = g + w
                if u not in closed:                     # nobody drives onto a closed cell
                    heapq.heappush(heap, (g + w, u))
    return f


_REV = {}


def _reverse_edges(ct):
    if id(ct) not in _REV:
        rev = {c: [] for c in ct.cells}
        for c in ct.cells:
            for n in ct.out[c]:
                rev[n].append(c)
        _REV[id(ct)] = rev
    return _REV[id(ct)]


class DriveContext:
    """The part of the OEL GameContext interface that the game, the rival and the stall rule use, for one CostModel.
    As in the OEL, dist() is the plain terrain distance (= fuel), while step costs and field() use the model's prices."""

    def __init__(self, model: api.CostModel, oel_cfg, canister=CANISTER):
        ct = self.ct = api.city(oel_cfg)
        self.model, self.oel_cfg = model, oel_cfg
        self.cells = ct.cells
        self.stations = ct.stations
        self.capacity = None if ct.capacity is None else ct.capacity + canister      # what the van physically holds
        self.bit, self.full_mask, self.stops = {}, 1, ()          # mask 0 all the time: the van never "finishes" inside a drive
        twists = [SimpleNamespace(name="fragile_cargo", bit=0)] if model.fragile else []
        self.stack0 = SimpleNamespace(terrain_cost=lambda c: ct.terrain[c])
        self.problem = SimpleNamespace(stack=SimpleNamespace(grid=ct.grid, twists=twists), initial_state=lambda: (ct.depot, 0, self.capacity))
        self._moves = {c: tuple((n, model.step(ct, n), ct.terrain[n]) for n in ct.out[c] if n not in model.closed) for c in self.cells}
        self._cache = {}

    def moves0(self, cell, mask):
        return self._moves[cell]

    def neighbours(self, cell):
        return tuple(n for n, _, _ in self._moves[cell])

    def undelivered(self, mask):
        return []

    def heur(self, state):
        return 0.0                      # what follows after the waypoint is the same for every move of one search

    def _field(self, kind, target, skip=None):
        key = (kind, target, skip)
        if key not in self._cache:
            if len(self._cache) > 300:
                self._cache.clear()
            price = {"terrain": lambda c: self.ct.terrain[c], "model": lambda c: self.model.step(self.ct, c), "moves": lambda c: 1}[kind]
            self._cache[key] = _reverse_field(self.ct, target, price, self.model.closed, skip)
        return self._cache[key]

    def dist(self, a, b):
        return self._field("terrain", b).get(a, BIG)

    def field(self, target):
        return self._field("model", target)

    def distance_field(self, target):
        return self._field("moves", target)

    def blocked_field(self, target, blocked):
        return self._field("terrain", target, blocked)

    def is_stranded(self, pos, mask, fuel):
        return fuel is not None and fuel < min(self.dist(pos, s) for s in self.stations)


@lru_cache(maxsize=48)
def drive_context(model: api.CostModel, oel_cfg, canister=CANISTER) -> DriveContext:
    return DriveContext(model, oel_cfg, canister)


class Van(World):
    """The OEL World (position, tank, slips, waits, rival rules) with a clock and a destination."""

    def __init__(self, ctx, rng, slip, cfg, pos=None, clock=0.0):
        super().__init__(ctx, None, rng, slip, cfg.wait_cost, cfg.rival_max_stay)
        self.pos = tuple(pos) if pos is not None else self.pos
        self.clock, self.target, self.helps = clock, None, 0

    def move(self, intended, slow=None) -> str:
        """One turn. slow(cell) >= 1 stretches the time of the entered cell (a delay). Returns ok | slip | wait."""
        out = self.agent_step(intended)
        self.clock += self.wait_cost if out == "wait" else self.ctx.ct.terrain[self.pos] * (slow(self.pos) if slow else 1.0)
        return out

    def roadside_help(self):
        """Refill an out-of-reach tank. The lost time counts as cost too."""
        self.fuel = self.ctx.capacity
        self.clock += HELP_TIME
        self.cost += HELP_TIME
        self.helps += 1


class Driver(GameAgent):
    """Follows api.leg to the destination; when the rival is inside the 7x7 window it picks its move by Alpha-Beta (the OEL GameAgent
    search and stall rule). `use_game=False` = the follower that ignores the rival and waits when its next cell is taken."""

    def __init__(self, ctx, cfg, use_game=True):
        super().__init__(ctx, cfg)
        self.use_game, self.cells, self.searches = use_game, [], 0

    def start(self, van, ctx=None, fresh=True):
        """New destination (van.target), or new prices on the way (ctx, fresh=False): plan again."""
        if ctx is not None:
            self.ctx = van.ctx = ctx
        self._init_standoff()
        self._replan(van, count=False, fresh=fresh)

    def _replan(self, van, count=True, fresh=False):
        old = self.wps
        tank = self.ctx.ct.capacity
        planned = van.fuel if tank is None else min(van.fuel, tank)       # a new drive never counts on the canister ...
        lg = api.leg(van.pos, van.target, planned if fresh else van.fuel, self.ctx.model, self.ctx.oel_cfg)      # ... a drive hit by slips may
        if lg.ok:
            self.wps, self.cells = [*lg.via, van.target], lg.cells(van.pos, van.target, self.ctx.model, self.ctx.oel_cfg)
        else:                                               # slips ate the margin: first save the van (closest reachable station)
            near = min(self.ctx.stations, key=lambda s: (self.ctx.dist(van.pos, s), s))
            if near == van.pos:                             # full tank and still no route: drive the direct way, roadside help will be needed
                near = van.target
            self.wps, self.cells = [near], api.path(van.pos, near, self.ctx.model, self.ctx.oel_cfg) or [van.pos]
        if count:
            self.replans += 1
            self.plan_changes += old != self.wps

    def choose(self, van):
        """The next cell (None = wait)."""
        while self.wps and self.wps[0] == van.pos:
            self.wps.pop(0)
        if not self.wps:
            self._replan(van, count=False)
        if van.pos in self.cells:                           # where are we on the planned route?
            self.cells = self.cells[self.cells.index(van.pos):]
        if self.cells[0] != van.pos or (len(self.cells) < 2 and van.pos != van.target):
            self._replan(van, count=False)
        wp = self.wps[0]
        step = self.cells[1] if len(self.cells) > 1 else None
        if not self.use_game or van.rival is None or max(abs(van.rival[0] - van.pos[0]), abs(van.rival[1] - van.pos[1])) > self.cfg.window_size:
            return step
        game = WindowGame(self.ctx, self.cfg, van.pos, 0, van.fuel, wp, None, ordering=self.ordering, dist_field=self.ctx.field(wp))
        if van.rival not in game.cells:
            return step
        self._standoff(van, wp)
        if self.commit_until > van.turns and self.cfg.standoff_waits > 0:
            return self._greedy(van, wp)
        st = SearchStats()
        root = game.root(van.pos, van.rival, 0, van.fuel, 0, van.rival_stay)
        _, move = alphabeta(game, root, self.cfg.rival_depth, stats=st)
        self.nodes += st.nodes
        self.searches += 1
        return move

    def blocked(self, van) -> bool:
        """An interception: the rival stands on the next cell of the van's planned route."""
        return van.rival is not None and len(self.cells) > 1 and self.cells[0] == van.pos and self.cells[1] == van.rival


class Rival(BlockerRival):
    """The OEL blocker, hunting one van at a time. `moves` > 1 during the rival_swarm disruption."""

    def __init__(self, ctx, cfg, pos):
        super().__init__(ctx, cfg)
        self.pos, self.stay, self.left = tuple(pos), 0, HUNT
        self.steps = []                                     # the cells of its last reply (for the animated map)

    @property
    def active(self):
        return self.left > 0

    def reply(self, van, wp, moves=1):
        van.rival, van.rival_stay = self.pos, self.stay
        self.ctx = van.ctx
        if max(abs(self.pos[0] - van.pos[0]), abs(self.pos[1] - van.pos[1])) <= self.cfg.window_size // 2:
            self.left -= 1                                  # one reply of the hunt budget is used up near the van
        self.steps = []
        for _ in range(moves):
            van.rival_step(self.choose(van, wp))
            self.steps.append(van.rival)
        self.pos, self.stay = van.rival, van.rival_stay


def play_drive(cfg, a, b, rival_start, rng, use_game=True, model=api.PLAIN, slip=None, max_turns=600, canister=CANISTER, log=None):
    """One game: drive a -> b. Returns the van and the driver after arrival (or after max_turns).
    log: a list that receives (van cell, rival cell, ok | slip | wait, cost, fuel, intercepted?, replans, next waypoint) per turn (for the dashboard)."""
    ctx = drive_context(model, cfg_key(cfg), canister)
    van = Van(ctx, rng, cfg.slip_probability if slip is None else slip, cfg, pos=a)
    van.target = tuple(b)
    driver = Driver(ctx, cfg, use_game)
    driver.start(van)
    rival = Rival(ctx, cfg, rival_start) if rival_start is not None else None
    hits, was_blocked = 0, False
    while van.pos != van.target and van.turns < max_turns:
        if rival and not rival.active:
            rival = None
        van.rival = rival.pos if rival else None
        if rival:
            van.rival_stay = rival.stay
        if ctx.is_stranded(van.pos, 0, van.fuel):
            van.roadside_help()
            driver._replan(van, count=False)
        move = driver.choose(van)
        now = driver.blocked(van)
        hits, was_blocked = hits + (now and not was_blocked), now
        out = van.move(move)
        if out == "slip" and van.pos != van.target:
            driver.on_slip(van)
        if rival and van.pos != van.target:
            rival.reply(van, driver.wps[0] if driver.wps else van.target)
        if log is not None:
            log.append((van.pos, rival.pos if rival else None, out, van.cost, van.fuel, now, driver.replans, driver.wps[0] if driver.wps else van.target))
    van.interceptions = hits
    return van, driver


def cfg_key(cfg):
    """The city part of a config (fields that change the game but not the map are reset, so contexts are shared)."""
    from src import config as C
    from src.game.context import NON_STRUCTURAL
    base = C.Config()
    return cfg.with_(**{f: getattr(base, f) for f in NON_STRUCTURAL})

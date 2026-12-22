"""The reduced two-player game: a local window around the agent.  Rules and justification: docs/oel/part_c_rival_game_rules.md.

State = (agent_cell, rival_cell, turn, g, fuel, mask, rival_stay)      turn 0 = agent to move (MAX), 1 = rival (MIN)
  * Only cells inside the window can be entered (by either player); real terrain costs, one-way edges,
    blocked cells and the fragile surcharge apply (they come from GameContext.moves0).
  * Neither player may enter the other's cell. The rival may stand still at most Config.rival_max_stay consecutive turns
    (state[6] counts them; 0 = must move); it passes without cost to the counter only if it has no legal move;
    the agent may also WAIT in place (cost Config.wait_cost, no fuel), otherwise a blocker could trap it.
  * The agent moves toward its current WAYPOINT (next delivery or charging station of its plan).
    The game ends when the agent stands on the waypoint, or when the depth limit is reached.
  * Utility (for MAX) = - estimated total remaining cost, see evaluation.py.
  * Fuel is tracked inside the game (burn = terrain cost, refuel at stations) only to feed the fuel feature
    and to forbid moves the tank cannot pay for.

The class exposes the five things a game-search needs: is_max, is_terminal, children, evaluate, root.
"""
from __future__ import annotations

import heapq

from src.game import evaluation as E
from src.game.context import BIG

INF = float("inf")


def manhattan(a, b):
    return abs(a[0] - b[0]) + abs(a[1] - b[1])


class WindowGame:
    def __init__(self, ctx, cfg, center, mask, fuel, waypoint, rival, ordering="own", weights=None,
                 blocked=None, dist_field=None):
        self.ctx, self.cfg = ctx, cfg
        self.mask0, self.waypoint, self.ordering = mask, tuple(waypoint), ordering
        self.w = weights or E.weights_from_config(cfg)
        n = len(ctx.problem.stack.grid)
        size = min(cfg.window_size, n)
        r0 = min(max(center[0] - size // 2, 0), n - size)        # window is size x size, clipped to the grid
        c0 = min(max(center[1] - size // 2, 0), n - size)
        self.bounds = (r0, c0, r0 + size, c0 + size)
        # `blocked` (standoff detour): one cell is closed to both players; `dist_field` = exact costs to the waypoint with it closed
        self.cells = frozenset(c for c in ctx.cells if r0 <= c[0] < r0 + size and c0 <= c[1] < c0 + size
                               and (c != blocked or c == tuple(center)))
        self.dist_field = dist_field
        self._adj = {}
        self.stations = ctx.stations
        self.capacity = ctx.capacity
        # anchor = the window cell to steer for (the waypoint itself if inside the window)
        dist = (lambda c: dist_field.get(c, BIG)) if dist_field is not None else (lambda c: ctx.dist(c, self.waypoint))
        self.d_wp = {c: dist(c) for c in self.cells}                                # exact cost to the waypoint
        if self.waypoint in self.cells:
            self.anchor = self.waypoint
        else:
            self.anchor = min(self.cells, key=lambda c: (self.d_wp[c], c))
        # refuel points: charging stations, plus the LAST undelivered stop (finishing there needs no more fuel).
        # (Part C also counted every undelivered stop; a stop does not refuel, and that made waiting look attractive
        # because moving "used up" fuel margin. See docs/oel/part_c_rival_game_explained.md, Part C.)
        undelivered = ctx.undelivered(mask)
        targets = list(self.stations) + (undelivered if len(undelivered) == 1 else [])
        self.reach = {c: min((ctx.dist(c, t) for t in targets), default=0) for c in self.cells}
        # in-window reverse Dijkstra to the anchor: real costs (with surcharge) and plain terrain costs
        self.dist_true = self._reverse_dijkstra(use_true=True)
        self.dist_terr = self._reverse_dijkstra(use_true=False)
        self.path = self._best_path(center)
        path_cells = self.path[1:] or [self.anchor]
        self.dp = {c: min(manhattan(c, p) for p in path_cells) for c in self.cells}   # distance to our best path
        self.fragile_on = cfg.fragile_enabled and any(
            t.name == "fragile_cargo" and not mask >> t.bit & 1 for t in ctx.problem.stack.twists)
        # R: what is left after the waypoint (identical for every leaf, so it does not change decisions)
        after = mask | ctx.bit.get(self.waypoint, 0)
        self.rest = ctx.heur((self.waypoint, after, self.capacity if self.waypoint in self.stations else fuel))

    # ---- window geometry ----
    def adj(self, cell, mask):
        """Moves (next, step_cost, terrain) from `cell` that stay inside the window."""
        key = (cell, mask)
        a = self._adj.get(key)
        if a is None:
            a = tuple(m for m in self.ctx.moves0(cell, mask) if m[0] in self.cells)
            self._adj[key] = a
        return a

    def _reverse_dijkstra(self, use_true):
        rev = {c: [] for c in self.cells}
        for c in self.cells:
            for n, cost, terr in self.adj(c, self.mask0):
                rev[n].append((c, cost if use_true else terr))
        d, heap = {self.anchor: 0}, [(0, self.anchor)]
        while heap:
            g, v = heapq.heappop(heap)
            if g > d[v]:
                continue
            for u, w in rev[v]:
                if g + w < d.get(u, INF):
                    d[u] = g + w
                    heapq.heappush(heap, (g + w, u))
        return d

    def _best_path(self, start):
        """Our best in-window route to the anchor, following the reverse-Dijkstra field."""
        path, cur = [start], start
        for _ in range(len(self.cells)):
            if cur == self.anchor or cur not in self.dist_true:
                break
            cur = min(self.adj(cur, self.mask0), key=lambda m: (m[1] + self.dist_true.get(m[0], INF), m[0]))[0]
            path.append(cur)
        return path

    # ---- the game interface ----
    def root(self, agent, rival, turn=0, fuel=None, mask=None, stay=0):
        """stay = how many consecutive turns the rival has already stood still (patience counter)."""
        return (tuple(agent), None if rival is None else tuple(rival), turn, 0, fuel,
                self.mask0 if mask is None else mask, stay)

    def is_max(self, state):
        return state[2] == 0

    def is_terminal(self, state):
        return state[0] == self.waypoint

    def children(self, state):
        """[(move, child_state)] in the order given by self.ordering ("default" | "own" | "reverse")."""
        apos, rpos, turn, g, fuel, mask, stay = state
        out = []
        if turn == 0:
            for nxt, cost, terr in self.adj(apos, mask):
                if nxt == rpos:
                    continue
                if fuel is None:
                    nf = None
                elif terr > fuel:
                    continue
                else:
                    nf = self.capacity if nxt in self.stations else fuel - terr
                out.append((nxt, (nxt, rpos, 1, g + cost, nf, mask | self.ctx.bit.get(nxt, 0), stay)))
            # waiting is a legal move (costs wait_cost, burns no fuel): it lets the agent out of a parity dance
            out.append((apos, (apos, rpos, 1, g + self.cfg.wait_cost, fuel, mask, stay)))
        else:
            if rpos is not None:
                for nxt, _, _ in self.adj(rpos, 0):
                    if nxt != apos:
                        out.append((nxt, (apos, nxt, 0, g, fuel, mask, 0)))        # moving resets the patience counter
                if stay < self.cfg.rival_max_stay:               # bounded patience: standing still is a move whose label is its own cell
                    out.append((rpos, (apos, rpos, 0, g, fuel, mask, stay + 1)))
            if not out:                                          # forced pass (no legal move): not a choice, counter unchanged
                out.append((None, (apos, rpos, 0, g, fuel, mask, stay)))
        if self.ordering != "default" and len(out) > 1:
            out.sort(key=self._order_key(turn, apos, g))
            if self.ordering == "reverse":
                out.reverse()
        return out

    def _order_key(self, turn, apos, g):
        """OUR move ordering. Agent: step cost + exact cost to the waypoint from the new cell (the heuristic),
        cheapest first. Rival: the cell closest to our best path first (the blocker's best idea is to stand on it)."""
        if turn == 0:
            return lambda m: m[1][3] - g + self.d_wp.get(m[0], BIG)
        return lambda m: (self.dp.get(m[0], BIG), manhattan(m[0], apos))

    # ---- evaluation ----
    def features(self, state):
        apos, rpos, _, _, fuel, mask, _ = state
        n_moves = sum(1 for m in self.adj(apos, mask) if m[0] != rpos)
        return (self.d_wp.get(apos, BIG),
                E.rival_feature(self.dp, rpos),
                E.fuel_feature(fuel, self.reach.get(apos, 0), self.cfg.fuel_margin),
                max(0.0, self.dist_true.get(apos, 0) - self.dist_terr.get(apos, 0)) if self.fragile_on else 0.0,
                E.mobility_feature(n_moves))

    def cost_estimate(self, state):
        g = state[3]
        if self.is_terminal(state):
            return g + self.rest
        return g + self.rest + sum(w * f for w, f in zip(self.w.as_tuple(), self.features(state)))

    def evaluate(self, state):
        """Utility for MAX = minus the estimated total remaining cost."""
        return -self.cost_estimate(state)

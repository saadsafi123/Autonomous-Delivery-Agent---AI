"""The delivery task as ONE search problem.

State  = (position, delivered_bitmask, fuel)      fuel is None when the fuel twist is off.
Goal   = every stop delivered (and standing on the start cell if return_to_depot).
Moves  = ONLY TwistStack.moves, so one-way streets, fuel and fragile cargo all apply automatically.
         The fragile surcharge needs no extra field: it is computed from the delivered bitmask.
Stranded states (cannot refuel or deliver any more) are pruned in successors().
"""
from __future__ import annotations

from collections import deque

from src import config as C
from src.twists.build import build_stack
from src.twists.fuel import make_dead_fn
from src.twists.graph import component

FUEL_NAME = "fuel_limit_with_charging_stations"


class DeliveryProblem:
    def __init__(self, stack, start, stops, return_to_depot=False, dead_fn=None, label=""):
        self.stack, self.start = stack, tuple(start)
        self.stops = tuple(tuple(s) for s in stops)
        self.return_to_depot = return_to_depot
        self.dead_fn = dead_fn
        self.label = label
        self.bit = {s: 1 << i for i, s in enumerate(self.stops)}   # bit i = stops[i] (the twists' contract)
        self.full_mask = (1 << len(self.stops)) - 1
        names = [t.name for t in stack.twists]
        self.fuel_idx = names.index(FUEL_NAME) if FUEL_NAME in names else None
        # only fuel may carry search state; a future stateful twist must be added to the state tuple
        for i, e in enumerate(stack.initial_extras()):
            if e is not None and i != self.fuel_idx:
                raise NotImplementedError(f"twist {names[i]} carries state that DeliveryProblem does not store")

    @classmethod
    def from_config(cls, cfg=None, label="full problem"):
        cfg = cfg or C.DEFAULT
        stack = build_stack(cfg)
        dead = None
        if cfg.fuel_limit:
            dead = make_dead_fn(stack, build_stack(cfg.with_(fuel_limit=False)), cfg)
        return cls(stack, cfg.start, cfg.stops, cfg.return_to_depot, dead, label)

    # ---- the four things every search needs ----
    def initial_state(self):
        fuel = None if self.fuel_idx is None else self.stack.initial_extras()[self.fuel_idx]
        return (self.start, self.bit.get(self.start, 0), fuel)

    def is_goal(self, state):
        pos, mask, _ = state
        return mask == self.full_mask and (not self.return_to_depot or pos == self.start)

    def _extras(self, fuel):
        extras = [None] * len(self.stack.twists)
        if self.fuel_idx is not None:
            extras[self.fuel_idx] = fuel
        return tuple(extras)

    def successors(self, state):
        """List of (next_state, step_cost). Everything comes from TwistStack.moves."""
        pos, mask, fuel = state
        out = []
        for nxt, cost, new_extras in self.stack.moves(pos, self._extras(fuel), mask):
            new_mask = mask | self.bit.get(nxt, 0)
            if self.dead_fn is not None and self.dead_fn(nxt, new_mask, new_extras):
                continue                                   # stranded: can never finish
            new_fuel = None if self.fuel_idx is None else new_extras[self.fuel_idx]
            out.append(((nxt, new_mask, new_fuel), cost))
        return out

    # ---- checking a path independently of the searches ----
    def replay(self, path):
        """Walk `path` (list of cells) through the twist rules. Returns (total_cost, final_state).
        Raises ValueError if some step is illegal (one-way, blocked, out of fuel, stranded...)."""
        state, total = self.initial_state(), 0
        if tuple(path[0]) != self.start:
            raise ValueError("path does not start at the start cell")
        for step, cell in enumerate(path[1:], start=1):
            for nxt, cost in self.successors(state):
                if nxt[0] == tuple(cell):
                    state, total = nxt, total + cost
                    break
            else:
                raise ValueError(f"step {step}: moving to {tuple(cell)} is not allowed from {state[0]}")
        return total, state


# ---------------------------------------------------------------------------------------
# Reduced problems (so DLS / IDS can finish): one stop and a start only N moves away.
# ---------------------------------------------------------------------------------------
def reduced_config(cfg=None, n_moves=8, stop=None):
    """Config for a reduced problem: ONE stop, start placed `n_moves` legal moves from it
    (fewest-moves distance on the one-way graph), fuel rule off (a short trip never needs a
    station, so the fuel twist could not bind). One-way streets and fragile cargo stay on;
    the single stop is the fragile one. The start cell is picked with derived_rng."""
    cfg = cfg or C.DEFAULT
    stop = tuple(stop or cfg.stops[0])
    plain = cfg.with_(stops=(stop,), fragile_stop=stop, fuel_limit=False, return_to_depot=False)
    stack = build_stack(plain)
    cells = component(C.INSTANCE.grid, stop)
    reverse = {c: [] for c in cells}                      # reversed legal-move graph
    ex = stack.initial_extras()
    for c in cells:
        for nxt, _, _ in stack.moves(c, ex, 0):
            reverse[nxt].append(c)
    dist, queue = {stop: 0}, deque([stop])                # BFS from the stop backwards
    while queue:
        v = queue.popleft()
        for u in reverse[v]:
            if u not in dist:
                dist[u] = dist[v] + 1
                queue.append(u)
    ring = sorted(c for c, d in dist.items() if d == n_moves)
    if not ring:
        raise ValueError(f"no cell is exactly {n_moves} moves from {stop}")
    start = ring[int(C.derived_rng(f"reduced:{n_moves}").integers(len(ring)))]
    return plain.with_(start=start)


def reduced_problem(cfg=None, n_moves=8, stop=None):
    rc = reduced_config(cfg, n_moves, stop)
    return DeliveryProblem.from_config(rc, label=f"reduced: 1 stop {rc.stops[0]}, start {rc.start} "
                                                 f"({n_moves} moves away), fuel rule off")

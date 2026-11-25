"""Common interface every twist implements, and the stack that combines them.

A twist can change three things (all three of ours do at least one):
  neighbours()  -> which moves are legal            (transition model)
  step_cost()   -> what a move costs                (cost function)
  init_extra()/next_extra() -> extra state carried by the search (state space), e.g. fuel

The default methods do nothing, so a twist overrides only what it needs.
"""
from src import config as C

PRUNED = object()   # next_extra() returns this when the move is impossible (e.g. out of fuel)


class Twist:
    name = "base"

    def neighbours(self, pos, nbrs, extra):
        """Filter the list of candidate next cells."""
        return nbrs

    def step_cost(self, pos, nxt, cost, extra, delivered=0):
        """Return the (possibly modified) cost of stepping pos -> nxt. `cost` is the running value.

        `delivered` is the bitmask of stops already delivered (bit i = Config.stops[i]). The search
        already carries it in its state, so a twist can read it without enlarging the state."""
        return cost

    def init_extra(self):
        """Initial value of this twist's part of the state (None = stateless)."""
        return None

    def next_extra(self, pos, nxt, terrain_cost, extra):
        """New extra state after the move, or PRUNED if the move is not allowed."""
        return extra


class TwistStack:
    """Base grid rules + a list of twists. Search code only talks to this class."""

    def __init__(self, grid, twists):
        self.grid = grid
        self.twists = list(twists)
        # terrain code -> cost, looked up once
        self.cost_table = {code: C.cost_of(code) for code in C.TERRAIN_NAMES}

    def terrain_cost(self, cell):
        return self.cost_table[int(self.grid[cell[0]][cell[1]])]

    def initial_extras(self):
        return tuple(t.init_extra() for t in self.twists)

    def moves(self, pos, extras, delivered=0):
        """Yield (next_cell, step_cost, new_extras) for every legal move from pos.
        `delivered` = bitmask of delivered stops (bit i = Config.stops[i]) before this move."""
        from src.twists.graph import free_neighbours
        nbrs = free_neighbours(self.grid, pos)
        for t, e in zip(self.twists, extras):
            nbrs = t.neighbours(pos, nbrs, e)
        for nxt in nbrs:
            terrain = self.terrain_cost(nxt)
            cost = terrain
            new = []
            for t, e in zip(self.twists, extras):
                cost = t.step_cost(pos, nxt, cost, e, delivered)
                ne = t.next_extra(pos, nxt, terrain, e)
                if ne is PRUNED:
                    break
                new.append(ne)
            else:                      # no twist vetoed the move
                yield nxt, cost, tuple(new)

    def get(self, name):
        """Return the twist with this name, or None."""
        return next((t for t in self.twists if t.name == name), None)

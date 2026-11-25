"""Twist 1: one-way streets (changes the TRANSITION MODEL).

Some roads (pairs of adjacent free cells) can only be driven in one direction.
We keep a set of FORBIDDEN directed edges: (a, b) in the set means "you may not step a -> b".

Generation (deterministic, seeded by derived_rng("one_way")):
  1. List every undirected pair of adjacent free cells in the start's component.
  2. Shuffle the pairs with the seeded RNG.
  3. One pair at a time pick a direction at random and forbid the opposite one.
     KEEP it only if the whole component is still strongly connected (our own BFS forward and
     backward from the start); otherwise leave that road two-way.
  4. Stop when `fraction` of all pairs are one-way (or the pairs run out).
The ACTUAL fraction achieved is recorded in the returned info and must be reported.

Why strong connectivity (stricter than "stops reachable from start"): after a slip or a replan the
agent can stand on any cell, and with return_to_depot it must get back; strong connectivity means
no cell is ever a trap, so every stop is reachable from everywhere.
"""
from functools import lru_cache

from src import config as C
from src.twists.base import Twist
from src.twists.graph import component, free_neighbours, is_strongly_connected


class OneWayTwist(Twist):
    name = "one_way_streets"

    def __init__(self, forbidden, info=None):
        self.forbidden = frozenset(forbidden)
        self.info = info or {}

    def neighbours(self, pos, nbrs, extra):
        return [n for n in nbrs if (pos, n) not in self.forbidden]


def generate_one_way(grid, start, fraction, tag="one_way"):
    """Return (forbidden_edges, info). Pure function of its arguments + the CMS-ID seed."""
    comp = component(grid, start)
    out = {c: set(free_neighbours(grid, c)) for c in comp}          # forward edges
    rev = {c: set() for c in comp}                                   # reversed edges
    for a, nbs in out.items():
        for b in nbs:
            rev[b].add(a)

    # every undirected pair once, in a fixed (row-major) order, then shuffled by the seeded RNG
    pairs = sorted((a, b) for a in comp for b in out[a] if a < b)
    rng = C.derived_rng(tag)
    order = rng.permutation(len(pairs))
    target = round(fraction * len(pairs))

    forbidden, rejected = set(), 0
    for idx in order:
        if len(forbidden) >= target:
            break
        a, b = pairs[idx]
        if rng.integers(2):                  # random direction: forbid b->a or a->b
            a, b = b, a
        # tentatively forbid b->a (so the road becomes one-way a->b)
        out[b].discard(a)
        rev[a].discard(b)
        if is_strongly_connected(out, rev, start, comp):
            forbidden.add((b, a))
        else:                                # would break connectivity: restore, leave two-way
            out[b].add(a)
            rev[a].add(b)
            rejected += 1

    info = {
        "pairs": len(pairs), "target_fraction": fraction, "target_count": target,
        "oriented": len(forbidden), "rejected": rejected,
        "actual_fraction": len(forbidden) / len(pairs) if pairs else 0.0,
        "component_size": len(comp),
    }
    return frozenset(forbidden), info


@lru_cache(maxsize=16)
def _cached(start, fraction, tag):
    return generate_one_way(C.INSTANCE.grid, start, fraction, tag)


def build_one_way(cfg) -> OneWayTwist:
    # The result does not depend on WHICH cell of the component we call "start" (strong connectivity
    # is the same from every root), so cache on a canonical root. Reduced problems that move the
    # start therefore reuse the same one-way streets instead of regenerating them.
    root = min(component(C.INSTANCE.grid, tuple(cfg.start)))
    forbidden, info = _cached(root, cfg.one_way_fraction, C.tagged("one_way", cfg))
    return OneWayTwist(forbidden, info)

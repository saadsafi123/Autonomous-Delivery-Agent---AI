"""Shared pieces for every search algorithm: Node, SearchResult, caps (Budget) and measurement.

Every algorithm takes `max_nodes` (cap on node EXPANSIONS) and `max_seconds` (wall-clock cap) and
returns a SearchResult whose `status` says why it stopped:
  solved      found a goal
  cap_nodes   hit the node cap       -> reported as "did not finish within cap"
  cap_time    hit the time cap       -> reported as "did not finish within cap"
  cutoff      (DLS) depth limit reached without finding a goal
  no_solution the whole reachable space was searched and no goal exists
  max_depth   (IDS) gave up at its maximum depth
  memory_limit more than `max_stored` nodes had to be held in memory at once
"""
from __future__ import annotations

import time
import tracemalloc
from dataclasses import dataclass, field

DEFAULT_MAX_NODES = 500_000
DEFAULT_MAX_SECONDS = 60.0
CAP_STATUSES = ("cap_nodes", "cap_time")


class Node:
    """One search-tree node: a state plus how we got there."""
    __slots__ = ("state", "parent", "g", "depth")

    def __init__(self, state, parent, g, depth):
        self.state, self.parent, self.g, self.depth = state, parent, g, depth


def path_from(node):
    """Positions from the start to `node` (parent pointers walked backwards)."""
    cells = []
    while node is not None:
        cells.append(node.state[0])
        node = node.parent
    return cells[::-1]


@dataclass
class SearchResult:
    algorithm: str
    status: str
    path: list | None = None            # list of cells (positions), start first
    cost: float | None = None           # total step cost of the path (twists included)
    moves: int | None = None            # number of moves = len(path) - 1
    expanded: int = 0                   # nodes expanded
    generated: int = 0                  # successor states produced by expansions
    runtime: float = 0.0                # seconds (measured without tracemalloc)
    peak_memory_kb: float | None = None  # tracemalloc peak of a second, identical run
    peak_stored: int = 0                # most nodes held at once (frontier + explored, or DFS stack)
    extra: dict = field(default_factory=dict)

    @property
    def solved(self):
        return self.status == "solved"

    @property
    def hit_cap(self):
        return self.status in CAP_STATUSES

    def summary(self):
        c = "-" if self.cost is None else f"{self.cost:g}"
        return (f"{self.algorithm:<7} {self.status:<10} cost={c:<6} moves={self.moves!s:<5} "
                f"expanded={self.expanded:<8} generated={self.generated:<8} {self.runtime:7.2f}s")


class Budget:
    """Node and time caps. `exceeded(expanded)` is asked before every expansion."""

    def __init__(self, max_nodes=DEFAULT_MAX_NODES, max_seconds=DEFAULT_MAX_SECONDS, check_every=64):
        self.max_nodes, self.max_seconds, self.check_every = max_nodes, max_seconds, check_every
        self.t0 = time.perf_counter()

    def elapsed(self):
        return time.perf_counter() - self.t0

    def exceeded(self, expanded):
        if self.max_nodes is not None and expanded >= self.max_nodes:
            return "cap_nodes"
        if self.max_seconds is not None and expanded % self.check_every == 0 and self.elapsed() > self.max_seconds:
            return "cap_time"
        return None


def finish(algorithm, status, budget, expanded, generated, peak_stored, node=None, path=None, cost=None, **extra):
    """Build a SearchResult (path from a Node, or an explicit path + cost)."""
    if node is not None:
        path, cost = path_from(node), node.g
    return SearchResult(algorithm=algorithm, status=status, path=path, cost=cost,
                        moves=None if path is None else len(path) - 1, expanded=expanded,
                        generated=generated, runtime=budget.elapsed(), peak_stored=peak_stored, extra=extra)


def measure(algo, problem, *args, **kwargs):
    """Run `algo` twice: once for time (no tracemalloc, which slows things down) and once under
    tracemalloc for the peak memory. The search is deterministic, so both runs do the same work.
    If the first run stopped on the time cap, the second reuses its expansion count as a node cap."""
    result = algo(problem, *args, **kwargs)
    second = dict(kwargs)
    if result.status == "cap_time":
        second["max_nodes"], second["max_seconds"] = result.expanded, None
    tracemalloc.start()
    try:
        algo(problem, *args, **second)
        result.peak_memory_kb = tracemalloc.get_traced_memory()[1] / 1024
    finally:
        tracemalloc.stop()
    return result

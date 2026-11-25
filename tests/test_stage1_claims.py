"""Locks in the concrete numbers quoted in docs/environment.md so the docs cannot drift from the code."""
import heapq
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src import config as C
from src.twists.build import build_stack
from src.twists.graph import component, free_neighbours
from src.twists.verify import reverse_dists

CFG = C.DEFAULT
BASE = build_stack(CFG.with_(fuel_limit=False))
FULL = build_stack(CFG)


def _dist_from(src):
    ex = BASE.initial_extras()
    d, pq = {src: 0}, [(0, src)]
    while pq:
        g, v = heapq.heappop(pq)
        if g > d[v]:
            continue
        for n, c, _ in BASE.moves(v, ex):
            if g + c < d.get(n, 1e9):
                d[n] = g + c
                heapq.heappush(pq, (g + c, n))
    return d


def test_one_way_example_row_32():
    """A reflex agent at (32,13) sees (32,14) next to it (cost 5) but may not enter it."""
    ow = BASE.get("one_way_streets")
    a, b = (32, 13), (32, 14)
    assert b in free_neighbours(C.INSTANCE.grid, a) and (a, b) in ow.forbidden
    assert BASE.terrain_cost(b) == 5
    assert _dist_from(a)[b] == 80                    # legal route costs 80 instead of 5


def test_one_way_example_next_to_stop_1():
    a, b = (29, 21), (29, 22)
    assert (a, b) in BASE.get("one_way_streets").forbidden
    assert _dist_from(a)[b] == 37 and BASE.terrain_cost(b) == 7


def test_nearest_first_reflex_runs_out_of_fuel():
    cells = component(C.INSTANCE.grid, CFG.start)
    pts = [CFG.start, *CFG.stops]
    d = reverse_dists(BASE, pts, cells)               # d[t][c] = cheapest cost c -> t
    first = min(CFG.stops, key=lambda s: d[s][CFG.start])
    assert first == (27, 23) and d[first][CFG.start] == 128
    left = CFG.fuel_capacity - 128
    assert left == 32
    # every remaining stop is farther than the fuel left, and no station sits on the way for free
    assert all(d[s][first] > left for s in CFG.stops if s != first)
    assert d[(14, 24)][first] == 130


def test_stop_1_to_start_not_symmetric_because_of_one_way():
    cells = component(C.INSTANCE.grid, CFG.start)
    d = reverse_dists(BASE, [CFG.start, (27, 23)], cells)
    assert d[(27, 23)][CFG.start] != d[CFG.start][(27, 23)]       # 128 vs 139

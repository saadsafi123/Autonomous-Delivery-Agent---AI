"""Task 3: the Bayesian network. Structure = our design (D-7); every probability table = COUNTED from simulated runs (D-8).

    weather --------------+-----------------+
    rush_hour ------> congestion ------> delay
    public_event ---------+                 ^
                          driver_fatigue ---+

Why these arrows: rush hour, an event and bad weather each fill the streets (three independent causes of one effect, which is what makes
"explaining away" visible); a jam, bad weather and a tired driver each make a van late. An event does not delay a van by itself, only
through the jam it causes, so there is no arrow public_event -> delay.
"""
from __future__ import annotations

from functools import lru_cache

import numpy as np

from src.project.risk.world_sim import NODES, STATES, simulate

PARENTS = {"weather": (), "rush_hour": (), "public_event": (), "driver_fatigue": (),
           "congestion": ("weather", "rush_hour", "public_event"), "delay": ("congestion", "weather", "driver_fatigue")}
N_RUNS = 5_000              # the task asks for at least 2,000
COL = {n: i for i, n in enumerate(NODES)}


def count_cpt(data: np.ndarray, node: str, alpha: float = 1.0):
    """P(node | parents) by counting. Returns (table, counts); axes = parents in PARENTS order, then the node.
    alpha is added to every count (Laplace), so a parent combination that never occurred gives a uniform row, not 0/0."""
    shape = [len(STATES[p]) for p in PARENTS[node]] + [len(STATES[node])]
    counts = np.zeros(shape, dtype=int)
    for row in data:
        counts[tuple(row[COL[p]] for p in PARENTS[node]) + (row[COL[node]],)] += 1
    smoothed = counts + alpha
    return smoothed / smoothed.sum(axis=-1, keepdims=True), counts


class Network:
    def __init__(self, data: np.ndarray, alpha: float = 1.0):
        self.n_runs = len(data)
        self.cpt, self.counts = {}, {}
        for node in NODES:
            self.cpt[node], self.counts[node] = count_cpt(data, node, alpha)

    def sample(self, rng, n: int) -> np.ndarray:
        """n draws from the network itself (prior / forward sampling), parents before children. (n, 6) int array."""
        out = np.empty((n, len(NODES)), dtype=np.int8)
        for node in NODES:                                          # NODES is already in topological order
            rows = self.cpt[node][tuple(out[:, COL[p]] for p in PARENTS[node])] if PARENTS[node] else np.tile(self.cpt[node], (n, 1))
            u = rng.random(n)
            out[:, COL[node]] = (u[:, None] > np.cumsum(rows, axis=1)[:, :-1]).sum(axis=1)
        return out

    def rows(self, node):
        """[(parent state names, counts, probabilities)] for the printed table."""
        t, k = self.cpt[node], self.counts[node]
        return [(tuple(STATES[p][i] for p, i in zip(PARENTS[node], idx)), k[idx], t[idx]) for idx in np.ndindex(t.shape[:-1])]


@lru_cache(maxsize=4)
def learned(n_runs: int = N_RUNS, tag: str = "main") -> Network:
    return Network(simulate(n_runs, tag))

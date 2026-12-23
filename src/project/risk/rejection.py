"""Rejection sampling, written from scratch: draw complete samples from the network (parents first), throw away every sample that
contradicts the evidence, and use the share of the target state among the samples that are left."""
from __future__ import annotations

import time
from dataclasses import dataclass

import numpy as np

from src.project.risk.network import COL, Network
from src.project.risk.world_sim import STATES


@dataclass
class Estimate:
    p: float                # estimate of P(target = state | evidence); nan if every sample was rejected
    drawn: int
    accepted: int
    seconds: float

    @property
    def std_error(self):
        return float(np.sqrt(self.p * (1 - self.p) / self.accepted)) if self.accepted else float("nan")


def rejection_sample(net: Network, target: str, state: str, evidence: dict, n: int, rng) -> Estimate:
    t0 = time.perf_counter()
    s = net.sample(rng, n)
    keep = np.ones(n, dtype=bool)
    for node, value in evidence.items():
        keep &= s[:, COL[node]] == STATES[node].index(value)
    accepted = int(keep.sum())
    hits = int((s[keep, COL[target]] == STATES[target].index(state)).sum())
    return Estimate(hits / accepted if accepted else float("nan"), n, accepted, time.perf_counter() - t0)

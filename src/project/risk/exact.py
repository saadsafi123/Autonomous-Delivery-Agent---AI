"""Exact inference with pgmpy (allowed by the task for building the network and for exact answers only). The tables are ours."""
from __future__ import annotations

import logging
from functools import lru_cache

import numpy as np

from src.project.risk.network import PARENTS, Network, learned
from src.project.risk.world_sim import NODES, STATES

logging.getLogger("pgmpy").setLevel(logging.ERROR)


def build_model(net: Network):
    from pgmpy.factors.discrete import TabularCPD
    from pgmpy.models import DiscreteBayesianNetwork
    m = DiscreteBayesianNetwork([(p, n) for n in NODES for p in PARENTS[n]])
    for node in NODES:
        t = net.cpt[node]
        values = np.moveaxis(t, -1, 0).reshape(t.shape[-1], -1)       # pgmpy wants one column per parent combination, last parent fastest
        ps = list(PARENTS[node])
        m.add_cpds(TabularCPD(node, t.shape[-1], values, evidence=ps or None, evidence_card=[len(STATES[p]) for p in ps] or None,
                              state_names={v: list(STATES[v]) for v in [node, *ps]}))
    if not m.check_model():
        raise ValueError("inconsistent network")
    return m


class Exact:
    def __init__(self, net: Network):
        from pgmpy.inference import VariableElimination
        self.engine, self._cache = VariableElimination(build_model(net)), {}

    def query(self, target: str, evidence: dict) -> dict:
        """{state: P(target = state | evidence)}; evidence = {node: state name}."""
        key = (target, tuple(sorted(evidence.items())))
        if key not in self._cache:
            f = self.engine.query([target], evidence=dict(evidence) or None, show_progress=False)
            self._cache[key] = {s: float(f.get_value(**{target: s})) for s in STATES[target]}
        return dict(self._cache[key])


@lru_cache(maxsize=1)
def engine() -> Exact:
    """The project's network (tables counted from N_RUNS runs), ready for queries."""
    return Exact(learned())


def p_delay(**evidence) -> float:
    return engine().query("delay", evidence)["yes"]

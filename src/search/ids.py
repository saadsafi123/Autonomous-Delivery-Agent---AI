"""Iterative-deepening search (from scratch): run depth-limited search with limit 0, 1, 2, ...

Finds the solution with the FEWEST MOVES (like BFS) but keeps only the current path in memory.
Repeated states are avoided by checking the CURRENT PATH only (path cycle check), not a global
closed set, so memory is O(branching x depth) however large the state space is. The price is
time: shallow levels are re-searched in every iteration, and without a closed set the same
state can be reached again by different paths, so IDS can expand far more nodes than A*.
Caps are cumulative over all iterations.
"""
from src.search.common import DEFAULT_MAX_NODES, DEFAULT_MAX_SECONDS, Budget, finish
from src.search.dfs_dls import Counters, depth_limited


def ids(problem, max_depth=200, max_nodes=DEFAULT_MAX_NODES, max_seconds=DEFAULT_MAX_SECONDS, max_stored=None):
    budget, ctr = Budget(max_nodes, max_seconds), Counters()
    per_iteration = []                                   # (limit, expansions in that pass)
    for limit in range(max_depth + 1):
        before = ctr.expanded
        out = depth_limited(problem, limit, budget, ctr, path_check=True, max_stored=max_stored)
        per_iteration.append((limit, ctr.expanded - before))
        if out[0] == "solved":
            return finish("IDS", "solved", budget, ctr.expanded, ctr.generated, ctr.peak_stored,
                          path=[s[0] for s in out[1]], cost=out[2], depth=limit, iterations=per_iteration)
        if out[0] == "exhausted":                        # finite space fully searched, no goal
            return finish("IDS", "no_solution", budget, ctr.expanded, ctr.generated, ctr.peak_stored,
                          iterations=per_iteration)
        if out[0] in ("cap_nodes", "cap_time", "memory_limit"):
            return finish("IDS", out[0], budget, ctr.expanded, ctr.generated, ctr.peak_stored,
                          depth=limit, iterations=per_iteration)
    return finish("IDS", "max_depth", budget, ctr.expanded, ctr.generated, ctr.peak_stored,
                  iterations=per_iteration)

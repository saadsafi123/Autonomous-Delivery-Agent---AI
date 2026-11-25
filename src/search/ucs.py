"""Uniform-cost search (from scratch): expand the node with the smallest path cost g.

With positive step costs it returns the cheapest path. The goal test is done when a node is
EXPANDED (popped), not generated, because only then is its g final. A dict of the best g
found per state replaces a closed set: a worse duplicate is simply skipped.
"""
import heapq
import itertools

from src.search.common import DEFAULT_MAX_NODES, DEFAULT_MAX_SECONDS, Budget, Node, finish


def ucs(problem, max_nodes=DEFAULT_MAX_NODES, max_seconds=DEFAULT_MAX_SECONDS, max_stored=None):
    budget = Budget(max_nodes, max_seconds)
    init = problem.initial_state()
    tie = itertools.count()                      # FIFO tie-break => deterministic
    best = {init: 0}
    heap = [(0, next(tie), Node(init, None, 0, 0))]
    expanded = generated = peak = 0
    while heap:
        g, _, node = heapq.heappop(heap)
        if g > best[node.state]:
            continue                             # stale entry: a cheaper way to this state was found
        if problem.is_goal(node.state):
            return finish("UCS", "solved", budget, expanded, generated, peak, node=node)
        status = budget.exceeded(expanded)
        if status:
            return finish("UCS", status, budget, expanded, generated, peak)
        expanded += 1
        for state, cost in problem.successors(node.state):
            generated += 1
            ng = g + cost
            if ng < best.get(state, float("inf")):
                best[state] = ng
                heapq.heappush(heap, (ng, next(tie), Node(state, node, ng, node.depth + 1)))
        peak = max(peak, len(best))
        if max_stored is not None and peak > max_stored:
            return finish("UCS", "memory_limit", budget, expanded, generated, peak)
    return finish("UCS", "no_solution", budget, expanded, generated, peak)

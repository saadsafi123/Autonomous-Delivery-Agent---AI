"""Greedy best-first search (from scratch): expand the node with the smallest h only.

Ignores the cost already paid, so it is fast but NOT optimal and not even guaranteed to find a
cheap path. A closed set of seen states stops loops; a state is never re-opened.
"""
import heapq
import itertools

from src.search.common import DEFAULT_MAX_NODES, DEFAULT_MAX_SECONDS, Budget, Node, finish


def greedy(problem, h, max_nodes=DEFAULT_MAX_NODES, max_seconds=DEFAULT_MAX_SECONDS, max_stored=None):
    budget = Budget(max_nodes, max_seconds)
    init = problem.initial_state()
    tie = itertools.count()
    seen = {init}
    heap = [(h(init), next(tie), Node(init, None, 0, 0))]
    expanded = generated = peak = 0
    while heap:
        _, _, node = heapq.heappop(heap)
        if problem.is_goal(node.state):
            return finish("Greedy", "solved", budget, expanded, generated, peak, node=node)
        status = budget.exceeded(expanded)
        if status:
            return finish("Greedy", status, budget, expanded, generated, peak)
        expanded += 1
        for state, cost in problem.successors(node.state):
            generated += 1
            if state in seen:
                continue
            seen.add(state)
            heapq.heappush(heap, (h(state), next(tie), Node(state, node, node.g + cost, node.depth + 1)))
        peak = max(peak, len(seen))
        if max_stored is not None and peak > max_stored:
            return finish("Greedy", "memory_limit", budget, expanded, generated, peak)
    return finish("Greedy", "no_solution", budget, expanded, generated, peak)

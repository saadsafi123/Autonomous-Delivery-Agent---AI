"""A* search (from scratch): expand the node with the smallest f = g + h.

`h` is passed in as a function h(state) -> number (see src/heuristics.py). With an ADMISSIBLE h the first goal popped is optimal. We keep the
best g per state and re-open a state if a cheaper path to it appears, so A* stays correct even
if h were not consistent.

weight > 1 gives WEIGHTED A* (f = g + weight * h): usually fewer expansions, but the heuristic is then
effectively inadmissible, so the first goal found can be MORE expensive than the optimum.
`max_stored` is a memory budget in stored nodes (status "memory_limit" when exceeded).
"""
import heapq
import itertools

from src.search.common import DEFAULT_MAX_NODES, DEFAULT_MAX_SECONDS, Budget, Node, finish


def astar(problem, h, max_nodes=DEFAULT_MAX_NODES, max_seconds=DEFAULT_MAX_SECONDS, max_stored=None, weight=1.0):
    budget = Budget(max_nodes, max_seconds)
    init = problem.initial_state()
    tie = itertools.count()
    best = {init: 0}
    h0 = h(init)
    heap = [(weight * h0, h0, next(tie), Node(init, None, 0, 0))]      # (f, h, tie, node): ties prefer smaller h
    expanded = generated = peak = 0
    while heap:
        f, _, _, node = heapq.heappop(heap)
        if node.g > best[node.state]:
            continue                                           # stale entry
        if problem.is_goal(node.state):
            return finish("A*", "solved", budget, expanded, generated, peak, node=node)
        status = budget.exceeded(expanded)
        if status:
            return finish("A*", status, budget, expanded, generated, peak)
        expanded += 1
        for state, cost in problem.successors(node.state):
            generated += 1
            ng = node.g + cost
            if ng < best.get(state, float("inf")):
                best[state] = ng
                hs = h(state)
                heapq.heappush(heap, (ng + weight * hs, hs, next(tie), Node(state, node, ng, node.depth + 1)))
        peak = max(peak, len(best))
        if max_stored is not None and peak > max_stored:
            return finish("A*", "memory_limit", budget, expanded, generated, peak)
    return finish("A*", "no_solution", budget, expanded, generated, peak)

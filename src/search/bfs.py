"""Breadth-first search (from scratch).

Expands the shallowest node first, so it finds the path with the FEWEST MOVES. That is not the
cheapest path: steps cost 5 to 18 here, BFS ignores costs. Goal test is done when a node is
GENERATED (standard for BFS), a closed set of visited states avoids repeats.
"""
from collections import deque

from src.search.common import DEFAULT_MAX_NODES, DEFAULT_MAX_SECONDS, Budget, Node, finish


def bfs(problem, max_nodes=DEFAULT_MAX_NODES, max_seconds=DEFAULT_MAX_SECONDS, max_stored=None):
    budget = Budget(max_nodes, max_seconds)
    init = problem.initial_state()
    root = Node(init, None, 0, 0)
    expanded = generated = peak = 0
    if problem.is_goal(init):
        return finish("BFS", "solved", budget, 0, 0, 1, node=root)
    visited = {init}
    queue = deque([root])
    while queue:
        status = budget.exceeded(expanded)
        if status:
            return finish("BFS", status, budget, expanded, generated, peak)
        node = queue.popleft()
        expanded += 1
        for state, cost in problem.successors(node.state):
            generated += 1
            if state in visited:
                continue
            visited.add(state)
            child = Node(state, node, node.g + cost, node.depth + 1)
            if problem.is_goal(state):
                return finish("BFS", "solved", budget, expanded, generated, max(peak, len(visited)), node=child)
            queue.append(child)
        peak = max(peak, len(visited))
        if max_stored is not None and peak > max_stored:
            return finish("BFS", "memory_limit", budget, expanded, generated, peak)
    return finish("BFS", "no_solution", budget, expanded, generated, peak)

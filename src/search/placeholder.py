"""PLACEHOLDER heuristic used only to test A* and Greedy in Stage 2.
The real, justified heuristic is designed in Stage 3 (src/heuristics.py).

h(state) = min terrain cost x Manhattan distance to the FARTHEST undelivered stop
(plus the depot, when the agent must return and everything is delivered).

Admissible because every remaining stop must still be reached, a move changes the Manhattan
distance by at most 1, and every move costs at least the cheapest terrain cost (5); the fragile
surcharge and fuel rules only add cost.
"""
from src import config as C

MIN_TERRAIN_COST = min(C.INSTANCE.terrain_cost.values())      # 5 on our instance


def manhattan(a, b):
    return abs(a[0] - b[0]) + abs(a[1] - b[1])


def manhattan_min_cost(problem):
    """Return h(state) -> number for this problem."""
    stops, start, ret = problem.stops, problem.start, problem.return_to_depot

    def h(state):
        pos, mask, _ = state
        targets = [s for i, s in enumerate(stops) if not mask >> i & 1]
        if ret:
            targets.append(start)               # must also end at the depot
        if not targets:
            return 0
        return MIN_TERRAIN_COST * max(manhattan(pos, t) for t in targets)

    return h

"""Depth-limited search (DLS) from scratch, plus the shared depth-first core that IDS reuses.

Depth-first with an explicit stack (no recursion, so no Python recursion limit). `limit` is a
limit on the NUMBER OF MOVES. Cycle check: a successor whose state is already ON THE CURRENT PATH
is skipped (a set of the path's states, O(depth)); there is NO global closed set, so memory stays
proportional to depth x branching, not to the size of the state space.

DLS returns the first goal it meets, which need not be cheap or short.
"""
from src.search.common import DEFAULT_MAX_NODES, DEFAULT_MAX_SECONDS, Budget, finish


class Counters:
    """Totals shared across the iterations of IDS."""
    def __init__(self):
        self.expanded = self.generated = 0
        self.stored = self.peak_stored = 0      # nodes alive: the path + not-yet-visited siblings


def depth_limited(problem, limit, budget, ctr, path_check=True, max_stored=None):
    """One depth-limited depth-first pass.
    Returns ("solved", states, cost) | ("cutoff",) | ("exhausted",) | ("cap_nodes",) | ("cap_time",)
    | ("memory_limit",)."""
    init = problem.initial_state()
    if problem.is_goal(init):
        return ("solved", [init], 0)
    path, step_costs, on_path = [init], [0], {init}
    frames = []                       # frames[i] = [children, next_index] for path[i]
    cutoff, need_expand = False, True
    ctr.stored = 1
    ctr.peak_stored = max(ctr.peak_stored, 1)
    while True:
        if need_expand:
            need_expand = False
            if len(path) - 1 >= limit:                 # at the depth limit: do not expand
                cutoff = True
                on_path.discard(path.pop())
                step_costs.pop()
                ctr.stored -= 1
            else:
                status = budget.exceeded(ctr.expanded)
                if status:
                    return (status,)
                ctr.expanded += 1
                kids = problem.successors(path[-1])
                ctr.generated += len(kids)
                if path_check:
                    kids = [k for k in kids if k[0] not in on_path]
                frames.append([kids, 0])
                ctr.stored += len(kids)
                ctr.peak_stored = max(ctr.peak_stored, ctr.stored)
                if max_stored is not None and ctr.stored > max_stored:
                    return ("memory_limit",)
        # take the next unvisited child of the deepest frame, or backtrack
        while frames:
            frame = frames[-1]
            if frame[1] < len(frame[0]):
                state, cost = frame[0][frame[1]]
                frame[1] += 1
                path.append(state)
                step_costs.append(cost)
                on_path.add(state)
                if problem.is_goal(state):
                    return ("solved", list(path), sum(step_costs))
                need_expand = True
                break
            frames.pop()                               # all children done: drop this node
            on_path.discard(path.pop())
            step_costs.pop()
            ctr.stored -= 1
        else:
            return ("cutoff",) if cutoff else ("exhausted",)


def dls(problem, limit, max_nodes=DEFAULT_MAX_NODES, max_seconds=DEFAULT_MAX_SECONDS, path_check=True,
        max_stored=None):
    budget, ctr = Budget(max_nodes, max_seconds), Counters()
    out = depth_limited(problem, limit, budget, ctr, path_check, max_stored)
    if out[0] == "solved":
        states = out[1]
        return finish("DLS", "solved", budget, ctr.expanded, ctr.generated, ctr.peak_stored,
                      path=[s[0] for s in states], cost=out[2], limit=limit)
    status = {"exhausted": "no_solution"}.get(out[0], out[0])
    return finish("DLS", status, budget, ctr.expanded, ctr.generated, ctr.peak_stored, limit=limit)

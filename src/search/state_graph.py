"""Exhaustive checks of a heuristic on the WHOLE reachable state graph.

explore()           enumerate every reachable state and edge of a DeliveryProblem (BFS).
exact_cost_to_go()  true remaining cost h*(s) of EVERY state in one pass: Dijkstra backwards from all
                    goal states over the reversed edges (our own Dijkstra).
check_heuristic()   admissibility (h <= h* for every state) and consistency
                    (h(s) <= cost(s, s') + h(s') for every edge), counting violations.
cross_check_ucs()   re-derives h* for a sample of states with a forward UCS from that state, to show
                    the backward table can be trusted.
"""
from __future__ import annotations

import heapq
from collections import deque
from dataclasses import dataclass

from src.search.ucs import ucs

EPS = 1e-9


@dataclass
class StateGraph:
    states: list                 # state tuples
    index: dict                  # state -> position in `states`
    adj: list                    # adj[i] = list of (j, step_cost)
    goals: list                  # indices of goal states


def explore(problem, max_states=None):
    init = problem.initial_state()
    states, index, adj, goals = [init], {init: 0}, [], []
    queue, i = deque([0]), 0
    while queue:
        i = queue.popleft()
        s = states[i]
        while len(adj) <= i:
            adj.append(None)
        if problem.is_goal(s):
            goals.append(i)
        edges = []
        for t, cost in problem.successors(s):
            j = index.get(t)
            if j is None:
                if max_states is not None and len(states) >= max_states:
                    raise RuntimeError(f"state graph larger than max_states={max_states}")
                j = index[t] = len(states)
                states.append(t)
                queue.append(j)
            edges.append((j, cost))
        adj[i] = edges
    adj.extend([[]] * (len(states) - len(adj)))
    return StateGraph(states, index, adj, goals)


def exact_cost_to_go(graph):
    """h*(s) for every state (inf if no goal can be reached)."""
    n = len(graph.states)
    rev = [[] for _ in range(n)]
    for i, edges in enumerate(graph.adj):
        for j, c in edges:
            rev[j].append((i, c))
    dist = [float("inf")] * n
    heap = []
    for g in graph.goals:
        dist[g] = 0
        heap.append((0, g))
    heapq.heapify(heap)
    while heap:
        d, v = heapq.heappop(heap)
        if d > dist[v]:
            continue
        for u, c in rev[v]:
            if d + c < dist[u]:
                dist[u] = d + c
                heapq.heappush(heap, (d + c, u))
    return dist


def check_heuristic(graph, h, hstar=None):
    """Return a dict of facts about h on this state graph (see module docstring)."""
    hstar = hstar if hstar is not None else exact_cost_to_go(graph)
    hv = [h(s) for s in graph.states]                      # one evaluation per state
    adm_viol, max_adm, finite, tight = 0, 0.0, 0, 0
    for a, b in zip(hv, hstar):
        if b == float("inf"):
            continue
        finite += 1
        if a > b + EPS:
            adm_viol += 1
            max_adm = max(max_adm, a - b)
        if abs(a - b) <= EPS:
            tight += 1
    cons_viol, max_cons, edges = 0, 0.0, 0
    for i, es in enumerate(graph.adj):
        for j, c in es:
            edges += 1
            gap = hv[i] - c - hv[j]
            if gap > EPS:
                cons_viol += 1
                max_cons = max(max_cons, gap)
    return {"states": len(graph.states), "edges": edges, "states_with_finite_hstar": finite,
            "states_no_completion": len(graph.states) - finite,
            "admissibility_violations": adm_viol, "max_admissibility_violation": max_adm,
            "consistency_violations": cons_viol, "max_consistency_violation": max_cons,
            "h_start": hv[0], "hstar_start": hstar[0],
            "tight_states": tight, "mean_h_over_hstar": _mean_ratio(hv, hstar)}


def _mean_ratio(hv, hstar):
    r = [a / b for a, b in zip(hv, hstar) if 0 < b < float("inf")]
    return sum(r) / len(r) if r else 1.0


def cross_check_ucs(problem, graph, hstar, indices):
    """For each state index, run a forward UCS from it and compare with the backward table.
    Returns the list of (index, forward_cost, backward_cost) that DISAGREE (expected: empty)."""
    bad = []
    for i in indices:
        r = ucs(problem.from_state(graph.states[i]))
        fwd = r.cost if r.solved else float("inf")
        if abs(fwd - hstar[i]) > EPS:
            bad.append((i, fwd, hstar[i]))
    return bad

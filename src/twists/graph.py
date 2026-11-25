"""Tiny graph helpers written from scratch (our own BFS, no networkx).

A graph here is a dict {cell: set_of_cells_you_can_step_to}.
"""
from collections import deque

DIRS = ((1, 0), (-1, 0), (0, 1), (0, -1))
BLOCKED = -1


def free_neighbours(grid, cell):
    """4-neighbours of `cell` that are inside the grid and not blocked (two-way, no twists)."""
    r, c = cell
    rows, cols = len(grid), len(grid[0])
    out = []
    for dr, dc in DIRS:
        a, b = r + dr, c + dc
        if 0 <= a < rows and 0 <= b < cols and grid[a][b] != BLOCKED:
            out.append((a, b))
    return out


def component(grid, start):
    """All free cells connected to `start` ignoring one-way rules (plain BFS)."""
    seen = {start}
    q = deque([start])
    while q:
        cell = q.popleft()
        for nb in free_neighbours(grid, cell):
            if nb not in seen:
                seen.add(nb)
                q.append(nb)
    return seen


def bfs_reach(graph, src):
    """Set of cells reachable from `src` following the directed edges in `graph`."""
    seen = {src}
    q = deque([src])
    while q:
        cell = q.popleft()
        for nb in graph[cell]:
            if nb not in seen:
                seen.add(nb)
                q.append(nb)
    return seen


def is_strongly_connected(out_graph, in_graph, root, nodes):
    """True if every node can reach `root` AND be reached from it.

    One forward BFS (out_graph) + one backward BFS (in_graph = all edges reversed) is enough:
    if root reaches everyone and everyone reaches root, any node can reach any other via root.
    """
    return len(bfs_reach(out_graph, root)) == len(nodes) and len(bfs_reach(in_graph, root)) == len(nodes)

"""Minimax from scratch (depth-limited, no pruning).

Works on any `game` with is_max(state), is_terminal(state), children(state) -> [(move, child)] and
evaluate(state) (utility for MAX).  `depth` counts PLIES (one player's move = 1 ply).
`stats` is a SearchStats; every call of minimax counts as one visited node.
"""
from __future__ import annotations

INF = float("inf")


class SearchStats:
    def __init__(self):
        self.nodes = 0          # nodes visited (one per recursive call)
        self.cutoffs = 0        # alpha-beta only


def minimax(game, state, depth, stats=None):
    """Returns (value, best_move). Ties keep the first move in the generation order."""
    stats = stats if stats is not None else SearchStats()
    stats.nodes += 1
    if depth == 0 or game.is_terminal(state):
        return game.evaluate(state), None
    best_v, best_m = (-INF if game.is_max(state) else INF), None
    for move, child in game.children(state):
        v, _ = minimax(game, child, depth - 1, stats)
        if (v > best_v) if game.is_max(state) else (v < best_v):
            best_v, best_m = v, move
    return best_v, best_m

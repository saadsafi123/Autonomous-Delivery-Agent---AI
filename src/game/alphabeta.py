"""Alpha-Beta pruning from scratch.  Returns the SAME value as minimax; only the number of visited nodes changes.

alpha = best utility MAX can already guarantee on the path to the root, beta = best MIN can guarantee.
When alpha >= beta the rest of this node's children cannot matter, so they are skipped (cutoff).
How many are skipped depends on the order the children are tried in: the game object's `ordering`
("default" = generation order, "own" = our ordering, "reverse" = the worst case) decides it.
"""
from __future__ import annotations

from src.game.minimax import INF, SearchStats


def alphabeta(game, state, depth, alpha=-INF, beta=INF, stats=None):
    stats = stats if stats is not None else SearchStats()
    stats.nodes += 1
    if depth == 0 or game.is_terminal(state):
        return game.evaluate(state), None
    best_m = None
    if game.is_max(state):
        best_v = -INF
        for move, child in game.children(state):
            v, _ = alphabeta(game, child, depth - 1, alpha, beta, stats)
            if v > best_v:
                best_v, best_m = v, move
            alpha = max(alpha, best_v)
            if alpha >= beta:
                stats.cutoffs += 1
                break
    else:
        best_v = INF
        for move, child in game.children(state):
            v, _ = alphabeta(game, child, depth - 1, alpha, beta, stats)
            if v < best_v:
                best_v, best_m = v, move
            beta = min(beta, best_v)
            if alpha >= beta:
                stats.cutoffs += 1
                break
    return best_v, best_m

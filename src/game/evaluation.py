"""Our own evaluation function for the window game (Part C).  Justification of every feature: docs/oel/part_c_rival_game_rules.md.

A leaf position is valued as a COST estimate (what the agent still expects to pay), and the game utility is
its negative, so the agent is MAX (wants high utility = low cost) and the rival is MIN:

    cost(leaf) = g + R + w_h*f_heuristic + w_r*f_rival + w_f*f_fuel + w_fr*f_fragile + w_m*f_mobility

  g            cost already paid inside the window (real step costs, fragile surcharge included)
  R            cost of everything after the current waypoint (own heuristic; the same for every leaf of one search)
  f_heuristic  exact cheapest terrain cost from the agent's cell to the waypoint (own heuristic tables)
  f_rival      max(0, 4 - d), d = Manhattan distance from the rival to the closest cell of the agent's best in-window path
  f_fuel       max(0, margin - (fuel - cost to the nearest station/undelivered stop))   (0 when the fuel twist is off)
  f_fragile    surcharge still ahead on the best in-window path to the anchor (0 once the fragile parcel is delivered)
  f_mobility   max(0, 3 - number of legal moves from the agent's cell)  (dead ends are where a blocker traps us)

Weights come from Config (w_heuristic, w_rival, w_fuel, w_fragile, w_mobility); nothing is hard-coded here.
"""
from __future__ import annotations

from dataclasses import dataclass

FEATURES = ("heuristic", "rival", "fuel", "fragile", "mobility")
RIVAL_RANGE = 4          # the rival only matters when within this many cells of our path
MOBILITY_TARGET = 3      # we like at least this many exits


@dataclass(frozen=True)
class Weights:
    heuristic: float = 1.0
    rival: float = 0.0
    fuel: float = 0.5
    fragile: float = 1.0
    mobility: float = 3.0

    def as_tuple(self):
        return (self.heuristic, self.rival, self.fuel, self.fragile, self.mobility)


def weights_from_config(cfg) -> Weights:
    """Evaluation weights are read from the ONE config, so a live change reruns everything."""
    return Weights(cfg.w_heuristic, cfg.w_rival, cfg.w_fuel, cfg.w_fragile, cfg.w_mobility)


def rival_feature(dp, rival):
    if rival is None:
        return 0.0
    return max(0.0, RIVAL_RANGE - dp.get(rival, RIVAL_RANGE))


def fuel_feature(fuel, reach, margin):
    if fuel is None:
        return 0.0
    return max(0.0, margin - (fuel - reach))


def mobility_feature(n_moves):
    return max(0, MOBILITY_TARGET - n_moves)

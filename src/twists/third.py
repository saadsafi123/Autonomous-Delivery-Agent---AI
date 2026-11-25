"""Third twist: PLACEHOLDER HOOK (disabled by default, `Config.third_twist=False`).

The group's third twist is still waiting for instructor approval. This class has exactly the same
interface as the two real twists (see base.Twist), so plugging the twist in later means editing
ONLY this file:

  neighbours(pos, nbrs, extra)            -> filter/extend legal moves        (transition model)
  step_cost(pos, nxt, cost, extra)        -> change the cost of a move        (cost function)
  init_extra() / next_extra(...)          -> carry extra search state         (state space)
                                             return PRUNED to forbid a move

Then, if the twist needs parameters, add them to Config and read them in build_third().
Keep the rule that every twist must change state space, cost or transitions, not just the UI.
"""
from src.twists.base import Twist


class ThirdTwist(Twist):
    name = "third_twist"
    # Inherits the do-nothing defaults from Twist: enabling it today changes nothing.


def build_third(cfg) -> ThirdTwist:
    return ThirdTwist()

# Environment classification and agent type (instance b4af44b6)

Group: Saad Safi (466810) | Muhammad Aitazaz Ahsan (457366) | Ehtisham Ahmed (486682) | Hina Mehboob (465967)

## 1. Classification

| Property | Our answer | Why (specific to our instance) |
|---|---|---|
| Observable | **Fully observable** | The agent sees the whole map, every one-way flag, every station, its own fuel gauge, the delivered set and the blocker's position. Our assigned twists are one-way streets and fuel, neither of which hides information. (If fog had been assigned, the answer would be partially observable.) |
| Deterministic vs stochastic | **Stochastic** | A move slips with probability 0.20, so the cell we end up in is not fixed by the action. A slipped agent really ENTERS another neighbour, pays that cell's cost and burns that cell's terrain cost in fuel (once; a station still refuels, a stop still delivers), so the fuel level after an action is uncertain too: we burn fuel and usually end up farther from the goal. On top of that the blocker's moves are a second source of unpredictability, which is *strategic* (an opponent), not random. |
| Episodic vs sequential | **Sequential** | Fuel carries over from move to move: spending 128 fuel reaching stop (27,23) leaves 32, and that decides whether the next leg is possible at all. One-way streets also make early moves constrain later ones: entering the wrong side of a one-way pair can cost an 80-unit detour (the edge (32,13) to (32,14) costs 5 on the map but 80 by legal route in plain terrain cost). The delivered set is also state that persists. |
| Static vs dynamic | **Static while the agent thinks, changing between turns (turn-based)** | Nothing changes while we compute: the game alternates moves with the blocker. But the blocker changes the world on its own turn (it can stand where our plan needs to go), and a slip changes our position, so a plan made earlier can become invalid. That is why we replan. We call it *semi-dynamic*: the world does not move during deliberation, but plans go stale after every turn. |
| Discrete vs continuous | **Discrete** | 34x34 cells, four actions, integer costs (5, 7, 8, 9), integer fuel (0 to 160) and discrete turns. The state `(position, delivered set, fuel)` is finite (at most 858 x 8 x 161 = 1,105,104 states, 239,919 reachable in practice). |
| Single vs multi-agent | **Multi-agent, competitive** | The blocker (search depth 5) is a second agent whose goal conflicts with ours. That is why Part C uses Minimax and Alpha-Beta and why we need an evaluation function. The slip is not an agent; it is chance. |

The overall label: **fully observable, stochastic, sequential, semi-dynamic, discrete, competitive multi-agent.**

## 2. Which agent type fits

**Utility-based**, with a goal-based planner inside it.

- A pure goal-based agent only asks "have all parcels been delivered?" (yes or no). Our problem has many ways to reach the goal with very different quality: the best full-twist plan costs 418 (407 if fuel were unlimited), other legal plans cost much more, plans that leave 3 fuel left vs 40, routes that pass through the blocker's reach. We have to trade cost, fuel slack and risk from the rival against each other, which needs a numeric utility (negative total cost plus weighted terms in the evaluation function).
- Part B is goal-based search (BFS, UCS, A*...) that finds a goal state with minimum cost. Part C adds the utility: the evaluation function ranks game positions against the blocker, and under slips we use expected cost and replanning.

## 3. Why a simple reflex agent fails

A simple reflex agent maps the current percept straight to an action (for example "step to the neighbouring cell that is closest to the nearest stop"). It has no memory of what was delivered, no model of fuel, and no look-ahead. It fails on our instance in three concrete ways (all three are checked in `tests/test_stage1_claims.py`):

1. **One-way street trap.** A reflex agent standing at (32,13) sees (32,14) next to it (cost 5) and wants to step east. That edge is forbidden. The legal route to (32,14) costs 80 (plain terrain cost, as are the other examples in this list). Near the first stop, the edge (29,21) to (29,22) looks like a cost-7 step toward stop (27,23) but costs 37 legally. A reflex rule that looks only at neighbours keeps choosing illegal or very expensive moves because it cannot see the one-way structure two steps ahead.
2. **Running out of fuel.** "Always go to the nearest undelivered stop" reaches (27,23) at a fuel burn of 128 (fuel = terrain cost) and leaves 32 fuel (tank 160). The next leg to (14,24) burns 130, so the tank is empty about a quarter of the way there, far from any charging station. The agent needed to detour through a station first (the best plan does exactly this and costs 418 with all three twists; 359 with fragile cargo off). A reflex agent has no fuel model, so it cannot know it must go to a station before it is too late.
3. **Slips and the blocker.** After a slip the agent is in an unexpected cell, and when the blocker stands on the route the "next best neighbour" rule has no memory of what it was doing, so it can oscillate. A planning agent keeps the delivered set and fuel as state and simply replans from wherever it is.

## 4. Third twist: fragile cargo (effect on the classification)
The twist changes the **cost function only**, so most answers stay the same: observability (the fragile stop is known), discrete, multi-agent. It strengthens two of them:
- **Sequential:** the cost of a move into mud or ford now depends on whether the fragile stop has been delivered, so the order of deliveries changes what later moves cost. For example with fuel rules on and (27,23) fragile, the optimal order flips so that (27,23) is delivered first (cost 359 with the twist off, 413 with it on).
- **Deterministic part:** the surcharge is a fixed rule (not random), so it does not add stochasticity. Slips remain the only chance element.
It does not hide information and does not make the environment dynamic.

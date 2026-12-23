# Part C explained: the rival, the game search and the slips

Group: Saad Safi (466810) | Muhammad Aitazaz Ahsan (457366) | Ehtisham Ahmed (486682) | Hina Mehboob (465967)

The rules and the reason for every evaluation feature are in [part_c_rival_game_rules.md](part_c_rival_game_rules.md).
This file explains the code, the results and the likely viva questions. Every number below comes from the current files in
`report/tables/` (named in brackets). Regenerate them with `python run_all.py --only c_game,c_diagnose` (about 80 minutes).

## The idea in five lines
1. A* (Part B) plans the whole delivery tour as if nothing goes wrong. We cut the tour into **waypoints**: the next delivery or charging station.
2. Every turn we look only at a **7x7 window** around the agent and play a small two-player game there. The agent (MAX) moves toward the waypoint, the blocker (MIN) moves to hurt it. Minimax and Alpha-Beta look 5 plies ahead.
3. Where the search stops, our **evaluation function** scores the position with 5 weighted features.
4. The **simulator** makes the agent slip 20 % of the time. The search does not know about slips, so after each slip we **replan** with A*.
5. We play 30 seeded games per setting and report win / draw / loss with Wilson 95 % confidence intervals.

## File by file
| File | What it does |
|---|---|
| `src/game/context.py` | Everything that does not change between turns, built once: the delivery problem, legal moves, exact distance tables, remembered A* plans. |
| `src/game/game.py` | `WindowGame`: the small game. Says whose turn it is, which moves exist, when the game ends, and in which order to try the moves (our ordering). |
| `src/game/evaluation.py` | The five features and their weights (the weights live in `Config`). |
| `src/game/minimax.py` | Minimax from scratch: try every move, assume the rival answers with its best move. |
| `src/game/alphabeta.py` | The same result as Minimax, but skips branches that cannot change the answer. |
| `src/sim.py` | The real world: slips, fuel, the rival's moves, replanning, and the two agents we compare. |
| `src/game/paired.py` | The win / draw / loss definition and the 30-game tables. |
| `src/game/game_experiments.py` | Runs the experiments: node counts, weight tuning, slip study, sensitivity tables. |
| `src/game/diagnose.py` | Explains why games are lost and checks every simulated step for wrong cost or fuel. |

The two agents: `GameAgent` picks each move with Alpha-Beta; `NaiveAgent` (our baseline) follows the A* path and waits when the rival is in the way.

**Our move ordering.** Agent: smallest step cost + exact cost to the waypoint first. Rival: the cell closest to the agent's best path first.

## Results

### 1. Pruning (`C_minimax_node_counts`, 24 positions)
| depth | Minimax | Alpha-Beta, default order | Alpha-Beta, our order | worst order |
|---|---|---|---|---|
| 2 | 400 | 299 (25.2 % saved) | 255 (36.3 %) | 386 (3.5 %) |
| 3 | 1,446 | 828 (42.7 %) | 646 (55.3 %) | 1,299 (10.2 %) |
| 4 | 4,821 | 1,750 (63.7 %) | 1,165 (75.8 %) | 3,318 (31.2 %) |
| 5 | 17,044 | 4,321 (74.6 %) | 2,640 (84.5 %) | 10,771 (36.8 %) |

All four return the same game value in every position, as they must.

### 2. Slips (`C_slip_replanning`, `C_slip_fuel_cost`)
Without a rival, 30 runs per row. Planned cost is always 418.

| slip | slips per run | runs that replanned | delivered | real cost if delivered |
|---|---|---|---|---|
| 0 | 0 | 0 % | 100 % | 418 |
| 0.05 | 3.2 | 90 % | 73 % | 506 (+21 %) |
| 0.10 | 7.1 | 97 % | 53 % | 550 (+32 %) |
| **0.20 (ours)** | 9.5 | 100 % | **7 %** | 615 (+47 %) |
| 0.35 and 0.50 | 14.0 / 22.9 | 100 % | 0 % | - |

One slip burns about 13 extra fuel and adds 16 to 19 extra cost. **What the deterministic assumption gets wrong:** the plan leaves the depot with 160 fuel and needs 119 to reach its first station, so only 41 are spare. Two or three slips use that up and the agent is stranded.

### 3. Games against the blocker (`C_paired_outcomes`, `C_game_vs_naive`)
Win = all delivered for at most 1.25 x the cost the same agent pays in the same game **without** the rival. Draw = at most 2 x. Loss = anything else. "Stay" is how many turns in a row the rival may stand still.

| slip | stay | game agent W / D / L | naive follower W / D / L | game agent better / worse |
|---|---|---|---|---|
| 0 | 0 | 30 / 0 / 0 | 30 / 0 / 0 | 0 / 0 |
| 0 | 2 | 12 / 5 / 13 | 12 / 18 / 0 | 0 / 13 |
| 0.05 | 0 | 21 / 0 / 9 | 21 / 0 / 9 | 0 / 0 |
| 0.05 | 2 | 7 / 3 / 20 | 7 / 12 / 11 | 0 / 9 |
| 0.10 | 0 | 13 / 0 / 17 | 13 / 0 / 17 | 0 / 0 |
| 0.10 | 2 | 5 / 1 / 24 | 4 / 6 / 20 | 2 / 5 |
| 0.20 | 0 | 7 / 0 / 23 | 7 / 0 / 23 | 0 / 0 |
| 0.20 | 2 | 1 / 0 / 29 | 1 / 0 / 29 | 0 / 0 |

What this says, plainly:
* **Most losses are fuel, not the rival.** Even with no rival the agent strands in 8 / 16 / 23 of 30 games at slip 0.05 / 0.10 / 0.20.
* **A rival that must keep moving (stay 0) has almost no effect.**
* **Against a patient rival (stay 2) our game agent is worse than the naive follower.** In a one-way corridor there is no way around, so both must wait. The follower simply waits; the game agent sometimes dithers and goes over budget. We did not isolate the exact cause.

### 4. Weight tuning (`C_weight_tuning`, `C_reserve_tuning`)
48 weight sets, 12 tuning games each, on seeds that are not used in the final games. Chosen: rival 0, fuel 0.5, fragile 1, mobility 3 (cost-to-go is fixed at 1). **Be honest here:** almost every tuning game was lost to fuel, and 3 sets tie for best, so the experiment says little about which weights are best. Weight 0 for the rival feature means that feature is switched off in the final agent.

### 5. We changed the win definition, and we say so
First we used fixed budgets (win at most 1.25 x 418). Then we measured games with no fuel limit and no rival at slip 0.20: 0 of 30 met the win budget and 80 % met the draw budget (`C_pure_slip_no_rival`). So that definition measured the slips, not the rival. We switched to the paired definition above **after** seeing this, kept the old one as a second table (`C_absolute_outcomes`), and changed nothing about the agents or the rival.

### 6. Extra studies (not asked for, supporting evidence)
Rival patience, fuel tank size, budget size, price of waiting, and a before / after loss diagnosis (`C_rival_patience`, `C_fuel_capacity_sensitivity`, `C_budget_sensitivity`, `C_wait_cost_study`, `C_diagnosis_*`). In short: a bigger tank (200 or 240) does not give wins at slip 0.20 because the planner stretches its legs to use it; free waiting turns slip-0 results from 12 / 5 / 13 into 13 / 14 / 3.

## Viva questions
**1. What breaks if the slip probability becomes 0.5?** Half the moves go to a random neighbour. With the fuel limit, 0 of 30 runs deliver. Without it, a run needs about 434 slips and 6,259 fuel instead of 323. A* and Minimax both assume moves succeed, so both are wrong; the proper fix is a model with chance (expectimax or an MDP).

**2. Why does pruning save fewer nodes with some move orderings?** Alpha-Beta can skip a branch only after a good move has already been seen. Best move first: many skips (84.5 % at depth 5). Worst move first: few (36.8 %). The answer never changes, only the work.

**3. Why a window instead of the full grid?** The full game has about 240,000 agent states times 860 rival cells. A depth-5 search only sees three agent moves anyway, so a 7x7 window contains everything it can use.

**4. Why may the rival stand still for only 2 turns?** If it could park forever in a one-way corridor, nobody could ever deliver. If it had to move every turn it would be harmless. Two is in between, and it is one field in `Config`.

**5. Does the game search help?** No. It is equal to the naive follower when the rival must move, and worse when the rival is patient. Alpha-Beta itself is correct; a 5-ply local search cannot fix one-way corridors or fuel.

**6. Why do we lose so often at slip 0.20, and what would fix it?** Fuel: 41 spare units on the first leg and about 13 burned per slip. The fix is to plan with a fuel margin for expected slips and more stations on the route. We did not tune this after seeing the results.

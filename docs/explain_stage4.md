# Stage 4 explained: the rival, the game search, slips (Part C)

Rules and justification live in [rival.md](rival.md). This file explains the code file by file, gives the numbers and the viva questions.
Everything below was produced by `python -m src.game.stage4` (about 12 minutes; `--quick` takes 30 s and writes to `report/quick/`).

## The idea in five lines
1. A* (Part B) plans the whole delivery tour assuming nothing goes wrong. We cut it into **waypoints** (the next delivery or charging station).
2. Every turn we look only at a **7x7 window** around the agent and play a small two-player game there: the agent moves toward the waypoint, the blocker moves to hurt it. Minimax / Alpha-Beta look 5 plies ahead.
3. The **evaluation function** scores positions where the search stops (5 features, weights in `Config`).
4. The **simulator** makes the agent slip (20 %). The search does not know about slips, so after each slip we **replan** with A*.
5. We play 30 seeded games per configuration and report win / draw / loss with Wilson confidence intervals.

## File by file

### `src/game/context.py`: shared, built once
`GameContext` holds everything that does not change between turns: the full `DeliveryProblem` (all twists), a second twist stack *without* fuel (`stack0`, cheap move lists), the own heuristic with its exact distance tables, and a memo of A* plans. `moves0(cell, mask)` returns `(next, step cost, terrain cost)` for every legal move, cached. `plan(state)` runs our A* from any state (the replanner). `waypoints(path, mask)` turns a path into the list of cells where something happens (a delivery or a station). `get_context(cfg)` caches one context per *structural* config, so tuning weights or sweeping slip never rebuilds the 4 to 7 s problem (`NON_STRUCTURAL` lists the fields that may change freely). `ReserveFuelTwist` is the optional hedge: a fuel rule that refuses to go below a reserve between stations.

### `src/game/game.py`: `WindowGame`, the reduced game
Built once per agent turn. It cuts the window, runs two small reverse Dijkstras inside it (real cost and terrain cost) to find the agent's **best in-window path**, and precomputes for every window cell: exact cost to the waypoint, distance to our best path, cheapest cost to any refuel/delivery.
The game interface is `is_max`, `is_terminal`, `children`, `evaluate`.
* State = `(agent, rival, turn, g, fuel, mask)`.
* `children` lists legal moves (neither player enters the other's cell, agent may wait, fuel is paid) and **orders** them: `"default"` = generation order, `"own"` = our ordering, `"reverse"` = the worst case (used only to show what bad ordering does).
* **Our move ordering:** the agent tries first the move with the smallest (step cost + exact cost to the waypoint), i.e. the heuristic. The rival tries first the cell closest to our best path, because that is the blocker's best idea.
* `evaluate` = minus the cost estimate (see `evaluation.py`).

### `src/game/evaluation.py`: features and weights
`Weights` + `weights_from_config(cfg)`: the weights are config fields, never constants in the code. Five features, justified in rival.md: heuristic cost, rival distance to our path, fuel margin, fragile exposure, mobility.

### `src/game/minimax.py`, `alphabeta.py`
Textbook recursion written from scratch on the game interface above; they count visited nodes in a `SearchStats`. `depth` counts plies. Alpha-Beta returns exactly the Minimax value; only the node count differs. The code is 20 lines each: read them before the viva.

### `src/sim.py`: the stochastic simulator and the agents
* `World` is the physical truth: position, delivered set, fuel, rival cell, cost. `agent_step(intended)` applies the slip rule (see rival.md section 5) and returns `ok` / `slip` / `wait`.
* `PlanAgent` keeps the A* plan and its waypoints, **replans after every slip** (`on_slip`), and also when the plan runs dry or the tank cannot reach the next waypoint. `GameAgent` picks each move by Alpha-Beta in the window; `NaiveAgent` just follows the A* path and waits when the rival stands on it (our baseline).
* `BlockerRival` plays Alpha-Beta as MIN inside the window and walks toward the agent outside it.
* `run_episode` plays one full game (agent moves, then rival), ends on delivery, stranding, budget B2 or `max_turns`, and `classify` turns the cost into win / draw / loss. `rival_start_for` draws the seeded rival start.

### `src/game/stage4.py`: the experiments
`node_counts`, `tuning`, `games`, `slip_study`, plus Wilson and mean-CI helpers and table/figure writers (all stamped).

## The numbers (full run)

**Pruning** (24 seeded positions, sum of nodes; all four searches return the same value in every position):

| depth | Minimax | AB default order | AB our order | AB worst order |
|---|---|---|---|---|
| 2 | 311 | 257 (17.4 %) | 232 (25.4 %) | 306 (1.6 %) |
| 3 | 1,028 | 693 (32.6 %) | 584 (43.2 %) | 983 (4.4 %) |
| 4 | 2,667 | 1,279 (52.0 %) | 991 (62.8 %) | 2,144 (19.6 %) |
| 5 | 8,604 | 3,140 (63.5 %) | 2,294 (73.3 %) | 6,241 (27.5 %) |

At the rival's depth 5 our ordering saves **73 %** of the nodes (default order 64 %, worst order 28 %). Savings grow with depth. (`report/tables/stage4_nodes.md`, figure `stage4_nodes.png`.)

**Tuning** (48 weight sets, 12 tuning games each, tuning seeds): best weights (w_rival, w_fuel, w_fragile, w_mobility) = (1, 0.5, 1, 0); without the fragile feature the score is 1100 to 1340 vs 1040; mobility = 3 hurts. (`stage4_tuning.md`)

**Games** (30 per row, evaluation seeds, optimum 418, B1 = 522.5, B2 = 836; `stage4_games.md`, `stage4_games.png`):

| configuration | win | draw | loss |
|---|---|---|---|
| alpha-beta vs blocker, slip 0.20 (the instance) | 0 % [0, 11] | 13 % [5, 30] | 87 % [70, 95] |
| alpha-beta vs blocker, slip 0 | 100 % [89, 100] | 0 | 0 |
| naive vs blocker, slip 0 | 100 % [89, 100] | 0 | 0 |
| alpha-beta vs blocker, slip 0.05 | 67 % [49, 81] | 7 % | 27 % [14, 45] |
| naive vs blocker, slip 0.05 | 67 % [49, 81] | 7 % | 27 % |
| alpha-beta vs blocker that may stand still, slip 0 | 40 % [25, 58] | 0 | 60 % [42, 75] |

**What these numbers say, honestly.**
* With the specified blocker (it must move every turn) the rival costs us almost nothing: mean 420 vs 418, 0.2 waits per game. A rival that has to move cannot hold a cell, and waiting 8 units is cheap. So **Alpha-Beta and the naive plan follower give identical results**; the game search did not beat the naive baseline against this rival.
* A blocker that may stand still does hurt (40 % win, 60 % loss): a parked blocker on a one-way chokepoint stops the agent, and neither agent can see a detour outside its window.
* The big effect is **slips**, not the rival (next section).

**Slips** (no rival, 30 runs per row; `stage4_slip.md`, `stage4_slip.png`):

| slip | slips/run | runs with replan | delivered | stranded | real cost if delivered (plan said 418) |
|---|---|---|---|---|---|
| 0 | 0 | 0 % | 100 % | 0 % | 418 |
| 0.05 | 3.2 | 90 % | 73 % | 27 % | 506 (+21 %) |
| 0.10 | 7.1 | 97 % | 53 % | 47 % | 550 (+32 %) |
| 0.20 | 9.5 | 100 % | 7 % | 93 % | 615 (+47 %) |
| 0.35 | 14.0 | 100 % | 0 % | 100 % | none finished |
| 0.50 | 22.9 | 100 % | 0 % | 100 % | none finished |

* **How often replanning triggers:** exactly once per slip (tested), so at 0.20 about 9.5 times per run and every run replans at least once; only about a quarter of the replans actually change the waypoint list.
* **Extra cost:** each slip costs 20 to 30 cost units on average (random neighbour entered + the way back).
* **What the deterministic assumption gets wrong:** (1) cost: the plan promises 418, real runs cost 506 to 615 when they finish; (2) fuel: the optimal plan has only 14 fuel units of slack in total, and one slip burns 15 to 25, so after one or two slips on the first leg the tank can no longer reach any station and the agent is **stranded** (93 % at 0.20). That is why our loss rate at slip 0.20 is 87 %: it is a fuel problem caused by slips, not a rival problem. (3) A fuel reserve (`fuel_reserve = 20`) helps at slip 0.10 (77 % delivered vs 53 %) but costs more and does not fix 0.20.

## Viva questions

**1. What breaks if the slip probability goes to 0.5?**
Half of all moves go to a random neighbour, so the agent makes almost no progress per move (expected extra about 20 to 30 cost units for every slip, 23 slips per run). The fuel plan has 14 units of slack, so the tank runs dry long before the tour ends: in our sweep 0 of 30 runs delivered everything, all 30 were stranded, and every turn is a replan. The deterministic assumption fails twice: A* promises 418 and Minimax assumes each move lands where intended. A fix would be an expectimax / MDP model with chance nodes for the slip, which we did not build (the spec says search assumes deterministic moves).

**2. Why does pruning save fewer nodes with some move orderings?**
Alpha-Beta can only cut a branch when an earlier branch already proved a bound (alpha or beta) that the current branch cannot beat. If the best move is tried first, the bound arrives early and most siblings are cut. If it is tried last, the bound arrives too late and nothing is cut. Our measured depth 5: our ordering 73 % saved, default order 64 %, worst (reversed) order 28 %. The textbook tree in `tests/test_game.py` shows it in 13 vs 11 nodes: order MIN nodes (2,4,6), (14,5,2), (3,12,8) and not one leaf is pruned. The value is the same in every order; only the work changes. With a perfect order the node count falls toward the square root of Minimax (b^(d/2)).

**3. Are Minimax and Alpha-Beta really equal? How do you know?**
Pruning only skips branches that cannot change the root value. We check it on random positions at depths 2 to 5 for default, own and reverse order and with either player to move (`test_minimax_alphabeta_agree_on_many_random_positions`), and `node_counts` asserts `same_value` in every row.

**4. Why a window and why is it a fair model?**
The full game state is about 240 000 agent states x 860 rival cells; depth 5 sees only 3 of our moves, i.e. 3 cells, so a 7x7 window (3 cells each way) loses nothing at that depth for the cells it covers. What it loses is the rival outside the window and later waypoints; A* and the heuristic carry that information.

**5. Why do you need an evaluation function if A* already knows the cost?**
Search stops after 5 plies, long before the stop. At that cut-off the position needs a number. Ours = cost already paid + exact remaining distance (own heuristic) + penalties for things the heuristic cannot see: mud while carrying fragile cargo, low fuel margin, the rival next to our path, dead ends. Tuning showed the fragile feature is the one that matters; w_mobility tuned to 0.

**6. How are wins, draws, losses decided and why Wilson intervals?**
Win = delivered within 1.25 x 418; draw = within 2 x 418; loss otherwise, stranded or timeout. With n = 30 and rates near 0 or 1 the normal interval is wrong (it can leave [0,1]); Wilson stays inside and is accurate for small n. 0 wins out of 30 still has an upper bound of 11 %.

**7. Your game agent equals the naive agent. Is Part C pointless?**
No, but say it straight: against a blocker that must move, waiting 8 units is as good as any detour, so the game search finds nothing better. The Alpha-Beta machinery is correct and effective (73 % pruning), and its advantage would show against a rival that can park (then both fail unless the agent can replan globally around the parked cell, our listed limitation).

**8. What does a slip do to fuel, and why does the simulator burn it?**
The slipped agent really enters a different cell, so it pays that cell's terrain cost in fuel; a station refuels, a stop delivers. Real cars burn fuel when they skid. It is also the dominant failure mode here.

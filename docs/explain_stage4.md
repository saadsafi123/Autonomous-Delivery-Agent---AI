# Stage 4 explained: the rival, the game search, slips (Part C)

Rules and justification live in [rival.md](rival.md). This file explains the code file by file, gives the numbers and the viva questions.
Everything below was produced by `python -m src.game.stage4` (about 24 minutes; `--quick` takes about 80 s and writes to `report/quick/`).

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
* `BlockerRival` plays Alpha-Beta as MIN inside the window and walks toward the agent outside it; `World.rival_step` enforces the patience limit.
* `run_episode` plays one full game (agent moves, then rival), ends on delivery, stranding, budget B2 or `max_turns`, and `classify` turns the cost into win / draw / loss. `rival_start_for` draws the seeded rival start.

### `src/game/stage4.py`: the experiments
`node_counts`, `tuning`, `games`, `slip_study`, plus Wilson and mean-CI helpers and table/figure writers (all stamped).

## What changed in Stage 4b (design fixed before looking at results)

* **Bounded rival patience** (`Config.rival_max_stay`, default 2; 0 = must move; `UNLIMITED_STAY` = may park). The game state has a 7th element, the number of consecutive turns the rival has stood still; `WindowGame.children` offers the "stay" move only while that counter is below the limit and resets it on a move. `World.rival_step` keeps the same counter and forces a move once the limit is hit, so the search and the simulator obey one rule. Tests: the rival never exceeds its limit (limits 0, 1, 2), Minimax and Alpha-Beta still agree with the counter in the state.
* **Fuel reserve as an agent feature**, chosen on tuning seeds (grid 0, 10, 20, 30), evaluated once on evaluation seeds at slip 0, 0.05, 0.10, 0.20. **Loss causes** (`fuel`, `deadlock`, `budget`) in every games table.
* **Sensitivity tables** for the budgets and the tank size (labelled sensitivity; the primary definition stays B1 = 1.25, B2 = 2.0, capacity 160).
* The weights were re-tuned once under the new default rival (announced beforehand). Defaults are now (w_h, w_rival, w_fuel, w_fragile, w_mobility) = (1, 6, 1, 1, 0) and fuel_reserve = 30. Because the default reserve changes plans (a reserve-30 plan costs more than 418 even without slips), tests that assert "cost = 418" use `CFG0`, the same config with reserve 0.

## The numbers (full run, `python -m src.game.stage4`, about 24 minutes)

**Pruning** (24 seeded positions, rival patience 2; all four searches return the same value in every position):

| depth | Minimax | AB default order | AB our order | AB worst order |
|---|---|---|---|---|
| 2 | 400 | 300 (25.0 %) | 255 (36.3 %) | 389 (2.7 %) |
| 3 | 1,446 | 809 (44.1 %) | 629 (56.5 %) | 1,358 (6.1 %) |
| 4 | 4,821 | 1,733 (64.1 %) | 1,152 (76.1 %) | 3,587 (25.6 %) |
| 5 | 17,044 | 4,416 (74.1 %) | 2,639 (84.5 %) | 11,558 (32.2 %) |

(The rival now has an extra "stay" move, so the tree is bigger than in Stage 4 (8,604 at depth 5) and pruning saves more.) `stage4_nodes.md`.

**Does game search help?** (slip 0.20, 30 games, same seeds for both agents, `stage4_patience.md`, figure `stage4_patience.png`)

| reserve | rival patience | naive: win / draw / loss | alpha-beta: win / draw / loss | AB better / worse in games |
|---|---|---|---|---|
| 0 | 0 (must move) | 0 / 13 / 87 % | 0 / 13 / 87 % | 0 / 0 |
| 0 | 2 | 0 / 3 / 97 % | 0 / 3 / 97 % | 0 / 0 |
| 0 | unlimited | 0 / 3 / 97 % | 0 / 3 / 97 % | 0 / 0 |
| 30 | 0 | 0 / 13 / 87 % | 0 / 10 / 90 % | 0 / 1 |
| 30 | 2 | 0 / 3 / 97 % | 0 / 3 / 97 % | 0 / 0 |
| 30 | unlimited | 0 / 0 / 100 % | 0 / 0 / 100 % | 0 / 0 |

**Answer: no, the game search does not help in this setting.** In every one of the six settings the two agents have the same win/draw/loss (confidence intervals are the same width as in any 30-game row, e.g. 0 wins = [0, 11] %), and the alpha-beta agent was better in none of the 180 paired games and worse in one. The reason is that at slip 0.20 the outcome is decided by fuel and by waiting, not by local path choices: 66 to 92 % of the losses are fuel strandings (reserve 0, patience 0 or 2), and with an unlimited-patience rival 79 to 83 % are deadlocks, which neither agent can leave because neither can plan around a parked blocker outside its 7x7 window. Where it might help (slip 0 or 0.05, where the rival is the main obstacle) it still does not: see the robustness table, where the same agent is stuck in deadlocks at slip 0.

**Fuel-aware robustness** (`stage4_robust.md`, `stage4_robust.png`; reserve 30 chosen on tuning seeds; rival patience 2; evaluation seeds):

| slip | reserve | win | draw | loss | losses: fuel / deadlock / budget % | stranded share |
|---|---|---|---|---|---|---|
| 0 | 0 | 40 % [25, 58] | 3 % | 57 % [39, 73] | 0 / 100 / 0 | 0.00 |
| 0 | 30 | 37 % [22, 54] | 7 % | 57 % [39, 73] | 0 / 88 / 12 | 0.00 |
| 0.05 | 0 | 23 % [12, 41] | 3 % | 73 % [56, 86] | 36 / 50 / 14 | 0.27 |
| 0.05 | 30 | 27 % [14, 44] | 7 % | 67 % [49, 81] | 35 / 40 / 25 | 0.23 |
| 0.10 | 0 | 3 % [1, 17] | 13 % | 83 % [66, 93] | 40 / 28 / 32 | 0.33 |
| 0.10 | 30 | 0 % [0, 11] | 7 % | 93 % [79, 98] | 25 / 14 / 61 | 0.23 |
| 0.20 | 0 | 0 % [0, 11] | 3 % | 97 % [83, 99] | 66 / 17 / 17 | 0.63 |
| 0.20 | 30 | 0 % [0, 11] | 3 % | 97 % [83, 99] | 55 / 17 / 28 | 0.53 |

* The reserve does what it is meant to do on one axis: the stranded share falls (0.63 to 0.53 at slip 0.20, 0.33 to 0.23 at 0.10) and the share of fuel losses falls. It does not turn losses into wins: the difference in win rates is inside the confidence intervals everywhere, the mean cost of delivered games rises (e.g. 467 to 553 at slip 0.05) because the reserve plan is longer, and the losses move to the `budget` cause. **The reserve choice on tuning seeds was weak evidence** (all four candidates delivered 0 of 12 tuning games; 30 won only by stranding less), which is why the evaluation shows no clear gain.
* At slip 0 the agent still loses 57 % of games, all of them deadlocks. This is the main failure of the current agent and is not caused by fuel or slips. It is a limitation we did not tune away after seeing it.

**Loss causes elsewhere:** at slip 0.20 with patience 0 the losses are 92 % fuel; with patience 2 they are 66 % fuel, 17 to 21 % deadlock, 14 to 17 % budget; with unlimited patience 79 to 83 % deadlock. So fuel stranding dominates at slip 0.20 unless the rival can park, and patience only shifts the mix.

**Sensitivity: budgets** (`stage4_budgets.md`, not the main result). At slip 0.20 no budget choice matters: 0 to 3 % wins and 97 % losses for every (B1, B2). At slip 0.05, B2 = 3 turns 16 points of losses into draws (loss 67 % to 50 %) and B1 = 2.0 raises wins from 27 % to 33 %. The conclusion that the agent loses most games does not depend on how generous the budget is.

**Sensitivity: fuel capacity** (`stage4_capacity.md`, not the main result, slip 0.20):

| tank | slip-free optimum | A* expansions | setup | reachable states | win / draw / loss (reserve 0) | fuel / deadlock / budget % of losses |
|---|---|---|---|---|---|---|
| 160 | 418 | 3,064 | cached | 239,919 | 0 / 3 / 97 % | 66 / 17 / 17 |
| 200 | 407 | 4,257 | 4.4 s | 406,698 | 0 / 0 / 100 % | 37 / 30 / 33 |
| 240 | 407 | 6,600 | 7.4 s | 605,109 | 0 / 0 / 100 % | 37 / 30 / 33 |

A bigger tank raises the planning cost (the state space and A* expansions grow roughly in proportion to the capacity: 1.7x and 2.5x states, 1.4x and 2.2x expansions) and removes the fuel constraint from the slip-free plan (the optimum falls to 407, the fuel-free cost, so the twist no longer binds). It does **not** produce wins at slip 0.20: fuel losses drop from 66 % to 37 % of losses, but deadlocks and budget overruns take their place (slips alone add about 20 to 25 units each). Budgets are re-based on each tank's own optimum (407 for 200 and 240).

**Slips without a rival** (`stage4_slip.md`, reserve 0 rows): slip 0.05: 70 % delivered, real cost 483 (+16 %); 0.10: 53 %, 550 (+32 %); 0.20: 3 %, 522 (n = 1 delivered); 0.35 and 0.5: none delivered. With reserve 30: slip 0.10: 80 % delivered at cost 610 (+46 %); slip 0.20: 20 % delivered at 1,074 (+157 %). Replanning triggers exactly once per slip (tested) and about a quarter to a third of the replans change the waypoint list.

## Viva questions

**1. What breaks if the slip probability goes to 0.5?**
Half of all moves land in a random neighbour, 23 slips per run, each costing 15 to 25 fuel units and a way back. The plan has 14 units of slack, so every run is stranded (0 of 30 delivered at 0.35 and at 0.5). Both A* (promises 418) and Minimax (each move lands where intended) are wrong. A fix is a stochastic model (expectimax or an MDP with chance nodes), not built because the spec says the search assumes deterministic moves.

**2. Why does pruning save fewer nodes with some move orderings?**
Alpha-Beta can only cut when an earlier sibling has already proved a bound the current branch cannot beat. Best move first: bound arrives early, most siblings are cut. Best move last: nothing is cut. Measured at depth 5: our ordering 84.5 %, default 74.1 %, worst (reversed) 32.2 %. The textbook tree in the tests shows it with 13 versus 11 nodes. The value never changes, only the work.

**3. Why bounded patience? Why not "must move" or "may park forever"?**
A rival that parks forever on a one-way chokepoint makes the delivery impossible for any agent: that is a property of the map and tells us nothing about agent quality (our stress row with unlimited patience: 79 to 83 % of losses are deadlocks). A must-move rival is nearly harmless, because waiting one turn gets past it (Stage 4: mean cost 420 vs 418). Patience 2 sits between: the rival can delay the agent by up to two turns per stop but cannot hold the cell, so the delay is real and finite. The limit is a config field, identical in search and simulator. Note the honest outcome: even this finite delay produces many deadlocks in our agent.

**4. Does the game search help?**
No: same win/draw/loss as the naive plan-follower in all six settings, better in none of 180 paired games. In this instance the result is decided by fuel (slips) and by waiting for a rival, and a 5-ply window search over local moves does not change either. The Alpha-Beta implementation itself is sound (same value as Minimax, 84.5 % pruning at depth 5); the limitation is what the agent can do with it.

**5. Why does fuel stranding dominate losses?**
The optimal plan has 14 spare units over a 418 tour, and a slip burns 15 to 25. After one or two early slips the tank cannot reach any station, and replanning cannot recreate fuel. At slip 0.20 fuel strandings are 66 to 92 % of losses (patience 0 or 2). A reserve cuts the stranded share (0.63 to 0.53) but pays for it in cost, and a bigger tank (200, 240) cuts the fuel share of losses to 37 % but then deadlock and budget losses remain.

**6. What would you change to win at slip 0.20?**
(a) Plan with the slip in the model: an MDP or expectimax with a fuel margin that depends on how many slips are likely, instead of a fixed reserve. (b) Plan fuel stops conservatively from the start, e.g. choose routes through more stations even at higher cost; a reserve of 30 tried this and traded strandings for cost. (c) Make the agent rival-aware at the plan level: replan A* with the rival's cell blocked after a few waits, which is what removes our deadlocks. (d) Redefine the budgets relative to the expected cost under slip rather than the slip-free optimum (the budget sensitivity shows this alone does not rescue slip 0.20: 97 % losses for every budget in the grid). None of these were tried or tuned after seeing results.

**7. Why do you report losses by cause?**
A loss rate alone hides why. With the same 97 % loss the causes differ: 66 % fuel at patience 2, 79 % deadlock at unlimited patience. The cause points to the fix: fuel needs a model of slip, deadlock needs rival-aware replanning. The causes are defined before the runs (fuel = stranded; deadlock = at least half the turns spent waiting; budget = everything else).

**8. Are Minimax and Alpha-Beta really equal, with the patience counter in the state?**
Yes: tested on random positions at depths 2 to 5 for the three orderings, with either player to move, with stay limits 0, 1, 2 and unlimited and with counters 0 and 1 (`test_minimax_alphabeta_agree_with_patience_counter`). Pruning only skips branches that cannot change the root value, and the counter is part of the state, so identical states have identical values.

**9. How are wins, draws, losses decided and why Wilson intervals?**
Win = delivered within 1.25 x 418; draw = within 2 x 418; loss otherwise, stranded or out of turns. With n = 30 and rates near 0 or 1 the normal interval fails (it can leave [0, 1]); Wilson does not. 0 wins of 30 still allows up to 11 %.

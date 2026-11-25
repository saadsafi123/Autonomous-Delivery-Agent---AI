# The rival and the reduced game (Part C)

Group stamp: see `python -m src.config`. Code: `src/game/` (game, evaluation, minimax, alphabeta, context, stage4) and `src/sim.py`.

## 1. Who the rival is

The instance gives the rival type **blocker**, search depth **5**. The script does not give a start cell or movement rules, so we define them (like the twists, derived from the CMS IDs).

* **Moves:** one cell per turn on the same grid, 4-neighbours, same blocked cells, same one-way streets as the agent. It may stand still for a bounded number of consecutive turns (patience, below).
* **Cells:** neither player may enter the other's cell. A rival standing on a cell is a movable wall.
* **Start:** `Config.rival_start`. If it is `None` (default) every game draws a start with `derived_rng("rival_start:<tag>:<game>")` from the cells of the no-rival optimal route (not the first 8 moves, not a stop). So the blocker starts "in the way" and every game is different but reproducible. Set `rival_start=(r, c)` to fix it live.
* **Goal:** it maximises the agent's cost (zero-sum). It never delivers anything and has no fuel limit.
* **Turn order:** agent moves (slip applied), then the rival moves.
* **Depth:** `Config.rival_depth` = 5 plies. The agent searches the same depth, so neither side out-thinks the other by horizon alone.
* **Inside the window** the rival plays Alpha-Beta on the same evaluation function (it is MIN). **Outside the window** it walks toward the agent along the fewest-moves path (BFS field on the one-way graph) until the agent is inside its window.
* **Bounded patience (`Config.rival_max_stay`, default 2).** The rival may stay on a cell for at most this many CONSECUTIVE turns, then it must move. `0` = must move every turn; `UNLIMITED_STAY` (10^6) = may park forever. **Why bounded:** a blocker that parks forever creates unavoidable deadlock at one-way chokepoints, which no agent can solve (it is a property of the map, not of the agent), while a must-move rival is nearly harmless (waiting one turn gets past it: mean cost 420 vs 418 in Stage 4). Bounded patience produces real, finite delays the agent can plan around. The rule is identical in the game search and the simulator: the game state carries a stay counter (`state[6]`, reset to 0 when the rival moves, +1 when it stays, stay move only offered while counter < limit); `World.rival_step` keeps the same counter and forces a move once the limit is reached. A forced pass (no legal move at all) is not a choice and leaves the counter unchanged. The design was fixed before any result was seen.

## 2. The reduced game (why not the full grid)

The full game state is (agent cell, rival cell, delivered set, fuel, turn): about 240 000 agent states x 860 rival cells x 2. Depth-5 search over it per move, hundreds of moves per game, is hopeless in Python, and also pointless: a depth-5 game only sees 3 agent moves. So each turn we cut a **window** (`Config.window_size`, default 7x7, clipped to the grid, centred on the agent) and play the game inside it:

* real terrain costs, blocked cells, one-way edges and the fragile surcharge (all from `TwistStack.moves`);
* both players may only enter window cells; the window is rebuilt around the agent every turn;
* **waypoint** = the next delivery or charging station of the agent's A* plan (src/search/astar.py with our own heuristic). The game ends when the agent stands on it, or at the depth limit;
* the agent may also **wait** (cost `Config.wait_cost`, default 8, one average step, no fuel). Without it a blocker that shuttles between two cells in front of a one-way chokepoint holds the agent forever (we observed exactly this). The cost makes waiting a last resort and avoids standoffs in which both players "wait" for the other;
* fuel is tracked inside the game (burn = terrain cost, refuel at stations), moves the tank cannot pay for are illegal.

**Value.** Utility for MAX (the agent) = minus the estimated total remaining cost, so the agent maximises utility = minimises cost, and the blocker minimises utility = maximises cost. (This is the user-facing "agent minimises, rival maximises" written in textbook MAX/MIN form; `docs/explain_stage4.md` shows both.)

**What is lost by windowing:** the game does not see the rival outside the window, nor the agent's later waypoints. The plan layer (A*) and the evaluation (own heuristic) carry the long-range information.

## 3. The evaluation function (5 features, weights in `Config`)

`cost(leaf) = g + R + w_h f_h + w_r f_r + w_f f_f + w_fr f_fr + w_m f_m`, utility = -cost. `g` = real cost paid inside the window, `R` = own heuristic of what remains after the waypoint (identical for all leaves of a search).

| feature | definition | why it is there | weight (Config) |
|---|---|---|---|
| f_h heuristic cost | exact terrain cost from the agent's cell to the waypoint (own heuristic tables, Part B) | the main progress signal; without it the leaf says nothing about distance | `w_heuristic` = 1 (fixes the scale) |
| f_r rival to path | max(0, 4 - Manhattan distance from the rival to the agent's best in-window path) | a blocker only hurts if it can reach our route; this is an early-warning that costs nothing to compute at a leaf | `w_rival` |
| f_f fuel margin | max(0, `fuel_margin` - (fuel - cheapest cost to any station or undelivered stop)) | our fuel plan has only 14 spare units; a leaf that is cheap but leaves no way to refuel is worse than it looks | `w_fuel` |
| f_fr fragile exposure | surcharge still ahead on the best in-window path (real cost minus terrain cost), 0 once the fragile parcel is delivered | the heuristic ignores the x2 on mud/ford, so the window must add it back or the agent drives through mud while carrying the fragile cargo | `w_fragile` |
| f_m mobility | max(0, 3 - number of exits from the agent's cell) | a blocker traps us in dead ends and one-way pockets; few exits means one rival move can cost us a lot | `w_mobility` |

All five are different from the textbook "material count" style functions: three of them (fragile, fuel, rival to path) exist only because of our twists and rival.

**Tuning** (`python -m src.game.stage4 --only tuning`): grid over w_rival {0,1,3,6}, w_fuel {0,0.5,1}, w_fragile {0,1}, w_mobility {0,3} = 48 weight sets, 12 games each on the **tuning seeds** `tune:g`, with the instance's slip 0.20, the blocker with the default patience 2, and fuel reserve 0 (the reserve is chosen afterwards, section 5). (Stage 4 first tried slip 0 and switched to slip 0.20 before choosing weights; Stage 4b repeated the tuning once under the new default rival, as announced in advance.) Objective, lower is better: a game that delivers everything scores its cost capped at B2 x optimum; a game that does not scores B2 x optimum + 200 per undelivered stop. The same 12 games are used for every weight set (common random numbers). Ties are broken by a rule fixed in advance: fewer losses, then more active features, then grid order. The final games use different seeds `eval:g`. Table: `report/tables/stage4_tuning.md`.

Result (Stage 4b): the best set is (w_rival, w_fuel, w_fragile, w_mobility) = **(6, 1, 1, 0)**, objective 1286. **Read this result with care:** with patience 2 and slip 0.20 every weight set loses all 12 tuning games (delivered = 0 for every row), so the objective only separates sets by how many stops they delivered before failing and the differences are small (1286 for the best, up to about 1340 for the worst). The clear patterns are: w_fragile = 1 beats 0, w_mobility = 3 is worse than 0. The rival and fuel weights are weakly determined; the winning values should not be read as a strong finding. (Stage 4, with a must-move rival, had selected (1, 0.5, 1, 0).) Defaults in `src/config.py`: (w_heuristic, w_rival, w_fuel, w_fragile, w_mobility) = (1, 6, 1, 1, 0); `report/tables/stage4_tuning_best.json` holds the winning row and a test checks the config matches it. The mobility feature stays implemented but is off after tuning.

## 4. Games and outcomes

* optimum = cost of the no-rival, slip-free A* plan = **418**.
* **win:** every stop delivered with total cost <= B1 = 1.25 x 418 = 522.5; **draw:** delivered, cost <= B2 = 2 x 418 = 836; **loss:** over B2, stranded (fuel gone and no station/stop reachable), or not finished in `max_turns`. B1, B2 are `Config.b1_factor`, `b2_factor`. Cost includes slip detours and waiting.
* 30 games per configuration, seeds `eval:0..29`, win/draw/loss with 95 % Wilson intervals.

## 5. Slips in the simulator (src/sim.py)

The agent picks an intended neighbour. With probability 1 - 0.20 it goes there. With probability 0.20 it **slips**: it enters one of the OTHER legal neighbours (one-way, not blocked, tank can pay, not the rival's cell) chosen uniformly. It pays that cell's real cost, burns that cell's terrain cost in fuel, a station refuels, a stop delivers. If no other legal neighbour exists the slip cannot happen. After a slip the agent observes where it is and **replans with A*** from the new state (delivered set and fuel included). Minimax, Alpha-Beta and A* all assume slip-free moves.

**Fuel reserve (agent feature, `Config.fuel_reserve`).** The replanner looks for a plan that never lets the tank fall below the reserve between stations (`ReserveFuelTwist`), falling back to the plain plan if none is found within 40 000 expansions. **Choice procedure (fixed in advance):** grid {0, 10, 20, 30} evaluated on the TUNING seeds only (slip 0.20, blocker patience 2, tuned weights, same graded objective), ties go to the smaller reserve; the chosen value is then evaluated once on the evaluation seeds at slip 0, 0.05, 0.10, 0.20 against reserve 0 (`stage4_robust.md`). Chosen: **30** (objective 1252.7 vs 1286.0 for 0, 10 and 20, which tie; 0 delivered games in every row, so the choice is driven only by fewer strandings, 33 % vs 50 %). Default in `src/config.py`.

**What the deterministic assumption gets wrong about fuel.** A* and the game search assume every move lands where intended, so they plan for exactly the fuel the route needs. Our optimal plan keeps only 14 spare units over the whole tour, and a slip does not just waste one move: it burns the terrain cost of a random neighbour (about 7) and then the way back, 15 to 25 units per slip. After a slip the planner is correct again (it replans from the real tank), but the lost fuel cannot be recovered, and the nearest station may now be out of reach: the agent is stranded. The plan is optimal for a world without slips and has no robustness margin; the reserve buys margin by making the plan visit stations earlier, at the price of a longer route (reserve 30 plans cost 460+ even without slips).

**Loss causes (fixed in advance, checked in this order):** `fuel` = stranded (the tank cannot reach any station or undelivered stop); `deadlock` = not stranded and at least half of the agent's turns were spent waiting; `budget` = every other loss (over B2 or out of turns). Reported as the percentage of losses per cause in every games table.

## 6. Known limitations (flagged, not hidden)

* At slip 0.20 the instance's fuel plan has almost no slack (14 spare units), so one or two early slips strand the agent (see `report/tables/stage4_slip.md`). B1 and B2 are fixed multiples of the SLIP-FREE optimum, so at slip 0.20 wins are rare by construction (sensitivity tables relax this without changing the primary definition).
* Against the default blocker (patience 2) our agent gets deadlocked even without slips: at slip 0, 57 % of games are lost and all of those losses are deadlocks (reserve 0; 88 % with reserve 30) (`stage4_robust.md`). The agent waits at a cost of 8 per turn while the rival oscillates; the 5-ply search sees no better option and the A* layer ignores the rival, so nothing breaks the standoff. We report this as measured and did not tune the wait cost or the horizon afterwards.
* Game search did not beat the naive plan-follower in any configuration (`stage4_patience.md`).
* The rival's start and movement outside the window are our definitions; the instructor's script gives neither.

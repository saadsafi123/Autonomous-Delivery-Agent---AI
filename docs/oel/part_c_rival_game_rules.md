# The rival and the reduced game (Part C)

Group stamp: see `python -m src.config`. Code: `src/game/` (game, evaluation, minimax, alphabeta, context, game_experiments) and `src/sim.py`.

## 1. Who the rival is

The instance gives the rival type **blocker**, search depth **5**. The script does not give a start cell or movement rules, so we define them (like the twists, derived from the CMS IDs).

* **Moves:** one cell per turn on the same grid, 4-neighbours, same blocked cells, same one-way streets as the agent. It may stand still for a bounded number of consecutive turns (patience, below).
* **Cells:** neither player may enter the other's cell. A rival standing on a cell is a movable wall.
* **Start:** `Config.rival_start`. If it is `None` (default) every game draws a start with `derived_rng("rival_start:<tag>:<game>")` from the cells of the no-rival optimal route (not the first 8 moves, not a stop). So the blocker starts "in the way" and every game is different but reproducible. Set `rival_start=(r, c)` to fix it live.
* **Goal:** it maximises the agent's cost (zero-sum). It never delivers anything and has no fuel limit.
* **Turn order:** agent moves (slip applied), then the rival moves.
* **Depth:** `Config.rival_depth` = 5 plies. The agent searches the same depth, so neither side out-thinks the other by horizon alone.
* **Inside the window** the rival plays Alpha-Beta on the same evaluation function (it is MIN). **Outside the window** it walks toward the agent along the fewest-moves path (BFS field on the one-way graph) until the agent is inside its window.
* **Bounded patience (`Config.rival_max_stay`, default 2).** The rival may stay on a cell for at most this many CONSECUTIVE turns, then it must move. `0` = must move every turn; `UNLIMITED_STAY` (10^6) = may park forever. **Why bounded:** a blocker that parks forever creates unavoidable deadlock at one-way chokepoints, which no agent can solve (it is a property of the map, not of the agent), while a must-move rival is nearly harmless (waiting one turn gets past it: mean cost 420 vs 418 in Part C). Bounded patience produces real, finite delays the agent can plan around. The rule is identical in the game search and the simulator: the game state carries a stay counter (`state[6]`, reset to 0 when the rival moves, +1 when it stays, stay move only offered while counter < limit); `World.rival_step` keeps the same counter and forces a move once the limit is reached. A forced pass (no legal move at all) is not a choice and leaves the counter unchanged. The design was fixed before any result was seen.

## 2. The reduced game (why not the full grid)

The full game state is (agent cell, rival cell, delivered set, fuel, turn): about 240 000 agent states x 860 rival cells x 2. Depth-5 search over it per move, hundreds of moves per game, is hopeless in Python, and also pointless: a depth-5 game only sees 3 agent moves. So each turn we cut a **window** (`Config.window_size`, default 7x7, clipped to the grid, centred on the agent) and play the game inside it:

* real terrain costs, blocked cells, one-way edges and the fragile surcharge (all from `TwistStack.moves`);
* both players may only enter window cells; the window is rebuilt around the agent every turn;
* **waypoint** = the next delivery or charging station of the agent's A* plan (src/search/astar.py with our own heuristic). The game ends when the agent stands on it, or at the depth limit;
* the agent may also **wait** (cost `Config.wait_cost`, default 8, one average step, no fuel). Without it a blocker that shuttles between two cells in front of a one-way chokepoint holds the agent forever (we observed exactly this). The cost makes waiting a last resort and avoids standoffs in which both players "wait" for the other;
* fuel is tracked inside the game (burn = terrain cost, refuel at stations), moves the tank cannot pay for are illegal.

**Value.** Utility for MAX (the agent) = minus the estimated total remaining cost, so the agent maximises utility = minimises cost, and the blocker minimises utility = maximises cost. (This is the user-facing "agent minimises, rival maximises" written in textbook MAX/MIN form; `docs/oel/part_c_rival_game_explained.md` shows both.)

**What is lost by windowing:** the game does not see the rival outside the window, nor the agent's later waypoints. The plan layer (A*) and the evaluation (own heuristic) carry the long-range information.

## 3. The evaluation function (5 features, weights in `Config`)

`cost(leaf) = g + R + w_h f_h + w_r f_r + w_f f_f + w_fr f_fr + w_m f_m`, utility = -cost. `g` = real cost paid inside the window, `R` = own heuristic of what remains after the waypoint (identical for all leaves of a search).

| feature | definition | why it is there | weight (Config) |
|---|---|---|---|
| f_h heuristic cost | exact terrain cost from the agent's cell to the waypoint (own heuristic tables, Part B) | the main progress signal; without it the leaf says nothing about distance | `w_heuristic` = 1 (fixes the scale) |
| f_r rival to path | max(0, 4 - Manhattan distance from the rival to the agent's best in-window path) | a blocker only hurts if it can reach our route; this is an early-warning that costs nothing to compute at a leaf | `w_rival` |
| f_f fuel margin | max(0, `fuel_margin` - (fuel - cheapest cost to the nearest charging station)); the last undelivered stop counts too (finishing there needs no more fuel) | our fuel plan has only 14 spare units; a leaf that is cheap but leaves no way to refuel is worse than it looks. (Part C also counted every undelivered stop as a refuel point, which is wrong and made waiting look good; fixed in Part C.) | `w_fuel` |
| f_fr fragile exposure | surcharge still ahead on the best in-window path (real cost minus terrain cost), 0 once the fragile parcel is delivered | the heuristic ignores the x2 on mud/ford, so the window must add it back or the agent drives through mud while carrying the fragile cargo | `w_fragile` |
| f_m mobility | max(0, 3 - number of exits from the agent's cell) | a blocker traps us in dead ends and one-way pockets; few exits means one rival move can cost us a lot | `w_mobility` |

All five are different from the textbook "material count" style functions: three of them (fragile, fuel, rival to path) exist only because of our twists and rival.

**Tuning** (`python -m src.game.game_experiments --only tuning`): grid over w_rival {0,1,3,6}, w_fuel {0,0.5,1}, w_fragile {0,1}, w_mobility {0,3} = 48 weight sets, 12 games each on the **tuning seeds** `tune:g`, with the instance's slip 0.20, the blocker with the default patience 2, and fuel reserve 0 (the reserve is chosen afterwards, section 5). (Part C first tried slip 0 and switched to slip 0.20 before choosing weights; Part C repeated the tuning once under the new default rival, as announced in advance.) Objective, lower is better: a game that delivers everything scores its cost capped at B2 x optimum; a game that does not scores B2 x optimum + 200 per undelivered stop. The same 12 games are used for every weight set (common random numbers). Ties are broken by a rule fixed in advance: fewer losses, then more active features, then grid order. The final games use different seeds `eval:g`. Table: `report/tables/C_weight_tuning.md`.

Result (Part C re-tune, same procedure, after the fixes): best (w_rival, w_fuel, w_fragile, w_mobility) = **(0, 0.5, 1, 3)**, objective 1302.7. **Weakly determined:** every weight set loses all 12 tuning games at slip 0.20 with patience 2, so the objective only separates sets by how many stops they delivered before stranding. w_fragile = 1 beats 0; w_rival = 0 means the rival-to-path feature currently does nothing. Defaults in `src/config.py`: (w_heuristic, w_rival, w_fuel, w_fragile, w_mobility) = (1, 0, 0.5, 1, 3); `report/tables/C_weight_tuning_best.json` holds the winning row and a test checks the config matches it. (Part C picked (1, 0.5, 1, 0) and Part C picked (6, 1, 1, 0); both were chosen with the buggy fuel feature and should not be quoted.)

## 4. Games and outcomes (changed in Part C: PAIRED budgets are the primary definition)

**The primary outcome definition was changed after the Part C diagnosis.** The original definition used ABSOLUTE budgets (B1 = 1.25 x 418, B2 = 2 x 418, where 418 is the slip-free no-rival optimum). Part C showed that this mostly measures the slip, not the rival: with the fuel rule OFF and NO rival only **3 %** of games fit B1 and **80 %** fit B2 at slip 0.20 (median cost 682 against 407), so 0 wins at slip 0.20 is the definition, not the agent. We therefore made PAIRED budgets the primary outcome; the absolute definition is kept as a SECONDARY table computed from the same games. The change was made after seeing the diagnosis, not after seeing which agent it favours; the rival rules, the agent, the weights and the reserve were not touched.

**Paired outcome (primary).** For every seeded game (seeds `eval:0..29`) we also run the same agent with the same seed and the same slip stream WITHOUT the rival (the paired baseline, `src/game/paired.py`). `win` = all stops delivered and cost <= `b1_factor` (1.25) x the paired no-rival cost; `draw` = delivered and cost <= `b2_factor` (2.0) x the paired no-rival cost; `loss` = anything else (not delivered, stranded, or above 2.0 x). If the paired baseline itself does not deliver (stranded without the rival), the game is counted as a loss caused by FUEL under both definitions and listed in the column `baseline failed` (8 / 16 / 23 of 30 games at slip 0.05 / 0.10 / 0.20, 0 at slip 0). Each game is played once, with the cost cap max(2.0 x baseline cost, 2 x 418), so both definitions are decided from the same run. `b1_factor` and `b2_factor` are the same config fields as before.

**Absolute outcome (secondary).** win = delivered within B1 = 522.5, draw = delivered within B2 = 836, loss otherwise (the Part C definition).

**Loss causes (both definitions):** `fuel` = stranded (or failed baseline), `limit` = `max_turns` hit, `standoff` = waiting turns >= 30 % of turns (reported as "standoff / blocked"), `budget` = over the budget of that definition, `other` = anything else (empty).

* 30 games per cell, win/draw/loss with 95 % Wilson intervals. Tables: `report/tables/C_paired_outcomes.md` (primary), `C_absolute_outcomes.md` (secondary), `C_game_vs_naive.md`, figure `C_paired_outcomes.png`.

## 5. Slips in the simulator (src/sim.py)

The agent picks an intended neighbour. With probability 1 - 0.20 it goes there. With probability 0.20 it **slips**: it enters one of the OTHER legal neighbours (one-way, not blocked, tank can pay, not the rival's cell) chosen uniformly. It pays that cell's real cost, burns that cell's terrain cost in fuel, a station refuels, a stop delivers. If no other legal neighbour exists the slip cannot happen. After a slip the agent observes where it is and **replans with A*** from the new state (delivered set and fuel included). Minimax, Alpha-Beta and A* all assume slip-free moves.

**Fuel reserve (agent feature, `Config.fuel_reserve`).** The replanner looks for a plan that never lets the tank fall below the reserve between stations (`ReserveFuelTwist`), falling back to the plain plan if none is found within 40 000 expansions. **Choice procedure (fixed in advance):** grid {0, 20, 40, 60} (Part C; Part C used {0, 10, 20, 30}) evaluated on the TUNING seeds only (slip 0.20, blocker patience 2, tuned weights, same graded objective), ties go to the smaller reserve; the chosen value is then evaluated once on the evaluation seeds at slip 0, 0.05, 0.10, 0.20 against reserve 0 (`C_robustness_by_slip.md`). Part C chose **0** (objective 1291.9 for 0 against 1302.7 to 1336.0 for 20, 40, 60: with the corrected reserve rule no margin helped on the tuning games). Default in `src/config.py`. Two defects of the Part C reserve were fixed: it exempted the move entering a station (a 'reserve 30' plan could arrive with 3 units), and when no plan with the margin existed it silently fell back to reserve 0; it now applies on arrival, is waived once the tank is already below it, and relaxes along R, 2R/3, R/3, 0.

**What the deterministic assumption gets wrong about fuel.** A* and the game search assume every move lands where intended, so they plan for exactly the fuel the route needs. Our optimal plan keeps only 14 spare units over the whole tour, and a slip does not just waste one move: it burns the terrain cost of a random neighbour (about 7) and then the way back, about 13 units per slip (measured 12.8 to 13.7, `C_slip_fuel_cost.md`). After a slip the planner is correct again (it replans from the real tank), but the lost fuel cannot be recovered, and the nearest station may now be out of reach: the agent is stranded. The plan is optimal for a world without slips and has no robustness margin; the reserve buys margin by making the plan visit stations earlier, at the price of a longer route (reserve 30 plans cost 460+ even without slips).

**Loss causes (Part C definition, fixed in advance, checked in this order):** `fuel` = stranded (the tank cannot reach any station or undelivered stop); `limit` = hard turn limit `max_turns` reached; `standoff` = waiting turns >= 30 % of all turns; `budget` = cost over B2; `other` = anything else (empty). Reported as the percentage of losses per cause in every games table. (Part C used `deadlock` with a 50 % threshold; its numbers are superseded.)

**Stall rule (Part C).** `Config.standoff_waits` k = 3 (0 = off) and `standoff_hold` = 10: the agent is stalled if it waited >= k times in its last 2k turns or made no new minimum of the exact cost to the waypoint in 2k turns. A stalled agent commits for `standoff_hold` turns: it takes the legal move minimising terrain cost + exact cost to the waypoint (waiting only if every move is worse than one wait), so it cannot dither and advances the moment a cell frees up. If the rival stands in the way its cell is closed and distances avoid it (detour) when the tank can still reach a station after the detour; at a one-way chokepoint there is no detour and it waits (the rival's patience limit makes it leave).

**Price of waiting.** `wait_cost` = 8 per waiting turn is added to the cost that B1/B2 are measured on. Part C showed this is the dominant reason for the stay-2 losses (43 to 57 % of the cost of those games is waiting; with wait cost 0, 19 of 30 slip-0 games are wins instead of 11). It is kept as the primary definition and reported as a sensitivity (`C_wait_cost_study.md`).

## 6. Known limitations (flagged, not hidden; numbers in docs/oel/part_c_rival_game_explained.md, Part C)

* **Slip budget:** with no fuel limit and no rival only 3 % of games fit B1 and 80 % fit B2 at slip 0.20, so wins at 0.20 are impossible under the ABSOLUTE definition (a multiple of the slip-free optimum). This is why Part C made the paired definition primary.
* **Fuel geometry:** the depot's first refuel leg is 119 units with 41 spare; a slip costs about 13 fuel (measured); strandings are 62 % of losses at tank 160 and 47 to 50 % at 200 and 240 (the plan stretches to use any capacity).
* **Rolling blockade:** a patient rival walks ahead of the agent in one-way corridors; 83 to 90 % of waits are next to the rival; at 8 per wait this loses 17 to 29 of 30 games at patience 2 depending on slip.
* **Game search does not help (Part C, paired outcome):** identical to the naive follower with a must-move rival, and WORSE against the patient rival (slip 0: 13 losses against 0, slip 0.05: 20 against 11); better in 0 or 2 games, worse in 0 to 13. Why: the patient rival walks ahead of the agent in one-way corridors where no detour exists, so waiting is forced for both agents; the naive follower simply waits and follows (at slip 0 it never loses, at 1.45 to 1.5 x the baseline cost; at slip 0.10 and 0.20 it has 3 and 4 standoff losses), while the game agent finishes some games at 1.17 x and loses others (cost above 2 x). We did not isolate why the search is bimodal; the likely cause is that it waits and re-waits in front of the blocker and only commits after the stall rule fires (6 turns).
* The rival's start and movement outside the window are our definitions; the instructor's script gives neither.

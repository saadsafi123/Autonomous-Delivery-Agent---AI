# The rival and the reduced game (Part C)

Group stamp: see `python -m src.config`. Code: `src/game/` (game, evaluation, minimax, alphabeta, context, stage4) and `src/sim.py`.

## 1. Who the rival is

The instance gives the rival type **blocker**, search depth **5**. The script does not give a start cell or movement rules, so we define them (like the twists, derived from the CMS IDs).

* **Moves:** one cell per turn on the same grid, 4-neighbours, same blocked cells, same one-way streets as the agent. It must move every turn (it only passes when it has no legal move).
* **Cells:** neither player may enter the other's cell. A rival standing on a cell is a movable wall.
* **Start:** `Config.rival_start`. If it is `None` (default) every game draws a start with `derived_rng("rival_start:<tag>:<game>")` from the cells of the no-rival optimal route (not the first 8 moves, not a stop). So the blocker starts "in the way" and every game is different but reproducible. Set `rival_start=(r, c)` to fix it live.
* **Goal:** it maximises the agent's cost (zero-sum). It never delivers anything and has no fuel limit.
* **Turn order:** agent moves (slip applied), then the rival moves.
* **Depth:** `Config.rival_depth` = 5 plies. The agent searches the same depth, so neither side out-thinks the other by horizon alone.
* **Inside the window** the rival plays Alpha-Beta on the same evaluation function (it is MIN). **Outside the window** it walks toward the agent along the fewest-moves path (BFS field on the one-way graph) until the agent is inside its window.
* **May it stand still?** Default no (`rival_may_stay=False`, literally "moves one cell per turn"). With `rival_may_stay=True` it may park; we report that as a stress row: a parked blocker on a one-way chokepoint stops our agent completely, because the window game cannot see a detour outside the 7x7 window and A* ignores the rival.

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

**Tuning** (`python -m src.game.stage4 --only tuning`): grid over w_rival {0,1,3,6}, w_fuel {0,0.5,1}, w_fragile {0,1}, w_mobility {0,3} = 48 weight sets, 12 games each on the **tuning seeds** `tune:g`, with the instance's slip 0.20 and the blocker. (We first tried slip 0: every set that kept w_fragile = 1 won all games at cost 418 to 424, so the grid could not tell the weights apart. We switched before choosing weights.) Objective, lower is better: a game that delivers everything scores its cost capped at B2 x optimum; a game that does not scores B2 x optimum + 200 per undelivered stop. The same 12 games are used for every weight set (common random numbers). Ties are broken by a rule fixed in advance: fewer losses, then more active features, then grid order. The final games use different seeds `eval:g`. Table: `report/tables/stage4_tuning.md`.

Result: **w_fragile = 1 is essential** (without it the agent drives through mud while carrying the fragile parcel and the score is 1100 to 1340 instead of 1040); w_mobility = 3 hurts (about +120), so it is tuned to **0**; w_rival in {1, 3} and w_fuel in {0, 0.5, 1} tie exactly (they never change a decision on these games), so the tie-break keeps them active at **w_rival = 1, w_fuel = 0.5**. Defaults in `src/config.py`: (w_heuristic, w_rival, w_fuel, w_fragile, w_mobility) = (1, 1, 0.5, 1, 0); `report/tables/stage4_tuning_best.json` holds the winning row and a test checks the config matches it. The mobility feature stays implemented (and can be switched on from the config) but is off after tuning, which is a result, not an omission.

## 4. Games and outcomes

* optimum = cost of the no-rival, slip-free A* plan = **418**.
* **win:** every stop delivered with total cost <= B1 = 1.25 x 418 = 522.5; **draw:** delivered, cost <= B2 = 2 x 418 = 836; **loss:** over B2, stranded (fuel gone and no station/stop reachable), or not finished in `max_turns`. B1, B2 are `Config.b1_factor`, `b2_factor`. Cost includes slip detours and waiting.
* 30 games per configuration, seeds `eval:0..29`, win/draw/loss with 95 % Wilson intervals.

## 5. Slips in the simulator (src/sim.py)

The agent picks an intended neighbour. With probability 1 - 0.20 it goes there. With probability 0.20 it **slips**: it enters one of the OTHER legal neighbours (one-way, not blocked, tank can pay, not the rival's cell) chosen uniformly. It pays that cell's real cost, burns that cell's terrain cost in fuel, a station refuels, a stop delivers. If no other legal neighbour exists the slip cannot happen. After a slip the agent observes where it is and **replans with A*** from the new state (delivered set and fuel included). Minimax, Alpha-Beta and A* all assume slip-free moves.

Optional hedge `Config.fuel_reserve` (default 0 = off): the replanner then looks for a plan that never lets the tank fall below the reserve between stations (`ReserveFuelTwist`), falling back to the plain plan if none is found quickly. It is the cheapest answer to "what does the deterministic assumption get wrong": it makes the plan pay for slip fuel in advance.

## 6. Known limitations (flagged, not hidden)

* At slip 0.20 the instance's fuel plan has almost no slack (14 spare units), so one or two early slips strand the agent (see `report/tables/stage4_slip.md`). B1 and B2 are fixed multiples of the SLIP-FREE optimum, so at slip 0.20 wins are rare by construction; the slip-0 rows show the rival's effect alone.
* The blocker is weak against an agent that may wait: at slip 0 it costs a few units per game. We report this as measured.
* The rival's start and movement outside the window are our definitions; the instructor's script gives neither.

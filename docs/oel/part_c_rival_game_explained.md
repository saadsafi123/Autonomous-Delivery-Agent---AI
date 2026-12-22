# Part C explained: the rival, the game search, slips (Part C)

Rules and justification live in [part_c_rival_game_rules.md](part_c_rival_game_rules.md). This file explains the code file by file, gives the numbers and the viva questions.
Everything below was produced by `python -m src.game.game_experiments` (about 24 minutes; `--quick` takes about 80 s and writes to `report/quick/`).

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
`Weights` + `weights_from_config(cfg)`: the weights are config fields, never constants in the code. Five features, justified in part_c_rival_game_rules.md: heuristic cost, rival distance to our path, fuel margin, fragile exposure, mobility.

### `src/game/minimax.py`, `alphabeta.py`
Textbook recursion written from scratch on the game interface above; they count visited nodes in a `SearchStats`. `depth` counts plies. Alpha-Beta returns exactly the Minimax value; only the node count differs. The code is 20 lines each: read them before the viva.

### `src/sim.py`: the stochastic simulator and the agents
* `World` is the physical truth: position, delivered set, fuel, rival cell, cost. `agent_step(intended)` applies the slip rule (see part_c_rival_game_rules.md section 5) and returns `ok` / `slip` / `wait`.
* `PlanAgent` keeps the A* plan and its waypoints, **replans after every slip** (`on_slip`), and also when the plan runs dry or the tank cannot reach the next waypoint. `GameAgent` picks each move by Alpha-Beta in the window; `NaiveAgent` just follows the A* path and waits when the rival stands on it (our baseline).
* `BlockerRival` plays Alpha-Beta as MIN inside the window and walks toward the agent outside it; `World.rival_step` enforces the patience limit.
* `run_episode` plays one full game (agent moves, then rival), ends on delivery, stranding, budget B2 or `max_turns`, and `classify` turns the cost into win / draw / loss. `rival_start_for` draws the seeded rival start.

### `src/game/game_experiments.py`: the experiments
`node_counts`, `tuning`, `games`, `slip_study`, plus Wilson and mean-CI helpers and table/figure writers (all stamped).

## Part C: paired outcome definition, Part C closed (READ THIS FIRST)

### What changed, and when
**The primary outcome definition was changed in Part C, after the Part C diagnosis.** Reason (verified in Part C): with the fuel rule OFF and NO rival only **3 %** of games fit the absolute B1 (1.25 x 418) and **80 %** fit B2 (2 x 418) at slip 0.20. So the absolute win/draw/loss measured the slip, not the rival. The new PRIMARY definition is PAIRED: each game is compared with the same agent, same seed and same slip stream without the rival (win <= 1.25 x that cost, draw <= 2.0 x, loss otherwise; a baseline that strands makes the game a fuel loss in both definitions and is counted separately). The ORIGINAL absolute definition is kept as a SECONDARY table from the same games. We changed nothing else: not the rival rules, the agent, the weights or the reserve. Part C is closed with this step. Details: docs/oel/part_c_rival_game_rules.md section 4; code `src/game/paired.py`; tables `C_paired_outcomes.md`, `C_absolute_outcomes.md`, `C_game_vs_naive.md`, `C_slip_fuel_cost.md`; figure `C_paired_outcomes.png`.

### Results (tank 160, 30 seeds, same seeds for both agents; counts of games, 95 % Wilson CI in the tables)

PRIMARY, paired (win / draw / loss; baseline failed = games where even the no-rival run strands):

| slip | stay | baseline failed | game agent | naive follower | game agent better / worse than naive |
|---|---|---|---|---|---|
| 0 | 0 | 0 | 30 / 0 / 0 | 30 / 0 / 0 | 0 / 0 |
| 0 | 2 | 0 | 12 / 5 / 13 | 12 / 18 / 0 | 0 / 13 |
| 0.05 | 0 | 8 | 21 / 0 / 9 | 21 / 0 / 9 | 0 / 0 |
| 0.05 | 2 | 8 | 7 / 3 / 20 | 7 / 12 / 11 | 0 / 9 |
| 0.10 | 0 | 16 | 13 / 0 / 17 | 13 / 0 / 17 | 0 / 0 |
| 0.10 | 2 | 16 | 5 / 1 / 24 | 4 / 6 / 20 | 2 / 5 |
| 0.20 | 0 | 23 | 7 / 0 / 23 | 7 / 0 / 23 | 0 / 0 |
| 0.20 | 2 | 23 | 1 / 0 / 29 | 1 / 0 / 29 | 0 / 0 |

SECONDARY, absolute budgets (same games): slip 0.20: 0 / 5 / 25 (stay 0) and 0 / 1 / 29 (stay 2) for both agents; slip 0.05, stay 0: 19 / 2 / 9; slip 0: 30 / 0 / 0 (stay 0) and 12 / 5 / 13 (game) or 12 / 18 / 0 (naive) at stay 2. Full tables with CIs and the fuel / limit / standoff / budget / other breakdown are in `C_paired_outcomes.md` and `C_absolute_outcomes.md`.

### What the paired table says, plainly
* **With a must-move rival (stay 0) the rival has no effect at all:** the paired cost ratio is 1.00 to 1.02 in every cell, the game agent and the naive follower are identical game by game. The only losses are the games whose BASELINE already strands (fuel), 8 / 16 / 23 of 30 at slip 0.05 / 0.10 / 0.20.
* **With the patient rival (stay 2):** the rival adds about 17 to 18 % to the cost of the games the game agent finishes (slip 0 to 0.10) and 44 to 49 % to those of the naive follower; losses are standoffs (the game agent) or fuel.
* **The game agent does not beat the naive follower, and with the patient rival it is worse** (slip 0: 13 losses against 0; slip 0.05: 20 against 11). Why, verified in Part C traces: the rival walks one cell ahead of the agent along one-way corridors, where `blocked_field` shows no detour exists, so waiting is forced for both agents (83 to 90 % of waits are next to the rival). The naive follower just waits and follows (it never loses at slip 0); the game agent finishes some games at 1.17 x and loses others (cost above 2 x). We did not isolate why the search is bimodal (likely: it waits and re-waits before the stall rule fires after 6 turns). The honest summary: the Alpha-Beta machinery is correct and prunes well (84.5 % at depth 5), but on this instance, with these corridors, game search has no advantage over following the plan.
* **Fuel dominates everything else:** the paired losses are mostly `baseline failed` fuel strandings. That is the structural fuel geometry of Part C, not a rival effect.
* **The tuned weights are weakly determined:** in the Part C re-tune every one of the 48 weight sets lost every tuning game at slip 0.20 with the patient rival (delivered 0 to 8 %), so the objective only ranks sets by strandings. (w_rival, w_fuel, w_fragile, w_mobility) = (0, 0.5, 1, 3) and reserve 0 should be read as "no evidence for any other value", not as a finding. The weights were not changed in Part C.

### Verified claims for the viva
**1. Why are there 0 wins at slip 0.20 under the old (absolute) definition?** Because the budget is a multiple of the slip-FREE cost. Measured without fuel limit and without rival (`C_pure_slip_no_rival.md`, 30 games): at slip 0.20 the median cost is 682 against 407, only 3 % of games are within 1.25 x and 80 % within 2 x. On top of that, 23 of 30 games strand even without the rival (fuel). So the best case was about 1 win in 30 and the measured result was 0 wins, 5 draws, 25 losses. The old definition measured the slip. The paired definition removes that, and it shows 7 of 30 wins at slip 0.20 with a must-move rival (all of them games whose baseline delivered).

**2. What does a slip do to fuel?** Verified with 30 runs per slip rate (fuel limit off, no rival, so nothing strands; `C_slip_fuel_cost.md`): a slip makes the agent enter a random other neighbour (its terrain cost is burned, about 7 on average) and then it must get back on the route. Net extra burn **12.8 to 13.7 fuel units per slip** and **16.5 to 19.1 extra cost units per slip**, nearly constant for slip 0.05 to 0.5. The slip-free tour burns 323 fuel. The first refuel leg is 119 of the 160-unit tank (41 spare), so three slips (about 39) strand the agent; at slip 0.20 the expected number of slips on that leg is 3.8. This is a measurement, not an assumption (the earlier Part C text said "about 15", an estimate; 13 is the measured value).

**3. What breaks at slip 0.5?** With the fuel rule off the agent still delivers, but takes about 434 slips and about 870 turns per run and burns 6,259 fuel against 323 for the slip-free tour (19 x) and about 19 extra cost units per slip. A 160 tank cannot do that: in the slip sweep with fuel on (`C_slip_replanning.md`) 0 of 30 runs deliver, all 30 strand, with 22.9 slips per run before stranding. Every turn is a replan, and both A* (promises 418) and Minimax (every move lands where intended) are wrong. A real fix needs a stochastic model (expectimax / MDP), which the spec excludes ("search assumes deterministic moves").

**4. Why did you change the outcome definition, and is that fair?** Part C showed that the absolute budgets are unreachable at slip 0.20 in a perfect world (3 % / 80 %). The paired definition asks the question Part C is about: what does the RIVAL cost us, relative to the same game without it. We changed the definition after the diagnosis, say so, keep the old one as a secondary table, and changed nothing about the agent, rival, weights or reserve. The paired result is not flattering to the game agent either (it is worse than the naive follower against the patient rival).

**5. Is the paired baseline fair when it strands?** A game whose no-rival baseline strands is a fuel loss in both definitions (specified in advance) and listed in the column `baseline failed`; this keeps the denominators equal (30 games) and does not hide fuel losses, but it means at slip 0.20 23 of 30 games are lost before the rival matters.

---

## Part C: diagnosis and fixes (supersedes the Part C numbers below; the outcome definition was then changed in Part C above)

### What was asked
Slip 0.20 gave 0 wins and 87 to 100 % losses everywhere, the agent deadlocked in 57 % of slip-0 games against the patient rival, and the game agent never beat the naive follower. Before touching any weight, budget or reserve we diagnosed the losses (`python -m src.game.diagnose`, tables `C_diagnosis_*`, traces in `report/traces/`).

### How the diagnosis was done
* **Grid:** slip {0, 0.05, 0.10, 0.20} x rival_max_stay {0, 2} x tank {160, 240}, 30 seeded games per cell = 480 games, run before and after the fixes.
* **Loss causes (defined before the data, each loss gets one, in this order):** `fuel` (stranded), `limit` (hard turn limit `max_turns` hit), `standoff` (waiting turns >= 30 % of all turns), `budget` (cost over B2), `other` (empty on purpose, so a bug cannot hide).
* **Audit of the simulator:** every step of every trace is replayed against the twist rules (`audit_trace`): a wait must add exactly `wait_cost` and no fuel burn; a move must be legal, add its step cost once, burn its terrain cost once, refill at a station. **35,908 steps (after) and 36,876 steps (before): 0 mismatches.** A planted double count is detected by a test. So there is **no double counting** of fuel or cost on slips, waits or refuels. The slip rule is consistent in simulator, replanner and docs (the old Part A helper `burn_on_slip` and two sentences in `part_a_environment_and_agent_type.md` / `part_a_twists_explained.md` described a different, unused rule; they are corrected).
* **Hard limits:** the only limits are `max_turns` = 600 and the budget stop (cost > B2 x 418). The longest game used **132 turns**, the turn limit was hit **0 times in 960 games**. The budget stop is a rule, not a bug: it ends a game as soon as the cost passes 836. (With free waiting, `wait_cost` 0, the turn limit does bite: 3 to 8 of 30 games.)
* **Traces:** `report/traces/trace_before_*` and `trace_after_*` (position, intended move, slip or wait, cost, fuel, rival, replans, waypoint), 8 losing games each; read and quoted below.

### What we found (root causes, plain language)

**1. The slip budget makes wins impossible at 0.20 even for a perfect world (design, not a bug).** With the fuel rule OFF and NO rival (`C_pure_slip_no_rival.md`) the agent finishes every game, yet only 90 % / 60 % / **3 %** of games fit B1 = 1.25 x at slip 0.05 / 0.10 / 0.20 and 100 / 100 / **80 %** fit B2 = 2 x (median cost 443 / 497 / 682 against 407). A slip costs about 17 cost units on average, and 0.20 x 55 moves = 11 slips = +190 (+47 %). B1 is a multiple of the slip-FREE optimum, so at slip 0.20 the best case is about 3 % wins and 80 % draws. The 0 wins were therefore mostly the budget definition; the extra 77 points of losses come from fuel and from the rival (items 2 and 3).

**2. Fuel stranding is structural: the stations are too far apart for slips (not a bug).** Fuel distances on the one-way map (`GameContext.dist`): depot to the nearest station (25,8) = 80, depot to (20,20) = 119, (25,8) to (20,20) = 115, (20,20) to (18,24) = 70, other pairs 60 to 230. The optimal plan leaves the depot, reaches (20,20) with **41 units left** and finishes with 14. A slip does not cost one move: the agent enters a random neighbour (about 7 fuel) and must come back (about 7 more), about **15 fuel per slip**. Three slips on the first 19 moves burn 45 > 41, and the agent is stranded. Trace `trace_before_cap160_stay0_slip0.05_game11_fuel.csv`: stranded at cost 145 with 0 stops delivered after 3 slips, at slip probability 0.05. Expected slips on that leg at 0.20 are 3.8, so the first leg alone fails about every second game; fuel is 62 to 92 % of losses at tank 160. A bigger tank does not fix it: the planner spends the extra capacity on a cheaper route with longer legs (tank 240, slip-free optimum 407, `fuel` is still 47 to 50 % of losses). No plan with a 70-unit margin exists at tank 160 (depot to (20,20) needs 119 of 160 either way), so even a perfect reserve could not hedge it.

**3. Standoff = a rolling blockade plus the price of waiting (design, partly mine).** Traces `trace_*_stay2_slip0_*_standoff.csv`: in a one-way corridor (column 20, rows 23 to 18) the rival walks one cell AHEAD of the agent, stands 2 turns, steps one cell further, stands 2 turns. The agent advances one cell per three turns. 83 to 90 % of all waits are taken with the rival on a neighbouring cell, so the agent is genuinely blocked, not hesitating. In a one-way corridor no detour exists, so waiting is correct. The loss comes from **how we price waiting**: `wait_cost` = 8 is added to the cost that B1 / B2 are measured on, so a rival that merely delays the agent shows up as cost (43 to 57 % of the cost of stay-2 games is waiting, `C_diagnosis_after_fixes.md`). Sensitivity (`C_wait_cost_study.md`, tank 160, patience 2, slip 0): wait cost 8: 11 wins / 17 losses (all standoff); wait cost 4: 11 / 13; **wait cost 0: 19 wins, 8 draws, 3 losses** (the 3 are turn-limit losses after 177 turns on average). At slip 0.05, wait cost 0: 5 wins, 12 draws, 13 losses.

**4. Real bugs found in my earlier code (fixed).**
* *Fuel-margin feature counted undelivered stops as refuel points.* A stop does not refuel, and the feature compared the margin after a move with the margin of staying, so burning fuel looked bad and waiting looked good. Reproduced on a real position (agent at (18,17), rival at (19,18), step forward was 5 units worse than waiting purely because of this feature). Now only stations count, plus the last undelivered stop (finishing there needs no more fuel).
* *The fuel reserve exempted the move that enters a station*, so a plan with "reserve 30" could arrive at a station with 3 units. The reserve now applies on arrival, is waived once the tank is already below it (so a plan can still head for fuel), and if no plan with that margin exists it relaxes along R, 2R/3, R/3, 0 instead of silently switching the hedge off.
* *The agent's own search assumed a fresh patience counter for the rival* (the stay counter was not passed to the agent's root). Fixed.
* *No stall handling:* the agent could dither or wait indefinitely. Added `standoff_waits` (k = 3) and `standoff_hold` (10): the agent is STALLED if it waited at least k times in its last 2k turns or made no new progress (no new minimum of the exact cost to the waypoint) in 2k turns. A stalled agent commits for 10 turns: it stops searching and takes the move minimising terrain cost + exact cost to the waypoint, waiting only if every move is worse than one wait, so it cannot go back and forth and it advances the moment a cell frees up. If the rival stands where it matters, its cell is closed and the distances avoid it (detour), but only if the tank can pay for the detour (`_fuel_ok`: after the detour the waypoint must still reach a station); with no detour (one-way chokepoint) it waits. A first version ignored the tank and stranded the agent at slip 0 (tank 240: 15 fuel losses), it is kept in the tables as `after_pass1`.

### Before / after (same 480 games each; `C_diagnosis_before_vs_after.md`)
The fixes changed little in the outcome counts, which is the point of the diagnosis: the losses are not caused by the bugs.

| tank | stay | slip | before W/D/L (fuel, standoff, budget) | after W/D/L (fuel, standoff, budget) |
|---|---|---|---|---|
| 160 | 0 | 0.05 | 19/7/4 (3, 1, 0) | 17/10/3 (3, 0, 0) |
| 160 | 0 | 0.20 | 0/3/27 (22, 0, 5) | 0/3/27 (17, 0, 10) |
| 160 | 2 | 0 | 11/2/17 (0, 17, 0) | 11/2/17 (0, 17, 0) |
| 160 | 2 | 0.20 | 0/1/29 (16, 13, 0) | 0/1/29 (12, 16, 1) |
| 240 | 0 | 0.20 | 0/11/19 (13, 0, 6) | 0/12/18 (11, 0, 7) |
| 240 | 2 | 0 | 1/8/21 (0, 21, 0) | 1/0/29 (7, 22, 0) |

The tank-240, patience-2 row got worse (draws 8 to 0): with slip 0 the stall commit sometimes leaves the plan and strands the agent (7 fuel losses that did not exist before). We report it; we did not tune it away.

### Re-tuning and the game agent vs the naive follower (evaluation seeds, paired by seed)
* **Weights** re-tuned once on tuning seeds: best (w_rival, w_fuel, w_fragile, w_mobility) = (0, 0.5, 1, 3). All 48 sets lose all 12 tuning games at slip 0.20 with patience 2 (delivered 0 or 0.08), so the objective differences are only in strandings; the winning values are weakly determined and w_rival = 0 means the "rival to path" feature currently does nothing. Do not read more into them.
* **Fuel reserve** chosen on tuning seeds from {0, 20, 40, 60}: **0** (1291.9 vs 1302.7 to 1336.0). With the corrected reserve rule no margin helped on the tuning games.
* **Naive vs game agent** (`C_rival_patience.md`): slip 0.20: identical in all three patience settings (0 wins, 83 to 97 % losses, 0 games better or worse). Slip 0.05: patience 0: identical (63 % wins); **patience 2: both 23 % wins, but the game agent has 7 % draws against 30 % for the naive agent and 70 % losses against 47 %; the game agent was worse in 7 games and better in none**; unlimited: 37 % vs 33 % wins (better in 1 game). **The game search does not help, and against the patient rival it is worse than just following the plan.** Likely reason (not isolated by a separate experiment): against a rolling blocker the search waits and re-waits (the stall rule only fires after 6 turns), while the naive agent follows the corridor immediately; the naive agent's cost for delivered games is higher (609 vs 486) because it delivers the games the game agent loses.
* **Robustness** (`C_robustness_by_slip.md`, reserve 0 chosen): wins at slip 0 / 0.05 / 0.10 / 0.20 = 40 / 23 / 7 / 0 %; at slip 0 all 13 losses are standoffs.
* **Budgets and capacity** (sensitivity only): all B1/B2 pairs still give 93 to 97 % losses at slip 0.20; tank 200 and 240: 0 wins, 47 to 50 % of losses are fuel. Capacity also grows the planning cost: reachable states 239,919 / 406,698 / 605,109, A* expansions 3,064 / 4,257 / 6,600, setup 0 / 5.1 / 6.8 s.
* **Pruning** (rival patience 2): at depth 5 Minimax 17,044 nodes, Alpha-Beta default order 4,403 (74.2 %), our ordering 2,639 (84.5 %), worst order 12,502 (26.6 %).

### Why slip 0.20 is still hard, with numbers
1. B1 cannot be met: even without fuel limits and rival only 3 % of games fit 1.25 x (80 % fit 2 x).
2. The first refuel leg is 119 fuel with 41 spare; each slip burns about 13 (measured 12.8 to 13.7; the first Part C text said about 15, an estimate); the expected number of slips on that leg at 0.20 is 3.8. 62 % of losses at tank 160 are strandings, 47 to 50 % at 200 and 240.
3. A patient rival in one-way corridors turns waiting into 43 to 57 % of the cost; with wait cost 0 that disappears (19 wins instead of 11 at slip 0).
4. The agent and the plan assume slip-free moves.

### Why the earlier results were misleading
* Part C / 4b reported "deadlock" as an agent failure. It is mostly a rolling blockade in one-way corridors priced at 8 per turn: a modelling choice, not a search bug (wait cost 0 turns 17 standoff losses into 3 turn-limit losses).
* The tuned weights and the "reserve 30" choice in 4b came from tuning games the agent lost 100 %, with a fuel feature that rewarded waiting and a reserve that did not protect arrivals; they should not be quoted.
* "Capacity 240 gives 0 wins" and "all budgets give about 97 % losses" were true but not independent evidence: the fuel plan stretches to use any extra capacity, and at slip 0.20 B1 is out of reach in a perfect world.
* The 4b claim that game search did not beat the naive agent stands, and is stronger than stated: at slip 0.05 with a patient rival it is worse.

### New viva questions
**What was the bug, and why were the earlier results misleading?** A fuel feature that counted stops as refuel points made waiting look attractive; a reserve that ignored arrivals gave no protection; and the budgets and the wait price are definitions that hide the real picture. Tuning on games that are all lost gave meaningless weights. See above for the numbers.

**Why does fuel stranding dominate even with a bigger tank?** The optimal plan stretches legs to use all capacity; one slip is about 13 fuel (measured); the depot-to-first-station leg is 119 of 160. A bigger tank lengthens the legs of the optimal plan instead of adding margin. Only a plan that pays for slip fuel in advance (expected slip overhead in the fuel model) would help, and at tank 160 no plan has a 70-unit margin.

**What would you change to win at slip 0.20?** Define the budget from the expected slip cost (B1 = 1.25 x the median pure-slip cost instead of the slip-free optimum); plan fuel with an expected slip overhead of about 13 fuel units per slip; price waiting as time, not distance (wait cost 0 with a time budget); make the planner aware of the rival (replan with the rival cell closed when the stall fires, which we did only inside the window). None of these was tuned after seeing the data.

**Why is waiting legitimate in a one-way corridor, and what guarantees progress?** There is no other route (the blocked-cell distance field does not contain our cell), and the rival's patience limit forces it to move every third turn, so the agent advances one cell per three turns; the stall rule makes sure it commits and takes the step the moment the cell is free.

---

## What changed in Part C (design fixed before looking at results; its NUMBERS are superseded by Part C above)

* **Bounded rival patience** (`Config.rival_max_stay`, default 2; 0 = must move; `UNLIMITED_STAY` = may park). The game state has a 7th element, the number of consecutive turns the rival has stood still; `WindowGame.children` offers the "stay" move only while that counter is below the limit and resets it on a move. `World.rival_step` keeps the same counter and forces a move once the limit is hit, so the search and the simulator obey one rule. Tests: the rival never exceeds its limit (limits 0, 1, 2), Minimax and Alpha-Beta still agree with the counter in the state.
* **Fuel reserve as an agent feature**, chosen on tuning seeds (grid 0, 10, 20, 30), evaluated once on evaluation seeds at slip 0, 0.05, 0.10, 0.20. **Loss causes** (`fuel`, `deadlock`, `budget`) in every games table.
* **Sensitivity tables** for the budgets and the tank size (labelled sensitivity; the primary definition stays B1 = 1.25, B2 = 2.0, capacity 160).
* The weights were re-tuned once under the new default rival (announced beforehand). Defaults are now (w_h, w_rival, w_fuel, w_fragile, w_mobility) = (1, 6, 1, 1, 0) and fuel_reserve = 30. Because the default reserve changes plans (a reserve-30 plan costs more than 418 even without slips), tests that assert "cost = 418" use `CFG0`, the same config with reserve 0.

## The Part C numbers (SUPERSEDED: the Part C rerun replaced these tables; kept only to show what we believed then)

**Pruning** (24 seeded positions, rival patience 2; all four searches return the same value in every position):

| depth | Minimax | AB default order | AB our order | AB worst order |
|---|---|---|---|---|
| 2 | 400 | 300 (25.0 %) | 255 (36.3 %) | 389 (2.7 %) |
| 3 | 1,446 | 809 (44.1 %) | 629 (56.5 %) | 1,358 (6.1 %) |
| 4 | 4,821 | 1,733 (64.1 %) | 1,152 (76.1 %) | 3,587 (25.6 %) |
| 5 | 17,044 | 4,416 (74.1 %) | 2,639 (84.5 %) | 11,558 (32.2 %) |

(The rival now has an extra "stay" move, so the tree is bigger than in Part C (8,604 at depth 5) and pruning saves more.) `C_minimax_node_counts.md`.

**Does game search help?** (slip 0.20, 30 games, same seeds for both agents, `C_rival_patience.md`, figure `C_rival_patience.png`)

| reserve | rival patience | naive: win / draw / loss | alpha-beta: win / draw / loss | AB better / worse in games |
|---|---|---|---|---|
| 0 | 0 (must move) | 0 / 13 / 87 % | 0 / 13 / 87 % | 0 / 0 |
| 0 | 2 | 0 / 3 / 97 % | 0 / 3 / 97 % | 0 / 0 |
| 0 | unlimited | 0 / 3 / 97 % | 0 / 3 / 97 % | 0 / 0 |
| 30 | 0 | 0 / 13 / 87 % | 0 / 10 / 90 % | 0 / 1 |
| 30 | 2 | 0 / 3 / 97 % | 0 / 3 / 97 % | 0 / 0 |
| 30 | unlimited | 0 / 0 / 100 % | 0 / 0 / 100 % | 0 / 0 |

**Answer: no, the game search does not help in this setting.** In every one of the six settings the two agents have the same win/draw/loss (confidence intervals are the same width as in any 30-game row, e.g. 0 wins = [0, 11] %), and the alpha-beta agent was better in none of the 180 paired games and worse in one. The reason is that at slip 0.20 the outcome is decided by fuel and by waiting, not by local path choices: 66 to 92 % of the losses are fuel strandings (reserve 0, patience 0 or 2), and with an unlimited-patience rival 79 to 83 % are deadlocks, which neither agent can leave because neither can plan around a parked blocker outside its 7x7 window. Where it might help (slip 0 or 0.05, where the rival is the main obstacle) it still does not: see the robustness table, where the same agent is stuck in deadlocks at slip 0.

**Fuel-aware robustness** (`C_robustness_by_slip.md`, `C_robustness_by_slip.png`; reserve 30 chosen on tuning seeds; rival patience 2; evaluation seeds):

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

**Sensitivity: budgets** (`C_budget_sensitivity.md`, not the main result). At slip 0.20 no budget choice matters: 0 to 3 % wins and 97 % losses for every (B1, B2). At slip 0.05, B2 = 3 turns 16 points of losses into draws (loss 67 % to 50 %) and B1 = 2.0 raises wins from 27 % to 33 %. The conclusion that the agent loses most games does not depend on how generous the budget is.

**Sensitivity: fuel capacity** (`C_fuel_capacity_sensitivity.md`, not the main result, slip 0.20):

| tank | slip-free optimum | A* expansions | setup | reachable states | win / draw / loss (reserve 0) | fuel / deadlock / budget % of losses |
|---|---|---|---|---|---|---|
| 160 | 418 | 3,064 | cached | 239,919 | 0 / 3 / 97 % | 66 / 17 / 17 |
| 200 | 407 | 4,257 | 4.4 s | 406,698 | 0 / 0 / 100 % | 37 / 30 / 33 |
| 240 | 407 | 6,600 | 7.4 s | 605,109 | 0 / 0 / 100 % | 37 / 30 / 33 |

A bigger tank raises the planning cost (the state space and A* expansions grow roughly in proportion to the capacity: 1.7x and 2.5x states, 1.4x and 2.2x expansions) and removes the fuel constraint from the slip-free plan (the optimum falls to 407, the fuel-free cost, so the twist no longer binds). It does **not** produce wins at slip 0.20: fuel losses drop from 66 % to 37 % of losses, but deadlocks and budget overruns take their place (slips alone add about 20 to 25 units each). Budgets are re-based on each tank's own optimum (407 for 200 and 240).

**Slips without a rival** (`C_slip_replanning.md`, reserve 0 rows): slip 0.05: 70 % delivered, real cost 483 (+16 %); 0.10: 53 %, 550 (+32 %); 0.20: 3 %, 522 (n = 1 delivered); 0.35 and 0.5: none delivered. With reserve 30: slip 0.10: 80 % delivered at cost 610 (+46 %); slip 0.20: 20 % delivered at 1,074 (+157 %). Replanning triggers exactly once per slip (tested) and about a quarter to a third of the replans change the waypoint list.

## Viva questions

**1. What breaks if the slip probability goes to 0.5?**
Half of all moves land in a random neighbour, 23 slips per run, each costing about 13 fuel and 17 cost units on average (measured), and the agent must still get back on the route. The plan has 14 units of slack, so every run is stranded (0 of 30 delivered at 0.35 and at 0.5). Both A* (promises 418) and Minimax (each move lands where intended) are wrong. A fix is a stochastic model (expectimax or an MDP with chance nodes), not built because the spec says the search assumes deterministic moves.

**2. Why does pruning save fewer nodes with some move orderings?**
Alpha-Beta can only cut when an earlier sibling has already proved a bound the current branch cannot beat. Best move first: bound arrives early, most siblings are cut. Best move last: nothing is cut. Measured at depth 5: our ordering 84.5 %, default 74.1 %, worst (reversed) 32.2 %. The textbook tree in the tests shows it with 13 versus 11 nodes. The value never changes, only the work.

**3. Why bounded patience? Why not "must move" or "may park forever"?**
A rival that parks forever on a one-way chokepoint makes the delivery impossible for any agent: that is a property of the map and tells us nothing about agent quality (our stress row with unlimited patience: 79 to 83 % of losses are deadlocks). A must-move rival is nearly harmless, because waiting one turn gets past it (Part C: mean cost 420 vs 418). Patience 2 sits between: the rival can delay the agent by up to two turns per stop but cannot hold the cell, so the delay is real and finite. The limit is a config field, identical in search and simulator. Note the honest outcome: even this finite delay produces many deadlocks in our agent.

**4. Does the game search help?**
No: same win/draw/loss as the naive plan-follower in all six settings, better in none of 180 paired games. In this instance the result is decided by fuel (slips) and by waiting for a rival, and a 5-ply window search over local moves does not change either. The Alpha-Beta implementation itself is sound (same value as Minimax, 84.5 % pruning at depth 5); the limitation is what the agent can do with it.

**5. Why does fuel stranding dominate losses?**
The optimal plan has 14 spare units over a 418 tour, and a slip burns about 13. After one or two early slips the tank cannot reach any station, and replanning cannot recreate fuel. At slip 0.20 fuel strandings are 66 to 92 % of losses (patience 0 or 2). A reserve cuts the stranded share (0.63 to 0.53) but pays for it in cost, and a bigger tank (200, 240) cuts the fuel share of losses to 37 % but then deadlock and budget losses remain.

**6. What would you change to win at slip 0.20?**
(a) Plan with the slip in the model: an MDP or expectimax with a fuel margin that depends on how many slips are likely, instead of a fixed reserve. (b) Plan fuel stops conservatively from the start, e.g. choose routes through more stations even at higher cost; a reserve of 30 tried this and traded strandings for cost. (c) Make the agent rival-aware at the plan level: replan A* with the rival's cell blocked after a few waits, which is what removes our deadlocks. (d) Redefine the budgets relative to the expected cost under slip rather than the slip-free optimum (the budget sensitivity shows this alone does not rescue slip 0.20: 97 % losses for every budget in the grid). None of these were tried or tuned after seeing results.

**7. Why do you report losses by cause?**
A loss rate alone hides why. With the same 97 % loss the causes differ: 66 % fuel at patience 2, 79 % deadlock at unlimited patience. The cause points to the fix: fuel needs a model of slip, deadlock needs rival-aware replanning. The causes are defined before the runs (fuel = stranded; deadlock = at least half the turns spent waiting; budget = everything else).

**8. Are Minimax and Alpha-Beta really equal, with the patience counter in the state?**
Yes: tested on random positions at depths 2 to 5 for the three orderings, with either player to move, with stay limits 0, 1, 2 and unlimited and with counters 0 and 1 (`test_minimax_alphabeta_agree_with_patience_counter`). Pruning only skips branches that cannot change the root value, and the counter is part of the state, so identical states have identical values.

**9. How are wins, draws, losses decided and why Wilson intervals?**
Win = delivered within 1.25 x 418; draw = within 2 x 418; loss otherwise, stranded or out of turns. With n = 30 and rates near 0 or 1 the normal interval fails (it can leave [0, 1]); Wilson does not. 0 wins of 30 still allows up to 11 %.

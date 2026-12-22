# PEAS description: our delivery agent (instance b4af44b6)

Group: Saad Safi (466810) | Muhammad Aitazaz Ahsan (457366) | Ehtisham Ahmed (486682) | Hina Mehboob (465967)

Instance: 34x34 grid, 866 free cells (858 in the start's component), terrain cost road 5 / grass 7 / mud 8 / ford 9, start (29,15), stops (27,23), (14,24), (21,24), rival = **blocker** with search depth 5, slip probability **0.20**. Twists: **one-way streets**, **fuel limit with charging stations**, **fragile cargo with rough-terrain damage** (third twist, flag `fragile_enabled`, **on by default**; tour costs quoted here are with all three twists unless labelled "twist off").

## Performance measure
What "good" means, in priority order:
1. **Hard requirement:** all 3 parcels delivered (and, only if `return_to_depot=True`, back at the depot (29,15)). Never stranded with an empty tank.
2. **Primary objective:** minimise total travel cost, the sum of the terrain cost of every cell entered. Our best fuel-feasible plan without slips costs **418** (407 if fuel were unlimited). Twist off for comparison: 359 with fuel rules and no fragile cargo, 323 without fuel rules either, 290 on a plain two-way grid with no twists.
3. **Robustness:** few replans and little extra cost caused by slips; a plan should keep some fuel slack.
4. **Against the rival:** win / draw / loss rate over 30+ games against the blocker (exact win rule is fixed in Part C).
5. **Effort:** nodes expanded, runtime and memory of the planner (Part B comparison).

## Environment
- A 34x34 grid; cells are road, grass, mud, ford (cost 5/7/8/9) or blocked (25.6% of cells).
- **One-way streets:** 314 of 1256 road pairs (25.0%) can be driven in one direction only. The map stays strongly connected, so every stop is reachable from everywhere, but legal routes can be much longer than the straight line (for example (32,13) to (32,14) is 5 on the map but 80 by legal route, in plain terrain cost).
- **Charging stations:** the depot plus 5 stations at (12,19), (14,29), (18,24), (20,20), (25,8).
- **Stochastic movement:** each move slips with probability 0.20.
- **Rival:** a blocker (search depth 5) that moves one cell per turn on the same grid, same blocked cells and one-way streets, may stand still at most `Config.rival_max_stay` consecutive turns (default 2; 0 = must move, unlimited = may park) and cannot enter the agent's cell (and the agent cannot enter its cell). Start cell: a seeded cell on the agent's no-rival route (`Config.rival_start` overrides). It maximises the agent's cost. Full rules: `docs/oel/part_c_rival_game_rules.md`.
- **Fragile cargo (third twist):** one stop's parcel (default (21,24), picked with `derived_rng("fragile")`) is fragile. Until it is delivered, entering mud or ford costs 2x. This changes the cost function only (no extra fuel, no extra state). With it on (the default) our optimal tour costs 418; with it off (twist off) it costs 359.

## Actuators
- Move one cell up, down, left or right (4 actions). A move is illegal if the target is blocked, outside the grid, forbidden by a one-way street, or costs more fuel than the tank holds.
- Deliver: happens automatically on entering an undelivered stop's cell.
- Refuel: happens automatically on entering a station or the depot (tank becomes full).
- Replan: a computation step (A* from the current state) the agent triggers after every slip, or when the plan has run dry or the tank cannot reach the next waypoint.
- Wait: stay in the current cell for one turn at `Config.wait_cost` (no fuel). It exists so a blocker cannot hold the agent in place forever (added in Part C).
- *(Fragile cargo adds no new action; it changes what existing moves cost.)*

## Sensors
- The full map: terrain code of every cell, blocked cells, stop locations, station locations.
- The direction of every street (one-way flags), known from the map.
- Own position and own fuel level (a gauge).
- The set of parcels already delivered.
- The rival's current position (seen by the game search only while it is inside the 7x7 window around the agent; outside it the rival just walks toward the agent's waypoint).
- The outcome of each move (did it slip or not), observed after the move.
- Which stop is fragile and whether it has been delivered (needed to know the current cost of mud and ford).

## Summary table

| P | E | A | S |
|---|---|---|---|
| all stops delivered; minimum total terrain cost; never out of fuel; few replans; win/draw/loss vs blocker | 34x34 grid with terrain costs 5/7/8/9, 25.6% blocked; 314 one-way pairs; depot + 5 stations; slip 0.20; blocker rival (depth 5); fragile cargo (2x on mud/ford until the fragile stop is delivered) | move N/S/E/W; deliver and refuel on entry; replan | terrain map, one-way flags, stations, stops, own position, fuel gauge, delivered set, rival position, slip outcome |

## Part C update (rival game, slips)
- **Slip rule:** the agent's intended move happens with probability 0.80; otherwise it enters a uniformly random OTHER legal neighbour, pays that cell's cost, burns its terrain cost in fuel (a station still refuels, a stop still delivers). No other legal neighbour = no slip. Search assumes slip-free moves; the agent replans after each slip.
- **Performance measure, Part C (final, Part C):** win = all stops delivered within 1.25 x, draw = within 2.0 x the cost of the same agent on the same seed (same slip stream) WITHOUT the rival; loss = over that, stranded without fuel, or timeout. The original absolute budgets (B1 = 1.25 x 418, B2 = 2 x 418) are reported as a secondary column. Measured over 30 seeded games per configuration with 95 % Wilson intervals (`report/tables/C_paired_outcomes.md`).
- **Rival patience:** bounded so that the rival can really delay the agent (a forever-parked blocker would create deadlocks nobody can solve, a must-move one is harmless). Same rule in the game search and in the simulator; see docs/oel/part_c_rival_game_rules.md.
- **Fuel reserve:** `Config.fuel_reserve` (default 0, chosen on tuning seeds in Part C) is the fuel the replanner keeps unspent on arrival; loss causes are reported as fuel / limit / standoff / budget / other.
- **Percepts:** the rival's cell is only used by the search inside the window; the evaluation uses the agent's fuel gauge and the delivered set as well.

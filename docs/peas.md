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
- **Rival:** a blocker agent that moves on the same grid and tries to get in the way of our route.
- **Fragile cargo (third twist):** one stop's parcel (default (21,24), picked with `derived_rng("fragile")`) is fragile. Until it is delivered, entering mud or ford costs 2x. This changes the cost function only (no extra fuel, no extra state). With it on (the default) our optimal tour costs 418; with it off (twist off) it costs 359.

## Actuators
- Move one cell up, down, left or right (4 actions). A move is illegal if the target is blocked, outside the grid, forbidden by a one-way street, or costs more fuel than the tank holds.
- Deliver: happens automatically on entering an undelivered stop's cell.
- Refuel: happens automatically on entering a station or the depot (tank becomes full).
- Replan: a computation step the agent triggers after a slip or when the rival blocks the route.
- *(Fragile cargo adds no new action; it changes what existing moves cost.)*

## Sensors
- The full map: terrain code of every cell, blocked cells, stop locations, station locations.
- The direction of every street (one-way flags), known from the map.
- Own position and own fuel level (a gauge).
- The set of parcels already delivered.
- The rival's current position.
- The outcome of each move (did it slip or not), observed after the move.
- Which stop is fragile and whether it has been delivered (needed to know the current cost of mud and ford).

## Summary table

| P | E | A | S |
|---|---|---|---|
| all stops delivered; minimum total terrain cost; never out of fuel; few replans; win/draw/loss vs blocker | 34x34 grid with terrain costs 5/7/8/9, 25.6% blocked; 314 one-way pairs; depot + 5 stations; slip 0.20; blocker rival (depth 5); fragile cargo (2x on mud/ford until the fragile stop is delivered) | move N/S/E/W; deliver and refuel on entry; replan | terrain map, one-way flags, stations, stops, own position, fuel gauge, delivered set, rival position, slip outcome |

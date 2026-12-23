# The foundation explained: the city as a service

Every project task (rival, scheduling, risk, day simulation, dispatcher) needs the same few things from the OEL:
"how expensive is it to drive from here to there?" and "give me a route through these cells". The spec asks for
exactly two functions, `plan(start, goals)` and `cost(a, b)`. The foundation builds them on top of the OEL code, plus the
named places (road segments, districts) and the parcels.

Regenerate the outputs: `python -m src.project.foundation` → `report/tables/T0_city_facts.md`, `report/figures/T0_city_map.png`.

## Files, one by one

### `src/project/instance.py`: the project config
- `EXTENSION` is the dictionary the instructor's generator prints under `"project_extension"`. We never type those numbers by hand:
  they come from `make_project_extension(CMS_IDS)`.
- `ProjectConfig` is one frozen dataclass holding **every** project parameter. The fields at the top come from the generator
  (fleet 3, capacity 4, 31 parcels/day, ...). The fields at the bottom are **our** documented choices (class mix, slot length, seed tag).
  For a viva change we write `PROJECT.with_(charging_bays=2)` and rerun. `oel` points to the OEL `Config`, so the city is the same.
- `can_carry`, `capable_vehicles` answer constraint (b) of the CSP: who may carry a cold-chain parcel? Only vehicle 0.
- `validate()` lists problems with a changed config in plain words (used by the viva mode and the dashboard).

### `src/project/api.py`: `cost(a, b)` and `plan(start, goals)`
- `city()` builds, once, everything about the map that never changes: the free cells connected to the depot, the legal moves out of each cell
  (one-way streets applied), terrain costs, rough cells (mud/ford) and the charging stations.
  **The stations are the OEL's** (depot + 5). The OEL chose them for its own three stops (it bans stop cells and checks a tour for exactly those stops),
  so a planner for *any* goals must keep them fixed (decision D-12). Otherwise the stations would move every time the goals change.
- `CostModel` describes how a move is priced: `fragile=True` (mud/ford ×2, our OEL third twist), `risk=RiskLayer` (cell cost
  × (1 + λ·P(delay)), Task 3) and `closed=cells` (road closure, Task 4). **All three can only make a move more expensive or forbid it.**
  That is why the OEL heuristic, built from plain terrain costs, is still a lower bound (admissible) under every model.
- `cost(a, b)` runs **our own Dijkstra** from `a` (a priority queue, see `_dijkstra`) and returns the cheapest travel cost to `b`.
  It respects one-way streets, so `cost(a, b)` and `cost(b, a)` can differ (depot→(14,24) is 182, the way back is 175).
  Results are cached per (source, model), because the CSP asks the same question thousands of times.
- `path(a, b)` returns the cells of that cheapest path, and `burn(a, b)` the fuel burned on it (terrain cost of every cell entered).
- `plan(start, goals)` is the **OEL planner unchanged**: it builds a `DeliveryProblem` whose state is (cell, delivered-bitmask, fuel) and
  runs the OEL A* with our own heuristic. Two small new twists plug into the OEL `TwistStack`:
  `FragileSetTwist` (the fragile surcharge while *any* fragile parcel is still on board, needed because a trip can carry several) and
  `ModelTwist` (closures and risk multipliers inside the search). Check: `plan(depot, OEL stops)` returns **418 with 4,355 expansions**,
  exactly the OEL result (407 without fuel, 359 without the fragile parcel).
- `leg(a, b, fuel)` is the **fuel-aware drive** the scheduler and the simulator use, because calling A* thousands of times is too slow.
  The van either drives straight if the tank allows, or goes through the cheapest chain of charging stations. Station-to-station hops are
  precomputed with Floyd-Warshall on the 6 stations (`_station_hops`). Two rules keep it honest:
  1. *Sound accounting*: it never counts the extra refuel you would get by accidentally crossing a station, so a leg it accepts is always really drivable (tested by replaying every cell).
  2. *Reserve rule*: it must arrive with at least `reserve(b)` fuel, the fuel needed to reach the nearest station from `b`. Without this rule the
     first version arrived at parcels so empty that only 9 of 31 vans could get home. It is the OEL's "stranded state" pruning used as a rule.
- `serviceable_cells()` are the cells a van can visit **and leave again** under the tank: some station reaches the cell and the van still has the reserve.
  **Only 438 of the 858 city cells (51 %) qualify.** Four of the first 31 random parcels were in cells no van could ever reach, because every
  station was more than one tank away. The fuel twist shrinks the delivery area (decision D-5b).
- `route_cost(route, model)` prices an existing route under a model, for comparing a plain route and a risk-aware route under the same prices.

### `src/project/city.py`: road segments and districts
- **Road segments** (targets of the `road_closure` disruption): `traffic(cell)` counts how many cheapest depot↔cell paths go through each cell.
  Starting from the busiest road cell (not the depot, a station or a depot neighbour), a stretch grows to 4 road cells, always taking the busiest next road cell.
  A stretch is kept only if the city stays **strongly connected** without it (closing it forces detours but never cuts anyone off) and it does not touch an earlier one.
  Result: S0 (south, traffic 1,772), S1 (south), **S2 (south-east, the one closed at slot 3)**, S3 (west).
- **Districts**: the two diagonals through the grid centre cut the city into north / east / south / west. They are the risk areas of Task 3 and give the dispatcher names ("the east corridor").

### `src/project/parcels.py`: the parcels and the slot length
- `generate(kind, day)` draws `n` parcels with `derived_rng("project:parcels:<kind>:<day>")`, so the same IDs always give the same parcels.
  Each parcel gets a destination (from `destination_pool()`: serviceable cells that are not the depot, a station or a segment cell), a class
  (70 % standard, 15 % fragile, 15 % cold chain, D-5) and a 3-slot window inside the 12-slot day.
  Day 0: 31 parcels (18 standard, 7 fragile, 6 cold chain). Stress: 149 parcels (102 / 26 / 21).
- **Slot length L = 495** (D-1): the median *fuel-aware* round trip depot→parcel→depot of the day-0 parcels, rounded up to a multiple of 5.
  This rule is fixed **before** any scheduling. We first used the plain round trip (median 302), but the drive vans really make is ~60 % longer
  because of station detours (median 492), so the slot length follows the real drive.

### `src/project/plots.py`, `output.py`, `foundation.py`
`plots.py` draws the maps of the report figures. The city is a picture (`src/project/art/`) painted once by the dashboard's own drawing code, so figures and dashboard look the same;
depot, stations, arrows, routes and parcels are drawn on top of it, because a viva change can move them. `output.py` holds the output folders (`report/`, `report/quick/`, `report/viva/`)
and the writers that put our names on every table and figure. `foundation.py` writes the table of city facts and the city map.

## Tests (`tests/test_foundation.py`, 17 tests)
OEL numbers reproduced (418 / 407 / 359, 4,355 expansions), plan routes legal under one-way and fuel, cost directed and equal to its path,
triangle inequality, cost models only raise costs, every day-0 leg replayed cell by cell (never runs dry, keeps the reserve), segments
disjoint / road / strongly connected, closure of segment 2 keeps every parcel reachable, districts partition the city, parcels
deterministic and valid, config validation, the slot-length rule.

## Five likely viva questions
1. **Why do `cost(a, b)` and `cost(b, a)` differ?** One-way streets: the cheapest path back may have to use different streets.
   Our Dijkstra follows the directed edges (`city().out`).
2. **Why does `cost` ignore fuel but `plan` doesn't?** `cost` answers "how long is the drive" for the time checks of the CSP and must be fast and cached.
   Fuel depends on what is in the tank *before* the leg, so it is handled by `leg()` (fast policy) and `plan()` (exact search over (cell, mask, fuel)).
3. **Why is the OEL heuristic still admissible with risk-aware costs?** Every risk multiplier is 1 + λ·P(delay) ≥ 1 and closures only remove moves,
   so true costs only go up. The heuristic is built from plain terrain distances, so it is still a lower bound.
4. **Why are only 51 % of the cells used as destinations?** Under the fuel twist, a cell more than one tank from every station (with the way back)
   can never be served. Generating parcels there would create undeliverable customers that no scheduler could fix. We report the shrinking.
5. **How long is a time slot and why?** L = 495 cost units, the median real (fuel-aware) round trip of a day-0 parcel. So a typical far
   parcel fills one slot and near parcels can share one. The rule was written down before any scheduling, so it is not tuned to make results look good.

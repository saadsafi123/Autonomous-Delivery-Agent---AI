# Stage 0 explained: setup, config, and the two twists

Group: Saad Safi (466810) | Muhammad Aitazaz Ahsan (457366) | Ehtisham Ahmed (486682) | Hina Mehboob (465967)

Instance `b4af44b6` (verified): 34x34 grid, start (29,15), stops (27,23), (14,24), (21,24), rival = blocker (depth 5), slip 0.20.

## 1. What we built (and what the numbers are)

| Thing | Result on our instance |
|---|---|
| One-way roads | 1256 road pairs in the start's component; target 25%; **actual 314 pairs = 0.250** (49 orientations were rejected and left two-way, then replaced by later pairs) |
| Cheapest tour without fuel rules | cost **323** (it was 288 with all roads two-way, so one-way streets already add 35) |
| Fuel | capacity 160, depot + 5 stations at (12,19) (14,29) (18,24) (20,20) (25,8), depot (29,15). Feasible on the first seed attempt |
| Cheapest tour with fuel | cost **359** (+36 detour to reach stations). One tank cannot do 323, so the twist really binds |
| State space `(pos, delivered, fuel)` | theoretical bound 858 x 2^3 x 161 = **1,105,104**. In practice only **239,919** states are reachable (after pruning stranded ones). UCS to the goal expanded **54,168** states in about 4 s. So UCS stays tractable. Reproduce with `python -m src.twists.verify` |

Why the practical number is so much smaller: fuel is not free. It equals the tank minus the cost since the last refuel, so many (pos, fuel) pairs can never happen. The stranded-state pruning removes 56k more.

## 2. File by file

**`src/config.py`**
- `MEMBERS`, `stamp()`: the group line. Every output prints it.
- `derived_rng(tag)`: a random generator seeded from the sorted CMS IDs plus a text tag. Same IDs + same tag always give the same numbers, a different tag gives independent numbers. This is how we get "random" things (one-way roads, stations) that the instructor can reproduce.
- `load_instance()` / `INSTANCE`: calls the instructor's `make_instance` (we never edit that file) and stores the result. `tests` check `instance_id == b4af44b6`.
- `Config`: ONE frozen dataclass with everything the viva might change: `slip_probability, stops, start, rival_type, rival_depth`, twist flags, `return_to_depot` (default False), `one_way_fraction`, `fuel_capacity`, `n_stations`, `seed_tag`. Change a value with `Config().with_(slip_probability=0.5)`; the original is untouched.
- `tagged(base, cfg)`: gives the plain tag (`"one_way"`) normally, and `"one_way:other"` if `seed_tag` is changed.

**`src/twists/graph.py`**: our own graph helpers: `free_neighbours`, `component` (BFS over free cells), `bfs_reach` (BFS on a directed graph), `is_strongly_connected` (one forward + one backward BFS from the root).

**`src/twists/base.py`**: the twist interface. A twist may override `neighbours` (which moves are legal), `step_cost` (cost of a move), and `init_extra`/`next_extra` (extra state, e.g. fuel; returning `PRUNED` forbids the move). `TwistStack.moves(pos, extras)` is the single function search code will call: it yields `(next_cell, cost, new_extras)` with all twists applied.

**`src/twists/one_way.py`**: `generate_one_way` lists road pairs, shuffles them with `derived_rng("one_way")`, and for each pair picks a direction and forbids the opposite one. It keeps the change only if the whole component is still strongly connected; otherwise the road stays two-way. It stops at the target count and records the actual fraction. `OneWayTwist.neighbours` removes forbidden moves (it changes the **transition model**).

**`src/twists/fuel.py`**: `FuelTwist` carries fuel in the state. Each move burns the terrain cost of the cell entered; a move you cannot afford is pruned; entering a station or the depot refuels to full (changes the **state space** and the transitions). `burn_on_slip` is the rule the simulator will use: a slipped move still burns fuel. `make_dead_fn` prunes stranded states. `_choose` tries seeded station sets until one passes both checks (a delivery exists; the fuel-free optimum is more than one tank).

**`src/twists/verify.py`**: `ucs_tour`, a from-scratch uniform-cost search over `(pos, delivered_mask, extras)` used to prove feasibility and to measure the state space. `reverse_dists` is a reverse Dijkstra. `python -m src.twists.verify` prints the stage-0 report with the stamp. The real Part-B planners come later in `src/search/`.

**`src/twists/third.py`**: a disabled hook for the third twist with the same interface. Set `third_twist=True` and it is a no-op until the twist is written. Only this file (and a Config field if needed) changes when the instructor approves it.

**`src/twists/build.py`**: `build_stack(cfg)` assembles the twists from the config flags.

## 3. Decisions to remember
- **Strong connectivity, not just "stops reachable"**: after a slip or replan the agent can be anywhere, and return-to-depot must always be possible. No cell is ever a trap.
- **Dead-state pruning is sound**: if fuel is below the cheapest cost to any station or any remaining stop, nothing useful can be reached, so the state can never finish.
- **Slip + fuel**: the planner assumes no slips; the simulator (a later stage) will burn fuel on slipped moves with `burn_on_slip`. A slip can therefore strand a plan that was feasible, which is a good failure-analysis case.
- Station feasibility is re-checked whenever the config changes (capacity, stops, flag), so a live viva change reruns in seconds. If a capacity is so large that one tank suffices, the code raises an error telling you to lower it, instead of silently running without the twist.
- Fixed a bug found by a test: `free_neighbours` assumed a square grid. The instance is square so results were unaffected, but it now handles any rectangle.

## 4. Five likely viva questions

1. **Why do you check strong connectivity instead of just "all stops reachable from start"?**
   Stops reachable from the start is enough for the first plan only. After a slip or a replan the agent is on some other cell, and with `return_to_depot` it must get back. Strong connectivity (everyone reaches everyone) guarantees no cell is a dead end. We test it with one forward and one backward BFS from the start: if the start reaches all and all reach the start, any cell reaches any other through the start.

2. **How does the fuel twist change the problem, and how big is the state space?**
   The state becomes `(position, delivered set, fuel)` and moves are legal only if fuel covers the entered cell's cost; stations reset fuel to full. The bound is 858 x 8 x 161 = 1.1M, but only 239,919 are reachable, and UCS to the goal expands 54k states in about 4 s.

3. **How do you know a delivery exists with fuel, and that the twist actually matters?**
   Our UCS over the fuel state space found a tour of cost 359, and the independent replay test walks that path checking fuel never drops below 0. Without fuel the optimum is 323 > 160, so one tank cannot finish; the stations are required.

4. **What does the achieved one-way fraction mean, and is it deterministic?**
   We aim for 25% of road pairs. 49 candidate orientations would have disconnected the graph and were left two-way, but the loop continues down the shuffled list, so the target was still met (314 of 1256 = 0.250). The order and directions come from `derived_rng("one_way")`, seeded by the CMS IDs, so it is identical on every run and on the instructor's machine. If the target cannot be met, the actual (lower) value is what we report.

5. **Why is stranded-state pruning safe, and what happens when a slip occurs under the fuel rule?**
   To refuel or deliver you must reach a station or a stop, which costs at least the shortest-path cost to it (computed on the one-way graph). If fuel is less than that for every station and remaining stop, none is reachable, so the state cannot finish. Pruning removes only hopeless states, so the optimal cost is unchanged. In the simulator a slipped move still burns fuel without moving us forward, so a plan that was exactly feasible can strand; the replanner must handle that.

---

# Addendum: third twist, fragile cargo with rough-terrain damage

## What it does
One stop's parcel is fragile. `Config.fragile_stop` holds it, picked reproducibly with `derived_rng("fragile")` (for our instance: **(21,24)**). While that stop is **not yet delivered**, entering a mud or ford cell costs `fragile_multiplier` (2) times its normal cost, so mud 8 becomes 16 and ford 9 becomes 18. After the fragile stop is delivered everything costs normal again. Fields: `fragile_enabled`, `fragile_stop`, `fragile_multiplier=2`, `rough_terrains=("mud","ford")`.

It changes **only the cost function**. It burns no extra fuel and adds nothing to the state.

## Changes to existing code (read these, they matter)
- **Interface:** the cost now depends on the delivered set, and `step_cost` did not receive it. `TwistStack.moves(pos, extras, delivered)` and `Twist.step_cost(..., delivered)` now pass the delivered bitmask (bit i = `Config.stops[i]`). The search already carries that mask in its state, so no new state is needed. The other two twists ignore it, and tests show their behaviour is unchanged.
- **Fuel soundness fix (found while planning this twist):** two pieces of the fuel twist silently assumed "travel cost = fuel burned". With fragile cargo that is false (travel cost goes up, fuel burn does not). So stranded-state pruning now measures distances with plain **terrain cost** (`reverse_dists(..., metric="terrain")`), and the "does the fuel twist bind?" check asks whether the tour with the least *terrain* cost exceeds one tank. Without the fix, pruning would have thrown away states that really can finish. A test checks the pruning decision is identical with the twist on and off.
- `third_twist` is replaced by `fragile_enabled`. **It defaults to False**, so all Stage 0 and Stage 1 numbers (323, 359, stations, etc.) still hold. Turn it on with `Config(fragile_enabled=True)`; when you do, every number in the docs that mentions a tour cost has to be regenerated (`python -m src.twists.verify` does it).
- Stations and one-way edges do not depend on the twist, so they are identical with it on or off (tested).

## Verification numbers (`python -m src.twists.verify`, also in `report/tables/stage0_twists.md` with the stamp)

| Setting | Twist off | Twist on | Extra | Delivery order |
|---|---|---|---|---|
| Fuel-free, fragile (21,24), x2 | 323 | 407 | +84 | unchanged: (27,23), (14,24), (21,24) |
| **With fuel rules**, fragile (21,24), x2 (our defaults) | 359 | 418 | +59 | unchanged: (14,24), (21,24), (27,23) |
| With fuel rules, fragile (14,24), x2 | 359 | 393 | +34 | unchanged |
| With fuel rules, fragile (27,23), x2 | 359 | 413 | +54 | **changed**: (27,23) first |
| Fuel-free, fragile (21,24), x3 | 323 | 477 | +154 | **changed**: (14,24), (21,24), (27,23) |
| Fuel-free, fragile (14,24), x3 | 323 | 427 | +104 | **changed** (same new order) |

- A fuel-feasible full delivery exists for every choice of fragile stop (all three found by UCS under the fuel rules).
- Honest note: with our default settings (fragile (21,24), multiplier 2) the optimal **order does not change**, only the cost does. The order flips when the multiplier is 3 or more, or when the first stop is the fragile one. Tests cover both cases and we do not claim more than that.
- On the default optimal route the parcel is carried for 37 moves and 7 of those cells are rough, which accounts for the +59 (`check_fragile_exposure`).

## `check_fragile_exposure(route)` (for the LLM tool in Part D)
Takes a list of cells. Returns `damage_cost` (extra cost from the surcharge), `rough_cells` (rough cells entered while carrying), `cells_carrying`, `delivered`, `delivered_at_step` and `route_cost`. It stops charging once the route reaches the fragile stop. It raises `ValueError` for an empty route or a step that is not a move to an adjacent free cell. Tests check its `route_cost` equals the UCS cost and an independent replay through `TwistStack.moves`.

## Three viva questions

1. **Why are your heuristics still admissible with the fragile twist?**
   The twist can only make a move more expensive: the multiplier is at least 1 (the code rejects anything below 1), and after delivery the cost returns to normal, never below it. A heuristic built from plain terrain costs is a lower bound on the true remaining cost without the twist, and the true cost with the twist is at least as large for every move and every delivered set. So `h <= true cost without twist <= true cost with twist`. Consistency survives too, because each step cost only went up. If someone set the multiplier to 0.5 this would break, which is why it is rejected.

2. **Why does the twist need no extra state?**
   Whether a rough cell is doubled depends only on "is the fragile stop already delivered?", and the delivered set is already part of the search state `(position, delivered set, fuel)`. The twist is a function of that existing state, so it adds no dimension. We tested it: the number of reachable states is identical with the twist on and off. Fuel is untouched because the surcharge is cost only; fuel burn still equals the terrain cost.

3. **How does the twist change the optimal delivery order?**
   Rough cells cost double *until the fragile parcel is delivered*, so delivering it early makes every later rough cell cheaper. The planner trades that against the ordinary distance between stops. At x2 with (21,24) fragile the saving is not worth a detour, so the order stays (cost 359 to 418). At x3 the fuel-free optimum changes from (27,23), (14,24), (21,24) to (14,24), (21,24), (27,23), which reaches the fragile stop (21,24) earlier. With fuel rules and (27,23) fragile at x2, that stop moves from last to first. The multiplier is the knob: bigger means more incentive to deliver the fragile parcel early.

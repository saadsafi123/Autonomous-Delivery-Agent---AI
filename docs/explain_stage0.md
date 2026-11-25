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

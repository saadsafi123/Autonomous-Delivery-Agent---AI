# Stage 2 explained: the delivery task as a search problem, and six from-scratch algorithms

Group: Saad Safi (466810) | Muhammad Aitazaz Ahsan (457366) | Ehtisham Ahmed (486682) | Hina Mehboob (465967)

Instance `b4af44b6`, all three twists on (one-way streets, fuel with stations, fragile cargo), slip not involved yet (the planners assume deterministic moves; the simulator comes later).

## 1. Results at a glance

Node counts, costs and moves are exact and repeatable. Times and memory vary a little per run; the saved table `report/tables/stage2_comparison.md` is the reference (it is stamped with the group line).

**FULL problem: 3 stops, three twists, fuel. One cap for every algorithm: 300,000 node expansions or 60 s.**

| Algorithm | Status | Cost | Moves | Expanded | Generated | Peak stored nodes | Peak memory |
|---|---|---|---|---|---|---|---|
| BFS | solved | 437 (+4.5%) | 54 | 53,849 | 130,041 | 56,790 | about 10 MB |
| UCS | solved | **418** | 54 | 49,335 | 119,940 | 52,688 | about 11 MB |
| A* (placeholder h) | solved | **418** | 54 | 25,010 | 59,943 | 27,140 | about 5.5 MB |
| Greedy (placeholder h) | solved | 456 (+9.1%) | 56 | 9,919 | 23,762 | 12,326 | about 2.8 MB |
| DLS (limit 54) | **did not finish within cap** | n/a | n/a | 300,000 | 585,637 | 133 | about 15 KB |
| IDS | **did not finish within cap** | n/a | n/a | 300,000 | 809,465 | 40 | about 4 KB |

- UCS gives **418**, exactly the number `verify.py` found in Stage 0, with the **same node count (49,335)**. A* with the admissible placeholder gives the same cost with about half the expansions.
- **BFS minimises moves, not cost.** On this instance its route also has 54 moves (the same as the cheapest route), but it costs 437, because it ignores that mud, ford and rough cells cost more.
- Greedy is fastest and worst: 9% over the optimum.
- DLS and IDS **did not finish**. We did not tune the cap; they hit the same cap as everyone else. IDS would have to search to depth 54; in the cap it only got through depths 0 to 13 and stopped while searching depth 14, because the number of paths grows exponentially with depth.
- Their memory is tiny (kilobytes against megabytes). That is the trade IDS and DLS make.

**REDUCED problem: 1 stop, start 10 moves away, no fuel rule** (one-way streets and fragile cargo still on), where DLS and IDS can finish:

| Algorithm | Cost | Moves | Expanded | Peak stored |
|---|---|---|---|---|
| UCS / A* | **82** | 10 | 46 / 19 | 61 / 26 |
| BFS / DLS / IDS / Greedy | 95 (+15.9%) | 10 | 44 / 13 / 243 / 12 | 58 / 23 / 23 / 23 |

All six find 10-move routes, but only UCS and A* find the cheapest one (82). The others return the first 10-move route they meet (95).

**Scaling on reduced problems** (`stage2_ids_scaling.png`, depth 4 to 20): IDS expansions reach about 70,000 at depth 18 while A* needs about 100, yet IDS never holds more than about 40 nodes while BFS and UCS hold 300+. Each depth uses a different start cell, so the curves are not smooth; the trend is what matters.

## 2. File by file

- **`src/search/problem.py`**
  - `DeliveryProblem`: state `(position, delivered bitmask, fuel)`. Fuel is `None` when the fuel twist is off. The fragile surcharge needs no field because it is computed from the bitmask. Goal: all stops delivered (and standing on the start if `return_to_depot`).
  - `successors(state)`: calls **only** `TwistStack.moves`, so one-way, fuel and fragile apply automatically. Stranded states are dropped here.
  - `replay(path)`: walks a path through the twist rules again and returns the cost; used by tests.
  - `reduced_config` / `reduced_problem`: build the small problems (one stop, start N moves away, picked with `derived_rng`).
- **`src/search/common.py`**: `Node` (state, parent, g, depth), `SearchResult`, `Budget` (the caps), `measure()` (runs the algorithm twice: once for time, once under `tracemalloc` for peak memory, because `tracemalloc` slows code down).
- **`bfs.py`**: FIFO queue, closed set, goal test when a node is generated. **`ucs.py`**: priority queue on g, goal test when popped, a dict of best g per state. **`astar.py`**: priority on g + h, same dict, reopens a state if a cheaper path appears. **`greedy.py`**: priority on h only, closed set.
- **`dfs_dls.py`**: iterative depth-first search with an explicit stack and a depth limit in moves. The cycle check is a set of the states **on the current path**. **`ids.py`**: limits 0, 1, 2, ..., reusing the same core.
- **`placeholder.py`**: test-only heuristic: 5 x Manhattan distance to the farthest undelivered stop. Admissible because every stop must still be reached and every move costs at least 5. A test checks it on 4,000 real transitions for consistency. **Stage 3 designs the real heuristic.**
- **`compare.py`**: runs everything, writes the stamped table and two figures.

## 3. Decisions and honest caveats
- **Same caps for everyone.** Reported as "did not finish within cap", never tuned.
- **DLS limit on the full problem = 54**, the fewest moves any solution needs (taken from BFS). That is the most generous honest limit, and it still did not finish.
- **Reduced problems drop the fuel rule**: a 10-move trip burns far less than one tank, so the fuel twist could not bind there. Each table row names its problem.
- **IDS can expand more than BFS** because it has no global closed set: a state can be reached again by a different path. That is the price of O(depth) memory.
- **One side fix:** the one-way streets were cached by start cell, but the result does not depend on it. They are now cached per component, so reduced problems reuse the same streets (a test checks the set is identical to Stage 0: 314 oriented, 49 rejected).
- Search goal tests: BFS at generation, UCS/A*/Greedy at expansion (needed for optimality of UCS and A*).

## 4. Five likely viva questions

1. **Why does BFS return a more expensive route than UCS?**
   BFS counts moves; every move is the same to it. Our moves cost 5 to 18 (terrain, plus the fragile surcharge). BFS finds a route with the fewest moves (54), but on our instance that route costs 437 while the cheapest one (also 54 moves) costs 418. On a tiny test grid the gap is bigger: a 4-move route through ford costs 32, a 6-move route over road costs 30.

2. **How does IDS avoid revisiting states, and why is its memory O(depth)?**
   It checks only the states on the current path (a set that grows and shrinks with the stack); there is no global closed set. So memory is the path plus the unvisited siblings, about branching x depth. We measured it: depth 4 to 20 gives 10 to 41 stored nodes, while BFS and UCS grow to 300+; on the full problem IDS held 40 nodes (about 4 KB) while UCS held 52,688 (about 11 MB). The cost is time: it re-searches shallow levels and can reach the same state by different paths.

3. **Why did DLS and IDS not finish on the full problem, and what did you do about it?**
   The solution is 54 moves deep and the number of paths grows exponentially with depth; without a closed set they cannot share work. Both stopped at the cap (300,000 expansions) that every algorithm shared; IDS had only reached depth 14 of 54. We report "did not finish within cap" and do not raise the cap until it passes. To still show their behaviour we ran them on reduced problems (one stop, 4 to 20 moves away), and each result says which problem it belongs to.

4. **UCS and A* must return the same cost. Why, and what would it mean if they did not?**
   The placeholder heuristic is admissible (never above the true remaining cost), so A* returns an optimal path like UCS. If A*'s cost were higher, the heuristic would be overestimating (inadmissible); if UCS's were different from the Stage 0 verification (418), one search or the twist rules would be wrong. We test both: UCS = A* = 418 = `verify.py`, with an identical expansion count for UCS.

5. **Why does the goal test happen at expansion for UCS and A*, but at generation for BFS?**
   For UCS and A* the cost of a node is only final when it is popped; a goal found at generation might be reached again more cheaply, so testing early could return a costlier path. BFS with unit steps has the shallowest node first, so the first goal generated is already the fewest-moves answer, and testing at generation saves one level of work.

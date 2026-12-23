# Part B explained: our heuristic, heuristic comparison, weighted A*, IDS under a memory limit

Group: Saad Safi (466810) | Muhammad Aitazaz Ahsan (457366) | Ehtisham Ahmed (486682) | Hina Mehboob (465967)

Instance `b4af44b6`, all three twists on, fuel on. True optimum **418**. The proof is in `docs/part_b_heuristic_proof.md`; every number below is in `report/tables/B_heuristic_comparison.md` (stamped). Times vary a little per run, node counts and costs do not.

## 1. The heuristic in plain words
At any moment the agent still has to deliver the remaining stops. We lower-bound the cost of that with three pieces and take the biggest valid bound:
1. **Nearest leg:** the cheapest way to reach the closest remaining stop (using real terrain costs and one-way streets, from a table computed once with our own Dijkstra).
2. **Tour term:** the cost of the cheapest "skeleton" (minimum spanning tree) that connects the remaining stops. Whatever order the agent visits them, its trip between them is at least that heavy.
3. **Farthest leg:** the cost of reaching the farthest remaining stop (a different bound; we take the max).

`h = max(nearest + tree, farthest)`. It ignores fuel and the fragile surcharge (that only lowers it), and it is never above the true cost. An optional **refuel term** (off in the main variant) says: if the fuel cannot even reach the nearest stop, the agent has to detour through a station first, so add that detour.

## 2. Results

**Exhaustive check on all 239,919 reachable states and 576,055 edges** (exact cost-to-go from a backward Dijkstra over the whole state graph):

| Heuristic | Admissibility violations | Consistency violations | h at start (true 418) | mean h / h* |
|---|---|---|---|---|
| own (nearest + MST + farthest) | **0** | **0** | **304** | 0.77 |
| own + refuel term | 0 | 0 | 304 | 0.80 |
| baseline 1: 5 x Manhattan to nearest stop | 0 | 0 | 50 | 0.32 |
| baseline 2: 5 x Manhattan to farthest stop | 0 | 0 | 120 | 0.40 |

24 sampled states re-solved with a forward UCS agreed with the table (0 disagreements); the test suite repeats this with 200+ states.

**A\* with each heuristic** (same problem, all return cost **418**, 54 moves):

| Heuristic | Precompute | Expanded | Search time | Peak memory | Peak stored |
|---|---|---|---|---|---|
| UCS (h = 0) | 0 | 49,335 | 5.2 s | 11.6 MB | 52,688 |
| baseline 1 | 0 | 32,918 | 3.5 s | 7.4 MB | 36,033 |
| baseline 2 | 0 | 25,010 | 2.0 s | 5.7 MB | 27,140 |
| **own** | **0.11 s** | **4,355** | **0.5 s** | **1.3 MB** | 5,962 |
| own + refuel | 0.11 s | 3,064 | 0.3 s | 0.8 MB | 4,475 |

Our heuristic expands about **6x fewer** nodes than baseline 2 and **11x fewer** than UCS. The precompute is paid once; a replan after a slip reuses the same table.

**Ablation preview** (Part E will redo it with confidence intervals): removing the MST term gives 14,074 expansions, removing the nearest leg 11,284, nearest leg alone 26,659. The farthest-leg term made **no difference** on this instance (4,355 with or without), so it is a safety net here, not a gain. The refuel term cuts expansions by 30% (4,355 to 3,064).

**Honest finding on consistency.** MST *without* the nearest leg is admissible but **not consistent** (365 violating edges, largest 39; MST alone 1,257, largest 125). Our A* re-opens states, so it still returned 418; see viva question 4.

## 3. Weighted A*: faster, sometimes worse
`f = g + w * h` with `w > 1` trusts the heuristic more than it should (it behaves as if `h` were too big, so it is no longer admissible). We ran it over **17 real scenarios** (the three possible fragile stops x multipliers 2, 3, 5; fuel capacity 120 and 200; six random stop sets from derived seeds) at w = 1.5, 2, 3, 5 (68 runs). Nothing was constructed to fail.

| w | Runs with a worse plan | Mean cost gap | Largest gap | Mean nodes saved |
|---|---|---|---|---|
| 1.5 | 1 of 17 | 0.7% | 11.9% | 60% |
| 2 | 4 of 17 | 2.6% | 26.7% | 75% |
| 3 | 7 of 17 | 6.3% | 30.9% | 82% |
| 5 | 6 of 17 | 5.7% | 50.6% | 84% |

- **At our defaults it never loses optimality:** fragile (21,24) x2 returns 418 for every w from 1.5 to 5 while saving 70% to 86% of the nodes. We report that as it is.
- **A real case that does:** make (27,23) the fragile stop (a valid variant of our instance). The optimum is 413 (3,852 expansions); weighted A\* with w = 1.5 returns **462 (+11.9%)** with 1,321 expansions (**66% fewer**). Larger gaps: +26.7% (fragile (27,23) x3, w = 2) and +50.6% (fragile (27,23) x5, w = 5), saving 76% and 89% of the nodes. 8 of the 17 scenarios show a worse plan for at least one weight.
- Bigger `w` is **not** always worse: in one scenario w = 3 returns +30.9% while w = 5 returns the optimum. Greedy-leaning search has no guarantee in either direction.

## 4. IDS vs A* under a memory budget
Reduced problems (fuel rule off) with 1 or 2 stops and solutions 4 to 20 moves deep. The budget is fixed before looking, by a formula: **4 x (depth + 1) stored nodes** (the most a path of that depth can hold on a 4-neighbour grid). "Stored" counts nodes in memory at once (the path and its unvisited siblings for IDS; frontier plus explored states for the others).

- **IDS always fits** (10 to 42 stored nodes) and returns the **fewest-moves** solution, the same number of moves as BFS. Its cost can be higher than the cheapest (for example 188 against 175 at depth 20).
- **UCS and BFS exceed the budget** from depth 7 to 12 onwards and end at 228 to 324 nodes at depth 20.
- **A\* with the weaker baseline heuristic exceeds it** on the 2-stop problems at depth 16 and 20 (72 and 88 against 68 and 84).
- **A\* with our own heuristic never exceeds it** (11 to 62 stored nodes). **A good heuristic removes most of IDS's memory advantage on these small problems.** We report this as it is.
- **What IDS pays in time:** at depth 20 it expands about 40,400 nodes where own-heuristic A* expands 33 to 42, roughly 1,000 times more (1.3 to 1.4 s against about 0.002 s). It cannot finish the real problem (54 moves) at all (Part B).

**How the current-path check avoids revisiting states.** IDS keeps a set of the states on the path it is currently following. Before pushing a successor it asks "is this state already on my path?" and skips it if so, so no loop can form. When it backtracks, the state leaves the set. There is no global closed set, so memory is the path plus siblings (`O(branching x depth)`), but a state can still be reached again by a different path, which is why IDS expands many more nodes.

## 5. What changed in the code
- `src/heuristics.py`: `OwnHeuristic` (switchable components, own Dijkstra tables, precompute time kept separately), `mst_edges` (the links of the tree, also shown in the app's *How it works* tab), `mst_weight` (their sum), the two baselines.
- `src/search/state_graph.py`: enumerate the whole reachable state graph, exact cost-to-go for every state, admissibility and consistency counts, forward-UCS cross-check.
- Search hooks: `weight` for A\*, `max_stored` for every algorithm (status `memory_limit`), `DeliveryProblem.from_state`, two-stop reduced problems.
- `src/search/heuristic_experiments.py`: the experiments, tables and figures (`python -m src.search.heuristic_experiments`, about 10 minutes).
- Tests: 54 new (155 in total) (hand-computed values, MST against brute force, exhaustive checks, return to depot, 10 fuzz instances, weighted A\* real case, memory budget, report stamps).

## 6. Six likely viva questions

1. **Why is your heuristic admissible?**
   Because it is built only from lower bounds. Real step costs are at least the terrain cost, so the shortest terrain-cost distance `d` is a lower bound for any leg; ignoring fuel removes restrictions, ignoring the fragile surcharge removes extra cost, symmetrising picks the cheaper direction. The agent must first reach some remaining stop (at least the nearest leg), then visit the others, which costs at least a minimum spanning tree over them; that is `nearest + MST`. It must also reach the farthest stop, so the farthest leg is another bound, and the maximum of lower bounds is a lower bound. We also checked it: on all 239,919 reachable states `h` was never above the exact cost-to-go (0 violations), and at the start `h = 304 <= 418`.

2. **What breaks if the slip probability goes up?**
   The bound itself stays valid, because a slip never makes a trip cheaper than the deterministic distance, so `h` is still a lower bound on the expected remaining cost. What gets worse is everything around it: the gap between `h` and the true expected cost widens (A\* would do more work if planning against slips); the deterministic plan stops being the best one in expectation; and a slipped move still burns fuel, so a plan that is feasible with little slack can strand the agent. With slip 0.2 and a 54-move plan we expect about 11 slips per delivery (0.2 x 54) and about 27 at slip 0.5 (arithmetic, not yet measured; Part C's simulator will measure the replans and extra cost). Each replan reuses the same distance tables, so the heuristic costs nothing extra to reuse.

3. **Why does weighted A\* return a worse plan?**
   With `w > 1` the priority `g + w*h` makes the search treat the heuristic as if it overestimated the remaining cost. The search then prefers nodes that look close to the goal over nodes with a cheap path so far, and the first goal it pops need not be the cheapest. It finds a goal sooner (66% to 90% fewer nodes in our runs) but without the optimality guarantee. Real example: with (27,23) fragile, the optimum is 413 and w = 1.5 returns 462 (+11.9%).

4. **Your ablation showed MST + farthest is inconsistent. What does that mean for A\*?**
   Admissible still means the first goal A\* pops is optimal *if* A\* may re-open states. Inconsistent means a state can first be reached by a worse path and later by a better one, so A\* has to re-open it (our A\* keeps the best g per state and does). We saw it still returned 418 but expanded more nodes (11,284 against 4,355). A version that never re-opens (a plain closed set) could return a worse plan with an inconsistent heuristic. The cause is that when a stop is delivered the MST can drop by more than the step cost; the nearest-leg term absorbs exactly that drop, which is why we keep both.

5. **When is IDS better than A\*, and when is it not? How does it avoid loops?**
   IDS is better when memory is the binding limit and the heuristic is weak: UCS and BFS need up to 324 nodes at depth 20 while IDS holds at most 42. It avoids loops by keeping a set of the states on the current path and skipping any successor already in it; it has no global closed set, so memory is `O(branching x depth)`. It is not better when you have a good heuristic: our A\* needed only 11 to 62 nodes, close to IDS, and expanded about 1,000 times fewer nodes. IDS also returns the fewest-moves solution, not the cheapest (188 against 175 at depth 20), and it cannot finish the 54-move real problem.

6. **Why is the refuel term admissible, and why is it off in the main variant?**
   If the fuel is below the nearest-stop distance, no stop can be reached before refuelling (fuel burned equals terrain cost, so any walk needs at least `d` fuel). So the agent must enter a station first and the part before the first delivery costs at least `d(pos -> station) + d(station -> some stop)`. Taking the cheapest station gives a valid, larger lower bound; the triangle inequality shows it is never below the plain nearest leg. The exhaustive check found 0 violations of admissibility and consistency with it on. It is helpful (3,064 against 4,355 expansions) but it is a separate component, so we keep it off in the main variant (as specified) and switch it on only for the ablation in Part E.

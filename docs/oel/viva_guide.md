# Viva guide

Saad Safi (466810) | Muhammad Aitazaz Ahsan (457366) | Ehtisham Ahmed (486682) | Hina Mehboob (465967)

Part (a) says exactly what to type when the examiner changes one parameter. Part (b) is the consolidated question list, grouped by Part A to E, with short answers
collected from `docs/oel/part_a_twists_explained.md` ... `part_e_ui_explained.md`. New to the project? Read `docs/oel/START_HERE.md` first.

---

## (a) Live changes

Always from the project root with the virtual environment active (`.venv\Scripts\activate`). Every command prints the stamp first and last, writes stamped tables to
`report/viva/` and prints the measured runtime. The viva mode runs: 1. the plan (A* with our heuristic) and its map, 2. the nine-row algorithm comparison (same caps for all),
3. a short paired game batch (6 games per agent, game agent and naive follower). A time guard stops the game batch early if 290 s are used, and says so.

| Examiner says | Command | Measured |
|---|---|---|
| "slip 0.5" | `python run_all.py --viva --slip 0.5` | 102 s (plan cost unchanged 418; the game batch loses all 6: the no-rival baseline already strands) |
| "move a stop" (here stop 1 to row 10, column 10) | `python run_all.py --viva --stops "10,10;14,24;21,24"` | 76 s (plan cost 418 -> 493, 64 moves) |
| "make another stop the fragile one" | `python run_all.py --viva --fragile-stop "27,23"` | 85 s (plan cost 413, 57 moves) |
| "switch the fuel twist off" | `python run_all.py --viva --no-fuel` | 35 s (plan cost 407, 235 A* expansions) |
| "switch one-way streets off" | `python run_all.py --viva --no-one-way` | 86 s (plan cost 406) |
| "rival depth 3" | `python run_all.py --viva --rival-depth 3` | 86 s (plan unchanged; only the game batch is affected) |
| "the rival must move every turn" | `python run_all.py --viva --stay 0` | 88 s (plan unchanged) |
| two at once | `python run_all.py --viva --slip 0.5 --no-fuel --rival-depth 3` | 42 s |

Other overrides: `--start "r,c"`, `--capacity N` (tank), `--no-fragile`, `--games N`. Wall-clock time of the whole command on the development machine (Windows, one process), measured once each; the longest is about 1.7 minutes, so there is a margin of three times against the 5-minute limit. The first call after a change that touches
the world (stops, twists, tank) is the slow one (the station set is re-checked for feasibility).

What the output tells you:
* An infeasible change prints a sentence and exits with code 2 (for example a tank so large the fuel twist would not bind: "lower the capacity or switch the twist off"; a stop on a blocked cell; a stop the depot cannot reach).
* After a world change the plan cost changes (418 is the assigned instance). Use the comparison table to say which algorithm is still fine (A* with our heuristic) and which hits the cap (DLS and IDS).
* In the game batch `baseline failed` counts games where the same agent already fails without the rival (fuel stranding, or with the fuel twist off, the 600-turn limit); with a high slip that is most of them, which is the honest answer to "what breaks at slip 0.5".
* Slip, rival depth and patience do not change the plan or the comparison, only the game batch. That is by design: the search assumes deterministic moves.

If the examiner prefers the UI: `streamlit run app/streamlit_app.py`, change the same parameter in the sidebar (any rerun is 1 to 5 s once the world is cached; the first world build is about 8 s).
To rerun everything instead: edit the field in `src/config.py` (`Config`) and run `python run_all.py --quick` (a few minutes) or `python run_all.py` (full, see the README for the time).

If something fails during the viva: read the last 20 lines of `report/run_log.txt` (full / quick mode) or the printed message (viva mode); every section is its own process, so one failing section does not stop the others.

---

## (b) Questions and short answers

### Part A: world model and agent (Labs 1, 3)

1. **Why does `table[-1]` break the vectorised cost map?** NumPy reads -1 as "last element", so a blocked cell would silently cost 9 (ford). We replace blocked codes by 0 for the lookup and overwrite with `inf` using `np.where`; a test checks every blocked cell is `inf`.
2. **Why is the speed-up only about 14x on 34x34 and 16-40x on larger grids?** The vectorised call takes about 0.04 ms and NumPy's per-call overhead is a big share; on big grids it is limited by memory traffic. The gain comes from running the per-cell work in C.
3. **How do you know the two cost-map versions agree?** `np.array_equal` in tests (real grid, synthetic sizes, rectangular and all-blocked grids) and the benchmark asserts equality before timing.
4. **Why utility-based and not goal-based, and why does a reflex agent fail?** Many plans reach the goal at very different cost (418 best vs 437 for the fewest-moves route); a utility ranks them. A reflex agent has no state: it cannot know which stops are done, how much fuel it needs to reach a station, or that a one-way street forbids the cheap neighbour.
5. **Is the environment deterministic? static?** Stochastic (slip 0.20, a slipped move still burns fuel) with a strategic rival; static while the agent thinks, semi-dynamic between turns; fully observable (fog was not assigned); discrete; multi-agent (agent plus rival); sequential.
6. **Why strong connectivity of the one-way graph?** After a slip or replan the agent can be on any cell; strong connectivity (one forward and one backward BFS from the start) guarantees no cell is a dead end. 49 orientations were rejected to keep it; the final one-way fraction is 314 of 1256 pairs = 0.250.
7. **How does the fuel twist change the problem and how big is the state space?** State becomes (position, delivered set, fuel); bound 858 x 8 x 161 = 1.1M, 239,919 reachable. The least fuel any tour burns is 323 > 160, so the stations are required.
8. **Why is stranded-state pruning safe?** A stranded state cannot reach any station or stop, so no goal is reachable from it; removing it cannot change the optimal cost.
9. **Third twist: why does fragile cargo need no extra state?** The surcharge depends only on "is the fragile stop already delivered?", which is already in the delivered bitmask. Reachable state counts are identical with the twist on and off. Heuristics stay admissible because the multiplier is at least 1 (the code rejects less).

### Part B: route planning (Labs 4, 5, 6)

10. **Why does BFS return a more expensive route than UCS?** BFS counts moves, not cost: fewest moves 54 costs 437; the cheapest route (also 54 moves) costs 418.
11. **Why does the goal test happen at expansion for UCS/A* but at generation for BFS?** UCS/A* are only sure of a node's cost when it is popped; BFS with unit steps has the shallowest node first.
12. **Why did DLS and IDS not finish on the full problem?** The solution is 54 moves deep, the number of paths grows exponentially, and without a closed set they cannot share work. They stopped at the cap every algorithm shares; we report "did not finish within cap" and ran them on reduced problems instead.
13. **How does IDS avoid revisiting states and why is its memory O(depth)?** It keeps only the states on the current path (a set that grows and shrinks with the stack); no global closed set. It held 40 nodes (about 4 KB) where UCS held 52,688 (about 11 MB). The price is repeated work.
14. **When is IDS better than A*?** When memory is the binding limit and the heuristic is weak. With our heuristic A* needs only 11 to 62 stored nodes at depth up to 20 (IDS 10 to 42) and about 1000 times fewer expansions.
15. **Why is your heuristic admissible?** It is built from lower bounds: shortest terrain-cost distances (ignoring fuel and the fragile surcharge only removes restrictions and costs); the agent must reach some remaining stop first (nearest leg) and visit the others (at least the MST of them), so nearest + MST is a bound; the farthest leg is another bound; a max of lower bounds is a lower bound. Checked on all 239,919 states: 0 violations; h(start) = 304 against 418.
16. **Why is the nearest leg included next to the MST?** MST without the nearest leg is admissible but inconsistent (365 violating edges; MST alone 1,257, Part B check); the nearest leg absorbs the drop when a stop is delivered. A* still returns 418 but re-opens states and expands more (11,284 against 4,355).
17. **Why does weighted A* return a worse plan?** With w > 1 the search behaves as if the heuristic overestimated; it reaches a goal sooner but the first goal popped need not be the cheapest. Real case: fragile stop (27,23): optimum 413, w = 1.5 gives 462 (+11.9%, 65% fewer nodes). Worst gap +50.6%.
18. **Why is the refuel term admissible and why is it off by default?** If fuel is below the nearest-stop distance, the agent must visit a station first: d(pos to station) + d(station to some stop) is a valid, larger bound. It is a separate component (3,064 against 4,355 expansions), so the main variant leaves it out and the ablation switches it on.
19. **What does the ablation show?** See `report/tables/E_ablation.md`: which components matter for the node count and which variants stay admissible (all that only drop a term or replace a true distance by a smaller one).
20. **Why 30 scenarios and why a confidence interval?** One instance proves nothing about the heuristic's behaviour; 30 seeded scenarios (3 to 5 stops, other depot, other stations) give a mean with a 95% interval, and runs that hit the cap are counted separately, not averaged.

### Part C: rival and games (Labs 7, 8)

21. **Why a reduced game?** The full grid with fuel and the rival is far too large for Minimax; we use a 7x7 window around the agent with waypoints from the A* plan.
22. **Why does pruning save fewer nodes with some move orderings?** Alpha-Beta cuts only when an earlier sibling already proved a bound. Best move first: many cuts; worst first: few. At depth 5: Minimax 17,044, default order 4,321 (74.6%), our order 2,640 (84.5%), worst order 10,771 (36.8%). The value never changes.
23. **What breaks if the slip probability becomes 0.5?** The search is deterministic, so every plan and every Minimax value is wrong about where the agent lands. Measured: about 434 slips, 870 turns and 6,259 fuel against 323 for a slip-free run, so a 160 tank strands 30 of 30 games. A fix would be a stochastic model (expectimax / MDP).
24. **Why bounded rival patience?** A rival that parks forever on a one-way corridor makes delivery impossible for everyone (property of the map); a rival that must move is nearly harmless (cost ratio 1.00 to 1.02). Patience 2 is in between and is a config field used identically by search and simulator.
25. **What is the evaluation function?** Five weighted features: cost still to pay to the remaining stops, rival pressure, missing fuel margin, fragile surcharge still ahead, and mobility (missing legal moves); weights were tuned by grid search on tuning seeds (almost every tuning game was lost, so the weights are weakly determined: said openly).
26. **Does game search help?** No. Against the patient rival the game agent was worse than the naive follower (slip 0: 12 wins / 5 draws / 13 losses against 12 / 18 / 0); at slip 0.20 both agents win 1 of 30. The Alpha-Beta implementation is sound; the limit is what a local window can do about corridors and fuel.
27. **Why does fuel stranding dominate losses?** Depot to the first station is 119 of 160 fuel, so 41 spare, and one slip burns about 13; baselines already strand in 8 / 16 / 23 of 30 games at slip 0.05 / 0.10 / 0.20 with no rival at all.
28. **How are win, draw, loss defined, and why paired?** Win <= 1.25 x, draw <= 2 x the same agent's cost on the same seed without the rival; absolute budgets measured the slip (0 of 30 games fit 1.25 x 418 at slip 0.20 even with no rival). Wilson intervals because with n = 30 and rates near 0 or 1 the normal interval leaves [0, 1].
29. **What does replanning after a slip cost?** About 13 fuel and 17 to 19 cost units per slip (measured), and a slip is an extra replan; see `report/tables/C_slip_replanning.md`.
30. **What would you change to win at slip 0.20?** Plan with the slip in the model (expected-slip fuel margin), price waiting as time, define budgets from the expected slip cost, make the planner rival-aware. None of these was tuned after seeing results.
31. **Why is waiting legitimate in a one-way corridor?** There is no other route and the rival's patience limit forces it to move; the stall rule makes the agent commit the moment the cell is free.

### Part D: LLM dispatcher (Lab 2)

32. **Why did the LLM fail on request 14?** The route was right (cost 472, fuel 380), but the model compared the cost 472 with the fuel limit 450 and told the user the limit was exceeded. Request 10 failed because it planned again without the 400 fuel limit and called 359 "above 400"; request 19 because it wrote a tool call as text instead of answering. 17 of 20 succeed.
33. **What does the validator not catch?** Valid but wrong values (stop 2 instead of 3), a constraint the user never asked for or the model omitted, a wrong tool choice, and a correct call misreported. It checks values against the instance, not intent.
34. **What improvement does the validator give?** On real model output none (17/20 with and without; the model corrected its one typo, and the three failures have valid arguments). In the controlled fault-injection experiment: 87 of 87 injected faults caught, 200/200 requests succeed with the validator against 182/200 without; with it off 64 of 64 faults reached a tool.
35. **How do you keep the LLM part reproducible without a key?** Temperature 0 and a committed disk cache keyed by model, system prompt, conversation, tools and request; `python -m src.llm.run` replays it; a missing entry is "not run", never invented.
36. **Why a route_id instead of the route?** A route has about 55 cells; copying it through the model invites typos and invented cells.
37. **Why can "avoid mud" be infeasible?** On this one-way maze every terrain lies on the way to some stop; avoiding mud (or any single terrain) leaves no stop reachable. The right answer is "infeasible", not a quietly relaxed route.
38. **Map the trace to Sense-Reason-Act.** Sense = request text, system prompt and every Observation; Reason = the model's Thought choosing a tool; Act = the Action (tool call); the Observation feeds back as the next Sense. See `docs/oel/part_d_llm_agent.md` and `report/traces/`.
39. **Which model and how many keys?** `gemini-3.5-flash-lite` is the primary model; fallbacks only on quota or outage; keys live only in `.env`; we report the count of keys, never their values.

### Part E: integration, UI and evaluation

40. **What does `run_all.py` do and how long does it take?** One command; each Part's generator runs as its own process, seeded from the CMS IDs; modes full, `--quick`, `--only`, `--viva`; it writes a run log with timings. The LLM parts replay the cache.
41. **How do you make sure a parameter change shows up within seconds in the UI?** Three caches: the world, the plan and comparison results keyed by `structural(cfg)` (slip and rival fields excluded), and the rendered PNGs.
42. **Why does a very large fuel capacity give a message instead of a plan?** The fuel twist only counts if the tank is smaller than the least fuel any tour needs (323). With a bigger tank it would change nothing, so the build raises "would not bind" and the UI says what to change.
43. **Where is the stamp and how do you know it is everywhere?** `config.stamp()` (from `oel_instance.py`, never hand-typed) is printed at the start and end of every generator, in every CSV/MD header, as a footer on every figure and at the top of every UI tab; tests check it.
44. **How are scenarios generated and what is discarded?** `experiments/scenarios.py`: `derived_rng` from the CMS IDs picks 3 to 5 stops, the depot, the fragile stop and a station draw; candidates where the fuel twist would not bind or no feasible station set exists are discarded and counted (`E_scenarios`).
45. **What do the experiments NOT show?** See `docs/oel/part_e_failure_analysis.md`: one grid, one rival type, one LLM model, runtime measured on one machine, 30 scenarios per cell, game agent never better than the naive follower.

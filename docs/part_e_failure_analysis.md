# Failure analysis

Saad Safi (466810) | Muhammad Aitazaz Ahsan (457366) | Ehtisham Ahmed (486682) | Hina Mehboob (465967)

For every failure mode: how often it happened, why, what would fix it. The numbers come from the tables named in each paragraph; the block at the end is
rewritten by `python run_all.py` (section `failure`) from the latest tables, so the scenario-study counts there are always the current ones.
"Assigned instance" means the 34x34 instance `b4af44b6` with 30 seeded games; "scenario study" means the 30 generated scenarios of Part E.

## 1. Fuel stranding

* **How often.** With no rival at all, the plan-following agent strands in 8 / 16 / 23 of 30 games at slip 0.05 / 0.10 / 0.20 (`C_paired_outcomes`, "baseline failed"). At tank 160 about 62% of
  all losses were strandings; at tanks 200 and 240 still 47% to 50% (`C_diagnosis_after_fixes`). The scenario-study counts are in the generated block below.
* **Why.** The optimal plan uses almost the whole tank: depot to the first station is 119 of 160 units, so 41 are spare, and one slip burns about 13 (measured 12.8 to 13.7). After two or three slips
  no station is reachable and replanning cannot create fuel. A bigger tank does not help much because the optimal plan stretches its legs to use the capacity.
* **Fix.** Plan with the slip in the model: keep an expected-slip fuel margin (about 13 units per expected slip), prefer routes through more stations even at higher cost, or add stations. Not tried: we
  fixed the design before the data and did not tune afterwards.

## 2. Rival standoffs (rolling blockade)

* **How often.** Against the patient rival (stay 2) at slip 0 the game agent lost 13 of 30 games, all of them standoffs; waits were 43% to 57% of the cost in stay-2 games (`C_paired_outcomes`, `C_diagnosis_after_fixes`).
  Against the must-move rival (stay 0) the effect is negligible: cost ratio 1.00 to 1.02.
* **Why.** The map is a one-way maze. In a corridor there is no detour, the rival walks ahead of the agent, and 83% to 90% of the waits are next to the rival. Waiting is priced at 8 per turn, so the rolling
  blockade becomes a budget loss. The game agent is bimodal (all-or-nothing), the naive follower never lost at slip 0; we did not isolate the cause of the bimodality.
* **Fix.** Rival-aware global replanning (close the rival's cell and replan with A*), pricing waiting as time with a time budget instead of distance cost (wait cost 0 gives 13 wins / 14 draws / 3 losses at slip 0,
  against 12 / 5 / 13 at wait cost 8, `C_wait_cost_study`), and a stochastic rival model. None was tuned after the fact.

## 3. IDS and DLS hitting the caps

* **How often.** On the full 54-move problem both stopped at the shared cap of 300,000 expansions (IDS had reached depth 14 of 54; `B_algorithm_comparison`). On the 10-move reduced problem both finish.
* **Why.** A branching factor of up to 4 and no global closed set: the number of paths grows exponentially with depth, and IDS also repeats every shallower level. They are the right tools for a small memory budget, not for this depth.
* **Fix.** IDA* (iterative deepening on f = g + h with our heuristic) would keep the O(depth) memory and cut the search to roughly A*'s frontier. Not built; the specification asks IDS itself.

## 4. Weighted A* returning a worse plan

* **How often.** On 17 hand-picked seeded scenarios, w in 1.5 / 2 / 3 / 5 returned a worse plan in 8 for some w and in none at the defaults; largest gap +50.6% (`B_weighted_astar_gap`). Real case: fragile stop (27,23), optimum
  413, w = 1.5 gives 462 (+11.9%) with 65% fewer expansions. Scenario-study numbers (w = 1.5): generated block below.
* **Why.** With w > 1 the search trusts the heuristic more than the path cost, so the first goal popped need not be the cheapest.
* **Fix.** Use w = 1 when cost matters (our admissible A* already takes about 4,000 to 5,000 expansions), or a bounded-suboptimal rule (w close to 1, with the guarantee cost <= w x optimum) when speed does.

## 5. LLM dispatcher: wrong tool, invented arguments, ignored constraints

* **How often.** 20 requests, one model (gemini-3.5-flash-lite), replayed from the cache: 17/20 succeed with the validator on and off. Unneeded tool calls in 5 runs (requests 3, 6, 7, 12, 17; 1.45 tool calls on average against 1.10 for the direct
  planner), 1 invented argument (the typo `avoid_terrens` in request 9, blocked by the validator and corrected), 1 ignored constraint (request 10), mean cost gap 0.35 % (`D_llm_requests`, `D_validator_on_vs_off`, `report/traces/`).
* **The three failures.** request 10 (fuel at most 400): after a correct plan the model planned again WITHOUT the limit and told the user that 359 fuel is "above 400" and infeasible; request 14 (stop 1 first, under 450 fuel, one forbidden cell): the route is right (cost 472, fuel 380) but the answer says it "exceeds" the limit, because the model compared the COST 472 with the FUEL limit 450; request 19 (stop 5, which does not exist): the final answer is a tool call written as text instead of a reply.
* **Why.** The model mixes up cost and fuel, which are two similar numbers in the same tool result, and nothing checks its last sentence. It also calls `simulate` after planning when nobody asked, and once mistyped an argument name. The tool echoes the constraints it applied, which let the model catch its own mistake.
* **Fix.** A stricter tool description (call `simulate` only when asked) and a tool schema with enumerated argument names (so a typo cannot be formed). For the three failures: let the program, not the model, write the cost / fuel / within-limit part of the answer, and compare the last plan with the limits the user gave. We did not change the prompts after seeing results.

## 6. Validator misses

* **How often.** In the fault-injection experiment 87 of 87 injected faults were caught (0 missed); without the validator 64 of 64 faults reached a tool and 18 of 200 requests failed (`D_validator_fault_injection`).
* **Why this is weaker than it looks.** The faults are generated by us, from the kinds the validator was written for (bad stop index, unknown terrain, wrong types, ...), so "0 missed" is partly circular. It does not catch
  valid-but-wrong values (stop 2 instead of stop 3), a constraint the model leaves out, or a wrong tool: it checks arguments against the instance, not intent. On real model output the validator's measured gain is zero (the model corrected its one typo, and the three real failures have valid arguments).
* **Fix.** Check the result against the request (did the route respect the stated constraints? the evaluator does this after the fact), and add a second check on constraints the user said but the model dropped.

## 7. What the experiments do NOT show

* One grid (34x34, fixed obstacles) and one rival type (blocker); the scenarios vary stops, depot, stations and rival start, not the map. Results for a chaser or interceptor are not measured.
* **The outcome definition was changed after a diagnosis** (Part C: absolute budgets measured the slip, so the primary outcome became paired). It is documented and the old definition is still reported, but it was not fixed in advance.
* The evaluation weights were tuned on games that were almost all lost (delivered 0 to 8%), so they are weakly determined; the game agent never beat the naive follower, so we cannot claim that game search helps.
* Wins at slip 0.20 are 0 of 30 in the assigned-instance study: under the absolute budgets the win limit cannot be met even without a rival or a fuel limit (0 of 30 games), so those numbers say little about the rival.
* Runtime and memory were measured sequentially on one machine (peak memory by `tracemalloc`, skipped when the first run was over 6 s, so memory means cover only the quick runs). Runs that hit a cap are excluded from the means and reported
  as DNF, which flatters the slow algorithms' averages; look at the DNF column.
* The scenario generator discards candidates where the fuel twist would not bind or no station set works within 15 attempts, so the scenarios are those where the twist is feasible, not all possible ones.
* LLM evidence: 20 requests, one model, temperature 0, replayed. Rare failures are not measured, and live behaviour with another model or key may differ.
* Confidence intervals are normal approximations (means) and Wilson (rates) over 30 scenarios; they quantify seed variation, not the choice of instance.

<!-- BEGIN GENERATED (experiments/failure.py rewrites this block) -->
## Current counts (generated by `python run_all.py`, section `failure`)

| failure mode | how often | source table |
|---|---|---|
| fuel stranding, slip 0.05 (game agent, 60 games over 2 patience values) | 41 of 60 games are lost because the fuel runs out; 40 of these already strand without the rival | E_game_scenarios_games |
| fuel stranding, slip 0.2 (game agent, 60 games over 2 patience values) | 58 of 60 games are lost because the fuel runs out; 58 of these already strand without the rival | E_game_scenarios_games |
| rival standoff (waits >= 30% of turns) | 11 of 240 games (stay 0: 2, stay 2: 9) | E_game_scenarios_games |
| fuel stranding in the baseline (no rival), assigned instance, 30 seeds | slip 0: 0/30; slip 0.05: 8/30; slip 0.1: 16/30; slip 0.2: 23/30 | C_paired_outcomes |
| DLS hits the cap | 1 of 2 problems (FULL) | B_algorithm_comparison |
| IDS hits the cap | 1 of 2 problems (FULL) | B_algorithm_comparison |
| UCS did not finish within cap (scenario study) | 11 of 30 scenarios | E_scenario_experiments_runs |
| A* baseline 1 did not finish within cap (scenario study) | 10 of 30 scenarios | E_scenario_experiments_runs |
| A* baseline 2 did not finish within cap (scenario study) | 7 of 30 scenarios | E_scenario_experiments_runs |
| Greedy (own h) did not finish within cap (scenario study) | 0 of 30 scenarios | E_scenario_experiments_runs |
| weighted A* (w = 1.5) returns a worse plan (scenario study) | 6 of 30 scenarios; mean gap over all 0.43%, max 5.7% | E_scenario_experiments_runs |
| Greedy returns a worse plan (scenario study) | 30 of 30 finished scenarios; max 78.7% | E_scenario_experiments_runs |
| weighted A* worse plan, hand-picked scenarios (w in 1.5/2/3/5) | 8 of 17 scenarios for some w; largest gap 50.6% | B_weighted_astar_gap |
| LLM dispatcher, validator OFF: wrong tool / invented argument / ignored constraint | 5 / 1 / 1 runs of 20 (success 17/20 (85%) [64, 95]) | D_validator_on_vs_off |
| LLM dispatcher, validator ON: wrong tool / invented argument / ignored constraint | 5 / 1 / 1 runs of 20 (success 17/20 (85%) [64, 95]) | D_validator_on_vs_off |
| validator misses (fault injection, controlled) | 0 of 87 injected faults not caught (87 caught) | D_validator_fault_injection |

<!-- END GENERATED -->

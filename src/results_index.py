"""Index of the saved results (report/tables, report/figures), grouped by Part A to E with readable titles.

Pure data (no streamlit), used by the UI tab "Saved results" and checked by tests/test_ui.py.
KEY_RESULTS = the 12 results that answer the main questions, with the finding in words (shown first).
Each entry of TABLES / FIGURES: (part, readable title, file stem). Tables are report/tables/<stem>.md (+ .csv), figures report/figures/<stem>.png.
"""
from __future__ import annotations

PARTS = {
    "A": "Part A: world model and agent formalisation",
    "B": "Part B: route planning (search algorithms and heuristic)",
    "C": "Part C: the rival agent (game search, slips, evaluation)",
    "D": "Part D: LLM dispatcher",
    "E": "Part E: scenario experiments, ablation, failure analysis",
}

TABLES = [
    ("A", "Cost-map benchmark: loop vs vectorised NumPy", "A_world_benchmark"),
    ("A", "Twist verification: one-way streets, fuel, fragile cargo", "A_twist_verification"),
    ("B", "Algorithm comparison: BFS, DLS, IDS, UCS, Greedy, A*", "B_algorithm_comparison"),
    ("B", "Heuristic comparison: admissibility checks, A* runs, weighted A*, IDS vs A* under a memory budget", "B_heuristic_comparison"),
    ("C", "Minimax and Alpha-Beta: node counts and pruning savings", "C_minimax_node_counts"),
    ("C", "Evaluation weights: tuning grid", "C_weight_tuning"),
    ("C", "Fuel reserve: tuning", "C_reserve_tuning"),
    ("C", "Slips and replanning: what the deterministic plan gets wrong", "C_slip_replanning"),
    ("C", "Primary outcomes: win / draw / loss with paired budgets", "C_paired_outcomes"),
    ("C", "Secondary outcomes: absolute budgets", "C_absolute_outcomes"),
    ("C", "Game agent vs naive follower (paired by seed)", "C_game_vs_naive"),
    ("C", "Robustness by slip probability", "C_robustness_by_slip"),
    ("C", "Rival patience: does game search help?", "C_rival_patience"),
    ("C", "Cost of a slip (extra fuel and cost, no rival)", "C_slip_fuel_cost"),
    ("C", "Budget definitions (sensitivity)", "C_budget_sensitivity"),
    ("C", "Fuel capacity (sensitivity)", "C_fuel_capacity_sensitivity"),
    ("C", "Price of waiting (sensitivity)", "C_wait_cost_study"),
    ("C", "Loss diagnosis: before the fixes", "C_diagnosis_before_fixes"),
    ("C", "Loss diagnosis: after the first fix pass", "C_diagnosis_after_pass1_fixes"),
    ("C", "Loss diagnosis: after the final fixes", "C_diagnosis_after_fixes"),
    ("C", "Loss diagnosis: before vs after", "C_diagnosis_before_vs_after"),
    ("C", "Best case under slips: no fuel limit, no rival", "C_pure_slip_no_rival"),
    ("D", "LLM dispatcher vs direct planner (20 requests)", "D_llm_requests"),
    ("D", "Every LLM mistake: wrong tool, invented argument, ignored constraint", "D_llm_failures"),
    ("D", "Validation layer on vs off", "D_validator_on_vs_off"),
    ("D", "Validator fault-injection experiment (controlled)", "D_validator_fault_injection"),
    ("D", "Bonus: the 20 requests per model", "D_llm_models"),
    ("E", "The 30 generated scenarios", "E_scenarios"),
    ("E", "Part B algorithms over 30 scenarios (mean with 95% CI)", "E_scenario_experiments"),
    ("E", "Part B algorithms: every run", "E_scenario_experiments_runs"),
    ("E", "Heuristic ablation over 30 scenarios", "E_ablation"),
    ("E", "Heuristic ablation: exhaustive admissibility and consistency check", "E_ablation_exhaustive"),
    ("E", "Heuristic ablation: every run", "E_ablation_runs"),
    ("E", "Game agent vs naive follower over 30 scenarios (Wilson 95% CI)", "E_game_scenarios"),
    ("E", "Game scenarios: every game", "E_game_scenarios_games"),
    ("E", "Game scenarios: scenario by scenario", "E_game_scenarios_head_to_head"),
    ("E", "Failure analysis: failure modes and how often they happened", "E_failure_summary"),
]

FIGURES = [
    ("A", "Cost-map benchmark: loop vs vectorised NumPy", "A_world_benchmark"),
    ("B", "Algorithm comparison", "B_algorithm_comparison"),
    ("B", "IDS scaling with depth", "B_ids_scaling"),
    ("B", "Heuristic comparison: A* nodes expanded", "B_heuristic_comparison"),
    ("B", "Weighted A*: nodes saved vs plan gap", "B_weighted_astar"),
    ("B", "IDS vs A* under a memory budget", "B_ids_vs_astar_memory"),
    ("C", "Minimax and Alpha-Beta node counts", "C_minimax_node_counts"),
    ("C", "Evaluation weights: tuning", "C_weight_tuning"),
    ("C", "Slips and replanning", "C_slip_replanning"),
    ("C", "Robustness by slip probability", "C_robustness_by_slip"),
    ("C", "Rival patience", "C_rival_patience"),
    ("C", "Old game results, before the fixes (replaced by Paired outcomes)", "C_game_results"),
    ("C", "Paired outcomes", "C_paired_outcomes"),
    ("D", "LLM dispatcher vs direct planner", "D_llm_requests"),
    ("E", "Heuristic ablation", "E_ablation"),
    ("E", "Algorithms over 30 scenarios", "E_scenario_experiments"),
    ("E", "Game agent vs naive follower over 30 scenarios", "E_game_scenarios"),
]


# The results to show first: (part, question, finding, how to read the table, file stem, proof).
# proof = pieces of text that must stand in the saved table; tests/test_ui.py checks them, so a finding can never disagree with its table.
KEY_RESULTS = [
    ("A", "Is the NumPy cost map faster than a Python loop?",
     "Yes. On our 34 x 34 grid the vectorised version is about 14 times faster, and on a 1024 x 1024 grid about 23 times.",
     "Compare the loop time with the vectorised time. Speed-up = loop time / vectorised time.",
     "A_world_benchmark", ["| 14x |", "| 23x |"]),
    ("A", "Do our three twists really change the problem?",
     "Yes. 314 of 1256 street pairs are one-way. A full tour needs at least 323 fuel but the tank holds 160, so refuelling is necessary. The fragile parcel raises the best cost from 359 to 418.",
     "Each heading is one twist, with its effect on the map, the fuel or the best cost.",
     "A_twist_verification", ["pairs 1256, oriented 314", "capacity 160", "needs 323", "off 359 -> on 418"]),
    ("B", "Which search algorithm is best on our map?",
     "UCS and A* find the cheapest route (418), and A* expands fewer nodes (25,010 against 49,335, here with a simple heuristic). BFS (437) and Greedy (456) return more expensive routes. DLS and IDS did not finish within the limit.",
     "First compare the cost (lower is better), then the expanded nodes (fewer = less work).",
     "B_algorithm_comparison", ["| UCS | solved | 418 |", "| A* | solved | 418 |", "25,010", "49,335", "| BFS | solved | 437 |", "| Greedy | solved | 456 |", "| DLS | did not finish", "| IDS | did not finish"]),
    ("B", "Is our own heuristic correct, and is it better?",
     "Correct: 0 admissibility and 0 consistency violations over all 239,919 reachable states. Better: A* expands 4,355 nodes, against 25,010 with the best simple heuristic and 49,335 for UCS. The cost is 418 in every case.",
     "Section 1 proves correctness (violations must be 0). Section 2 shows the work (expanded nodes).",
     "B_heuristic_comparison", ["| 239,919 | 576,055 | 0 | 0 |", "| 4,355 |", "| 25,010 |", "| 49,335 |"]),
    ("C", "How much work does Alpha-Beta save against Minimax?",
     "At depth 5 Minimax visits 17,044 nodes and Alpha-Beta with our move order 2,640. That saves 84.5 %, and both always give the same value.",
     "Each row is one search depth. \"Saved\" is the share of Minimax nodes that Alpha-Beta did not visit.",
     "C_minimax_node_counts", ["| 5 | 17044 |", "| 2640 |", "| 84.5 |"]),
    ("C", "What do slips do to the planned route?",
     "The plan predicts cost 418. With slip 0.05 the delivered runs really cost 506 on average (21 % more). With slip 0.2 only 7 % of the runs deliver everything and 93 % run out of fuel.",
     "Each row is one slip probability, without a rival. Compare the predicted cost with the real cost, then look at delivered and stranded.",
     "C_slip_replanning", ["| 418.0 | 506 | 21 |", "| 0.07 | 0.93 |"]),
    ("C", "Does our game agent beat the rival?",
     "Not reliably. Against the blocking rival (stay 2) it gets 12 wins, 5 draws and 13 losses in 30 games without slips, and 1 win with slip 0.2. The naive follower gets 12, 18 and 0 without slips, so game search does not improve the result here.",
     "Win = at most 1.25 times the cost of the same game without the rival, draw = at most 2 times, otherwise loss. \"Rival stay 2\" = the rival may wait two turns.",
     "C_paired_outcomes", ["| game agent | 0.00 | 2 | 30 | 0 | 12 (40%) [25, 58] | 5 (17%) [7, 34] | 13 (43%)", "| naive follower | 0.00 | 2 | 30 | 0 | 12 (40%) [25, 58] | 18 (60%) [42, 75] | 0 (0%)", "| game agent | 0.20 | 2 | 30 | 23 | 1 (3%)"]),
    ("D", "How good is the LLM dispatcher against the direct planner?",
     "The LLM solves 17 of 20 requests (85 %), the direct planner all 20. The mean cost gap is 0.35 %, and the LLM needs 1.45 tool calls per request instead of 1.10.",
     "The first table is the summary. The second has one row per request, and the last column names the problem found.",
     "D_llm_requests", ["17/20 (85%)", "| 0.35% | 1.45 |", "| 1.10 | 0 |"]),
    ("D", "Does the validator help?",
     "With deliberately injected wrong arguments, yes: it blocked all 87, and 200 of 200 runs succeeded, against 182 of 200 without it. In the 20 real requests it made no difference (17 of 20 both ways).",
     "This is a controlled test: we inserted the errors ourselves. Compare the rows \"validator ON\" and \"validator OFF\".",
     "D_validator_fault_injection", ["| validator ON | 87 | 87 | 0 |", "200/200", "182/200", "validator OFF 17/20", "validator ON 17/20"]),
    ("E", "Do the results hold on 30 other scenarios?",
     "Yes for route planning. A* with our heuristic finished all 30 with the cheapest route, UCS only 19 within the limit. Greedy is fast, but its routes cost 21.6 % more on average.",
     "Mean of 30 random scenarios with a 95 % confidence interval. DNF = did not finish within the limit, gap = extra cost over the cheapest route.",
     "E_scenario_experiments", ["| UCS | 30 | 19 |", "| A* own h | 30 | 30 | 0 |", "| 21.59 "]),
    ("E", "Which part of our heuristic matters most?",
     "The real road distances: with Manhattan distance instead, A* expands 2.76 times more nodes. Without the MST it is 2.16 times and without the nearest leg 1.71 times. The farthest leg hardly matters (1.01 times).",
     "Ablation = remove one part and measure again. \"Expanded vs full\" shows how much more work A* does without that part.",
     "E_ablation", ["| 2.76 ", "| 2.16 ", "| 1.71 ", "| 1.01 "]),
    ("E", "What goes wrong, and how often?",
     "Running out of fuel after slips is the main problem: with slip 0.2 the game agent loses 58 of 60 games because the fuel runs out, and all 58 also run out without the rival.",
     "One row per failure type, how often it happened, and the table the number comes from.",
     "E_failure_summary", ["58 of 60 games are lost because the fuel runs out; 58 of these already strand without the rival"]),
]


def entries(kind, part):
    """[(title, stem)] of one kind ('tables' or 'figures') for one Part letter."""
    src = TABLES if kind == "tables" else FIGURES
    return [(title, stem) for p, title, stem in src if p == part]

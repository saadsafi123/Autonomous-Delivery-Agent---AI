"""Readable titles of the saved project results (report/project/tables and figures), grouped by task. Pure data for the Results page;
tests/project/test_dashboard.py checks that every saved file is listed. Each entry: (task, title, file stem)."""

TASKS = {"T4": "Task 4: whole system", "T1": "Task 1: rival", "T2": "Task 2: scheduling", "T3": "Task 3: delivery risk", "T0": "City"}

FIGURES = [
    ("T0", "The city with depot, stations, road segments and districts", "T0_city_map"),
    ("T1", "Nodes searched by Minimax and Alpha-Beta", "T1_node_counts"),
    ("T2", "Schedule of day 0: which van, which slot", "T2_schedule_gantt"),
    ("T2", "Planned routes of day 0", "T2_daily_routes"),
    ("T2", "How min-conflicts repairs a schedule step by step", "T2_min_conflicts_curves"),
    ("T3", "The Bayesian network", "T3_network"),
    ("T3", "Sampling error against exact inference", "T3_sampling_error"),
    ("T3", "A route that changes because of the risk", "T3_route_change"),
    ("T4", "C0, C1 and C2 compared", "T4_config_comparison"),
]

TABLES = [
    ("T0", "City facts used by every task", "T0_city_facts"),
    ("T1", "Nodes searched by Minimax and Alpha-Beta at each depth", "T1_node_counts"),
    ("T1", "Games: wins, draws and losses with 95 % intervals", "T1_games"),
    ("T1", "How often slips force a new plan", "T1_replanning"),
    ("T1", "Tuning the weights of our evaluation function", "T1_weight_tuning"),
    ("T1", "Why Alpha-Beta loses some games", "T1_why_losses"),
    ("T2", "The constraints", "T2_constraints"),
    ("T2", "Backtracking and min-conflicts: assignments and run time", "T2_csp_methods"),
    ("T2", "Schedule of day 0", "T2_daily_schedule"),
    ("T2", "What MRV and forward checking bring", "T2_backtracking_ablation"),
    ("T2", "What MRV and forward checking bring: every run", "T2_backtracking_ablation_runs"),
    ("T2", "Min-conflicts over several seeds", "T2_min_conflicts_seeds"),
    ("T2", "The stress instance: all 149 parcels over several days", "T2_stress_days"),
    ("T3", "Probability tables of the network", "T3_cpts"),
    ("T3", "Answers of exact inference", "T3_queries"),
    ("T3", "Rejection sampling against exact inference", "T3_sampling_vs_exact"),
    ("T3", "How good the counted tables are", "T3_cpt_error"),
    ("T3", "How many routes change because of the risk", "T3_route_changes"),
    ("T4", "C0, C1 and C2 over 30 days: mean and 95 % interval", "T4_config_comparison"),
    ("T4", "Differences between C0, C1 and C2 on the same days", "T4_config_differences"),
    ("T4", "Every simulated day", "T4_config_runs"),
    ("T4", "On-time rate per district (fairness)", "T4_by_district"),
    ("T4", "The effect of risk-aware routes alone", "T4_risk_isolated"),
    ("T4", "Morning plans: trips and cost", "T4_planned_routes"),
    ("T4", "Log of day 0", "T4_day_log"),
    ("T4", "Dispatcher: the ten requests", "T4_dispatcher_runs"),
    ("T4", "Dispatcher: six trick requests", "T4_dispatcher_probes"),
    ("T4", "Dispatcher: every mistake", "T4_dispatcher_failures"),
]


def entries(kind, task):
    return [e for e in {"tables": TABLES, "figures": FIGURES}[kind] if e[0] == task]

# Requirements tracker (project PDF → stage → status)

Status: ⬜ pending · 🟨 in progress · ✅ done (with evidence: file / table) · ♻️ exists in the OEL, needs reuse/re-presentation

## General
| # | Requirement (PDF section) | Stage | Status | Evidence |
|---|---|---|---|---|
| G1 | Organise OEL code: `plan(start, goals)` returns a route, `cost(a, b)` returns travel cost (§1) | 1 | ✅ | src/project/api.py (plan = OEL A*, 418 reproduced; cost = own Dijkstra), tests/project/test_foundation.py |
| G2 | Instance from `oel_instance.py --project` + all member IDs (§3.1) | 0-1 | ✅ | new generator in repo root, src/project/instance.py (ProjectConfig), tests/project/test_generator.py |
| G3 | Own heuristic (OEL), own evaluation function, own BN tables, justified (§3.2) | 3-4, 10 | ✅ | heuristic (OEL), evaluation retuned (T1_weight_tuning), own network and tables (T3) |
| G4 | stamp() on every table, plot, console output, dashboard screen, report figure (§3.3) | all | ✅ | every table, figure, console output and dashboard screen |
| G5 | Live change of one parameter at the viva, rerun (§3) | 9 | ✅ | run_all.py --viva-project (1-2 min), dashboard sidebar |

## Task 1: Rival agent
| # | Requirement | Stage | Status | Evidence |
|---|---|---|---|---|
| T1.1 | Small game (e.g. 7×7 window), turns, Minimax then Alpha-Beta; rival type + depth from instance | 4 | ✅ | OEL src/game + src/project/rival/drive.py |
| T1.2 | Own evaluation ≥ 4 features, weights tuned by a small experiment | 4 | ✅ | T1_weight_tuning |
| T1.3 | Slip with instance probability; replan from the new position | 4 | ✅ | drive.py, day_sim.py |
| T1.R1 | Report: nodes searched by Minimax and Alpha-Beta at each depth | 4 | ✅ | T1_node_counts |
| T1.R2 | Report: ≥ 30 games W/D/L with 95 % CI | 4 | ✅ | T1_games (120 games) |
| T1.R3 | Report: how often replanning was needed | 4 | ✅ | T1_replanning |

## Task 2: Fleet scheduling (CSP)
| # | Requirement | Stage | Status | Evidence |
|---|---|---|---|---|
| T2.1 | Variables = vehicle and time slot of each parcel | 2 | ✅ | csp/model.py |
| T2.2 | Constraint table: (a) time window, (b) special classes → capable vehicles, (c) capacity, (d) travel time via OEL cost function, (e) limited vehicles at depot per slot, (f) one rule from a twist | 2 | ✅ | docs/project/task2_csp_model.md, T2_constraints |
| T2.3 | Daily instance (31) by backtracking + MRV + forward checking (own code) | 2 | ✅ | csp/backtracking.py, T2_daily_schedule |
| T2.4 | Stress instance (149) by min-conflicts (own code) | 2 | ✅ | csp/min_conflicts.py: 51 of at most 56 parcels (full solution impossible, D-3) |
| T2.R1 | Table: assignments tried + run time, each method on both instances | 2 | ✅ | T2_csp_methods |
| T2.R2 | Discussion: when each method works better | 2 | ✅ | docs/project/task2_csp_explained.md |

## Task 3: Delivery risk (BN)
| # | Requirement | Stage | Status | Evidence |
|---|---|---|---|---|
| T3.1 | BN ≥ 6 nodes: weather, rush hour, congestion, driver_fatigue, public_event, delay | 3 | ✅ | risk/network.py |
| T3.2 | Draw the graph | 3 | ✅ | T3_network.png |
| T3.3 | Run simulator ≥ 2,000 times, estimate every CPT by counting | 3 | ✅ | 5,000 runs, T3_cpts |
| T3.4 | ≥ 3 exact-inference queries in pgmpy, one shows explaining away | 3 | ✅ | T3_queries (Q4a/Q4b explaining away) |
| T3.5 | Own rejection sampling vs exact at 1,000 and 100,000 samples | 3 | ✅ | risk/rejection.py, T3_sampling_vs_exact |
| T3.6 | Risk-aware cost c × (1 + λ·P(delay)), λ = 1.43, used by the planner | 3 | ✅ | risk/risk_costs.py + api.CostModel |
| T3.R1 | Report: graph, CPTs, query results, sampling vs exact, one route that changes due to risk | 3 | ✅ | T3_* tables and figures |

## Task 4: Integrated system and dispatcher
| # | Requirement | Stage | Status | Evidence |
|---|---|---|---|---|
| T4.1 | Daily loop: CSP schedule → risk-aware routing per vehicle → vehicles move (slips + rival) → reschedule on each of the 3 disruptions | 5 | ✅ | fleet/day_sim.py, T4_day_log |
| T4.2 | LLM agent with 4 tools: plan_route, simulate, reschedule, query_risk | 7 | ✅ | dispatcher/tools.py |
| T4.3 | 10 plain-language test requests | 7 | ✅ | requests_10.json (+ 6 probes) |
| T4.4 | Check LLM arguments before a tool runs; note every wrong tool / invented value | 7 | ✅ | validator.py, T4_dispatcher_failures |
| T4.5 | C0 / C1 / C2 over ≥ 10 simulated days: on-time rate, total route cost, rival interceptions | 6 | ✅ | fleet/compare.py, 30 days |
| T4.R1 | Table: mean + 95 % CI for the three configurations | 6 | ✅ | T4_config_comparison |
| T4.R2 | Findings on dispatcher failures | 7 | ✅ | task4_dispatcher_explained.md, T4_dispatcher_failures |

## Deliverables (§6) and assessment (§7)
| # | Requirement | Stage | Status | Evidence |
|---|---|---|---|---|
| D1 | Repository with README, requirements file, one command reproducing all results | 0, 9 | ✅ | run_all.py (all) or --project-only |
| D2 | Dashboard (Streamlit): map, routes, schedule, risk values, rival, dispatcher | 8 | ✅ | app/control_tower.py: Live day (animated map), Schedule & routes, Risk, Rival game, Dispatcher, Results; tests/project/test_dashboard.py, test_ui_map.py |
| D3 | Report 8-10 pages IEEE: formal models (PEAS, CSP, network), implementation, results, limitations | 10 | ✅ | report/project/report/Project_report.pdf |
| D4 | Half-page ethics: who is affected by risk-delayed neighbourhoods / confidently wrong dispatcher; safeguards | 10 | ✅ | report, section Ethics |
| D5 | Demo: a normal day, a day with a disruption, one dispatcher request (5-7 min) + walkthrough + questions | 8, 10 | ✅ | docs/project/viva_guide.md (demo script) |
| D6 | From-scratch rule: backtracking, FC, min-conflicts, rejection sampling, search, Minimax, Alpha-Beta | all | ✅ | all core algorithms are own code |
| D7 | Every member can explain every line (viva guide) | 10 | ✅ | docs/project/*_explained.md, viva_guide.md |

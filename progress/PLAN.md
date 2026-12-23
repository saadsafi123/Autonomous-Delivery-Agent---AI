# Development plan: Smart City Delivery Control Tower (CS-370 semester project)

> This is the plan as it was written before the work started. The folders were simplified at the end (D-33): `report/project/` is now `report/`, `docs/project/` is `docs/`, `tests/project/` is `tests/`,
> `--project-only` is the default of `run_all.py`, `--viva-project` is `--viva`, and OEL files that the project does not use were removed.

This is the plan we follow while building the project. Work goes stage by stage, in order.
Each stage follows the repo's working style (CLAUDE.md): research, plan, implement, test, debug, review, then document and commit.

- Spec: `docs/specs/project/CS-370 AI — Semester Project Smart City Delivery Control Tower.pdf` (the PDF wins on any conflict)
- Instance: `python oel_instance.py --project 466810 457366 486682 465967` (values in `progress/project_instance.json`)
- Design choices: `progress/DECISIONS.md`. Requirement checklist: `progress/REQUIREMENTS_TRACKER.md`. History: `progress/PROGRESS_LOG.md`

---

## Rules that apply to every stage

1. **From scratch**: backtracking, MRV, forward checking, min-conflicts, rejection sampling, all search, Minimax and Alpha-Beta.
   pgmpy may be used only to build the Bayesian network and for exact inference. No python-constraint, OR-Tools, networkx path functions, simpleai or AIMA.
2. **Stamp on every output**: every table, figure, console log, dashboard screen and report figure prints `stamp()` from `src/config.py`.
3. **Config-driven**: every project parameter (fleet, capacity, λ, slot length, disruptions, ...) has one place in the config,
   so a live viva change reruns in under 5 minutes.
4. **Seeded**: every random choice uses `derived_rng(tag)` (sha256 of the CMS IDs + tag), so results reproduce exactly.
5. **OEL stays reproducible**: the OEL modules keep working and their tests stay green. Project code goes in `src/project/`.
6. **Per stage**: fast tests only (`-m "not slow"`) and `--quick` modes. The full regeneration happens in Stage 9 and the final review.
7. **Docs per stage**: `docs/project/<task>_explained.md` walks through each file and function in plain language, plus 5 likely viva questions with answers.
8. **Commit per stage**: the full test suite passes, then commit with the message `Project <stage>: <what changed>`, with **no Claude attribution line**. Update
   CLAUDE.md status, `progress/PROGRESS_LOG.md` and `progress/REQUIREMENTS_TRACKER.md` in the same commit.
9. **Honest results**: when something does not work (for example an infeasible stress instance), measure it and report it as it is. Never tune after looking at the test results.

## Target folder layout (built during Stages 0-1, extended in later stages)

```
project/                          (git branch `project`)
  CLAUDE.md                       rules + status (gets a Project section)
  README.md                       project-first; OEL section kept
  oel_instance.py                 the NEW 5.1 KB generator (adds --project; OEL output unchanged)
  run_all.py                      OEL sections + project sections (t1_*, t2_*, t3_*, t4_*), --project-only, --viva
  requirements.txt                + pgmpy
  progress/                       PLAN, DECISIONS, REQUIREMENTS_TRACKER, PROGRESS_LOG, analysis, instance json
  docs/
    specs/oel_original/           original OEL PDF + original generator
    specs/project/                project PDF, cut-down OEL PDF, project generator
    oel/                          OEL docs (moved from docs/ root; code references updated)
    project/                      project docs: formal models, task explanations, ethics, viva guide
  src/                            OEL core (config, world, heuristics, search/, twists/, game/, sim.py, llm/)
  src/project/
    instance.py                   load the project extension -> ProjectConfig (one editable dataclass)
    api.py                        plan(start, goals) and cost(a, b) (+ burn, risk-aware variants)
    city.py                       road segments (closures) and districts (risk areas), seeded
    parcels.py                    daily / stress / per-day parcel generator
    csp/                          model.py, backtracking.py (MRV + FC), min_conflicts.py, checker.py, experiments.py
    risk/                         world_sim.py (ground truth), network.py (structure + CPTs by counting),
                                  exact.py (pgmpy), rejection.py (own), risk_costs.py, experiments.py
    rival/                        experiments.py (Task 1: reuses src/game + sim; fleet + rival_swarm)
    fleet/                        day_sim.py, disruptions.py, baseline.py (C0), compare.py (C0/C1/C2)
    dispatcher/                   tools.py (4 tools), validator.py, requests_10.json, run.py, cache/
  app/
    control_tower.py              project dashboard (Streamlit)
    streamlit_app.py              OEL app (kept)
  report/                         OEL outputs (unchanged paths)
  report/project/                 tables/ figures/ traces/ report/ (T1_..., T2_..., T3_..., T4_... names)
  tests/                          OEL tests
  tests/project/                  project tests
```

---

## Stage 0: Setup and reorganisation
Goal: a clean working base on branch `project`. Nothing new is built yet.

1. Create `.venv` and install `requirements.txt` + `pgmpy`. If a pinned version does not exist for this machine's Python (3.13), relax that pin and record it.
2. Run the fast suite once to confirm the OEL baseline is green on this machine. Run the instance check (`b4af44b6`).
3. Replace the root `oel_instance.py` with the new generator. Check that the OEL output is identical (test) and that `--project` gives
   `progress/project_instance.json`.
4. Move the OEL docs into `docs/oel/` and update the 21 code references plus the README links. Create `docs/project/`. Point CLAUDE.md at the new spec paths.
5. CLAUDE.md gets a **Project** section: instance values, project rules, layout, naming (T1-T4), status block. README gets a project stub.
6. `.gitignore`: add `report/project/figures/`, `report/project/quick/`, `report/project/viva/`.
7. Fast suite green, commit `Project 0: setup, new generator, docs reorganised`, then **push branch `project`** to GitHub.

Done when: tests are green, the generator check passes, the branch is pushed, and the progress files are updated.

## Stage 1: Foundation (instance, API, city, parcels)
Goal: the shared building blocks every task calls.

1. `src/project/instance.py`: read the project extension from the generator and fill a frozen `ProjectConfig` dataclass
   (fleet, capacity, capabilities, classes, parcels/day, stress size, horizon, window width, bays, BN causes, λ, disruptions,
   plus our own fields: slot length, class mix, seeds). Overrides go through `.with_()` (for the viva).
2. `src/project/api.py`. This is the spec's required interface:
   - `cost(a, b)`: cheapest travel cost a→b on the twist-aware graph (one-way, terrain cost), using our own Dijkstra tables with lazy caching.
     Options: `fragile=True` (×2 on mud/ford), `risk=None|RiskMap` (multiplier per cell), `closed=set()` (road closure).
   - `burn(a, b)`: the fuel burned on that path (terrain cost only).
   - `plan(start, goals, ...)`: the optimal route through all goals with the OEL A* + own heuristic, with all twists (fuel and stations included).
     Returns route, cost, order and expanded nodes. Same options as `cost`.
   - First **check** that the OEL charging stations do not depend on the stop list. If they do, freeze them for the city (D-12).
3. `src/project/city.py`: 4 named **road segments** for road_closure (seeded, on cells the routes actually use, so a closure
   matters) and 4 **districts** (north/east/south/west) for risk. Both drawn on a figure with the stamp.
4. `src/project/parcels.py`: seeded parcel generator. Each parcel has an id, a destination (free cell reachable both ways from the depot),
   a class (standard / fragile / cold_chain, mix D-5) and a window start (window = 3 slots inside the 12-slot horizon).
   Daily instance = 31 parcels (`day 0`), stress = 149, and per-day sets for Task 4 (`day d`).
5. Measure the facts the CSP needs: the distribution of depot↔parcel costs and burns, and how far the stations reach.
   This fixes the **slot length L** (D-1) by a rule written down *before* any solving.
6. Tests: the API matches the OEL optimum (plan(depot, OEL stops) = 418), cost is asymmetric under one-way, triangle inequality holds,
   the generator is deterministic, closures/risk only increase costs. Doc `docs/project/foundation_explained.md`.

Done when: `plan`/`cost` are tested, the parcel sets are generated and plotted, and L is decided and recorded.

## Stage 2: Task 2, fleet scheduling (CSP)
Goal: formal CSP, backtracking + MRV + forward checking for the daily instance, min-conflicts for the stress instance.

1. **Freeze the formal model** (D-2 to D-4) in `docs/project/task2_csp_model.md`: variables X_p = (vehicle, slot); domains;
   a constraint table (a)-(f) with type (unary / binary / global), formula, and whether it can be decided on a partial assignment.
2. `csp/model.py`: unary pre-filtering (a, b); a cost cache for the (d)/(f) checks built from `api.cost`/`burn` so search stays fast.
   `csp/checker.py`: an **independent** full-solution checker that lists every violation. Every solver output goes through it.
3. `csp/backtracking.py`: chronological backtracking, **MRV** (tie-break: degree, then parcel id), value order (least constraining value, D-6),
   **forward checking**, which prunes only on constraints already decidable (sound pruning). Counters: assignments tried, backtracks, prunings, time. Caps on nodes and time.
4. `csp/min_conflicts.py`: random-but-seeded complete start, pick a conflicted variable, choose the min-conflict value (random ties),
   max steps, optional restarts. It records the conflict curve. On an **infeasible** instance it reports the minimum reached and
   compares it with our counting lower bound (the stress instance with 149 parcels is infeasible under any capacity reading, see D-3).
5. `csp/experiments.py`: both methods × both instances (daily 31, stress 149) → table T2_csp_methods (assignments tried,
   runtime, solved, final conflicts), MRV/FC ablation (plain BT vs BT+MRV vs BT+MRV+FC), conflict-curve figure, schedule Gantt figure.
6. Tests: hand-made tiny CSPs whose answers we know (solved by brute force), checker catches each violation type, FC never prunes a value
   that a solution uses (soundness test on small instances), min-conflicts is deterministic per seed.
7. Doc `docs/project/task2_csp_explained.md` with the discussion "when each method works better".

Done when: the daily instance is solved and checked, the stress result is measured and explained, and the T2 tables and figures carry the stamp.

## Stage 3: Task 3, delivery risk (Bayesian network)
Goal: a 6+ node BN learned from simulation, exact and approximate inference, risk-aware planning.

1. `risk/world_sim.py`: our **ground-truth** generative model of a delivery context (district, slot → weather, rush hour,
   public_event, driver_fatigue, congestion, delay). The hidden "true" probabilities are written in code and justified, and seeded.
2. `risk/network.py`: structure (D-7) Weather, RushHour, PublicEvent, DriverFatigue, Congestion, Delay (+ District as evidence if useful).
   Draw the graph (own matplotlib, stamped). **CPTs estimated by counting** from ≥ 2,000 simulated runs (Laplace smoothing, D-8).
   Compare the learned CPTs with the ground truth to show the error.
3. `risk/exact.py`: build the pgmpy model from our counted CPTs and answer ≥ 3 queries with Variable Elimination, for example
   P(Delay | rain, rush hour), P(Delay | public_event, missing weather), and the **explaining away** query
   P(PublicEvent | Congestion=high) vs P(PublicEvent | Congestion=high, RushHour=yes).
4. `risk/rejection.py`: our own prior sampling + rejection sampling. Compare with exact at **1,000 and 100,000** samples
   (estimate, absolute error, accepted samples, time; several seeds for spread).
5. `risk/risk_costs.py`: P(delay) per district and slot → cell multiplier `1 + λ·P(delay)` with λ = 1.43 → used by `api.plan/cost`.
   Note for the report: the OEL heuristic stays admissible, because the multipliers are ≥ 1, so costs only go up.
6. Find and show **one route that changes because of risk** (plain vs risk-aware route figure, costs of both under both cost models).
7. Tests: CPT columns sum to 1, counting matches hand counts on a tiny sample, rejection converges to exact (loose bound at
   100k), the risk multiplier is ≥ 1 and monotone in P(delay), explaining away holds in the learned network.
8. Doc `docs/project/task3_risk_explained.md`, tables T3_cpts, T3_queries, T3_sampling_vs_exact, figures T3_network, T3_route_change.

Done when: the network, tables, queries, the sampling comparison and the route-change example all exist and carry the stamp.

## Stage 4: Task 1, rival agent (reuse of the OEL Part C)
Goal: meet Task 1 with the OEL game code and connect it to the fleet.

1. Map every Task 1 requirement to the existing OEL code and tables (7×7 window, Minimax, Alpha-Beta + own ordering, 5-feature
   evaluation + tuning, slips + replanning, ≥ 30 games with Wilson 95% CI, node counts per depth). Write the mapping in the doc.
2. `rival/experiments.py`: regenerate the Task 1 tables into `report/project/` (T1_node_counts, T1_games_wdl_ci,
   T1_replanning, T1_weight_tuning) from the OEL modules, so the project report has its own stamped outputs.
3. Fleet hooks for Stage 5: the rival targets one vehicle (rule D-9, for example the nearest one), the vehicle inside the rival's window
   uses the game agent, the others follow their plans. **rival_swarm** (slot 8, 2 moves): the rival gets 2 moves per turn (D-10).
4. Optional, only if time allows: try one *pre-registered* fix to the OEL weak point (the game agent does not beat the naive follower).
   Report it either way.
5. Tests: the swarm gives the rival exactly 2 moves, target selection is deterministic, the reused tables regenerate.
6. Doc `docs/project/task1_rival_explained.md`.

## Stage 5: Task 4a, integrated daily simulation
Goal: one simulated day = CSP schedule → risk-aware routes → movement with slips and the rival → rescheduling on disruptions.

1. `fleet/day_sim.py`: time in cost units, slot = L. Each vehicle follows its trips cell by cell (OEL World rules: slips 0.20,
   fuel and stations, one-way, fragile surcharge). Delays are sampled from the risk ground truth. Events: delivered (on time or late), intercepted, stranded.
2. `fleet/disruptions.py`: road_closure (slot 3, segment 2: its cells become blocked and routes are replanned), vehicle_breakdown
   (slot 4, vehicle 0: its parcels return to the pool; **V0 is the only cold-chain vehicle**, so cold-chain parcels after slot 4 cannot be served
   and are reported as such, D-11), rival_swarm (slot 8). Each event triggers **rescheduling**: the CSP runs again on the undelivered parcels with the
   delivered/in-progress ones frozen.
3. Trace per day (CSV) + day summary: on-time rate, total route cost, interceptions, reschedules, undeliverable parcels.
4. Tests: a day with no disruptions and no slips follows the schedule exactly, each disruption fires in its slot, rescheduling never
   re-assigns delivered parcels, costs in the trace add up (audit like the OEL diagnose).
5. Doc `docs/project/task4_day_simulation_explained.md`.

## Stage 6: Task 4c, configuration comparison C0 / C1 / C2
1. `fleet/baseline.py`: **C0** = OEL planner only. Parcels go to vehicles by a simple rule (D-13) with no CSP, routes use plain costs.
   **C1** = C0 + CSP schedule. **C2** = C1 + risk-aware costs.
2. `fleet/compare.py`: ≥ 10 seeded days (more if time allows, for example 30) × 3 configs, with the same day seeds across configs (paired).
   Metrics: on-time delivery rate, total route cost, rival interceptions, as mean ± 95% CI (t-interval; Wilson for rates where it fits),
   plus paired differences.
3. Table T4_config_comparison and figure T4_config_comparison (stamped). Discussion of when each config helps.
4. Tests: identical seeds give identical days, C2 with λ=0 equals C1.

## Stage 7: Task 4b, LLM dispatcher
Goal: an LLM agent with 4 tools, 10 plain-language requests, argument validation and a failure log.

1. `dispatcher/tools.py`: **plan_route** (api.plan, optional stop order / avoid segment / risk-aware), **simulate** (day_sim
   from the current state for N slots), **reschedule** (CSP on the open parcels with a change: vehicle down, parcel added, closure),
   **query_risk** (BN P(delay) for a district/segment and slot, the exact answer).
2. `dispatcher/validator.py`: extends the OEL validator. It checks tool names, argument names, types and ranges, that cells exist and are free, that ids exist (vehicle,
   parcel, segment, district), slot range, and that values are not invented (an argument must trace to the request or an earlier observation).
3. Reuse the OEL ReAct loop, KeyPool/ModelPool, disk cache + replay and the mock LLM. `dispatcher/requests_10.json` holds 10 requests of
   increasing difficulty with hidden gold answers (including "deliver stop 3 first" and "is the east corridor risky now").
4. A live run once (needs `.env` keys on this machine), cached and committed. Replay is the default and needs no key.
   Log every wrong tool and invented value, plus validator ON vs OFF.
5. Tests with the mock / scripted LLM only (no network). The validator catches every injected fault type.
6. Doc `docs/project/task4_dispatcher_explained.md`, tables T4_dispatcher_runs, T4_dispatcher_failures, traces.

## Stage 8: Dashboard
`app/control_tower.py` (Streamlit), with the stamp in a banner on every screen. Tabs:
Overview (instance, members) · Map & routes (fleet routes, segments, stations) · Schedule (vehicle × slot Gantt, constraint check) ·
Risk (BN graph, district/slot risk heat-map, risk-aware vs plain route) · Rival (play a game, reuse the OEL UI) ·
Day simulation (normal day / disruption day, step through slots) · Dispatcher (type a request, replay or live) · Results (saved tables).
It must support the demo script: a normal day, a day with a disruption, one dispatcher request. Screenshot for the report.

## Stage 9: One command and the viva mode
1. `run_all.py`: project sections `t1_rival t2_csp t3_risk t4_day t4_compare t4_dispatcher`, plus `--project-only`, with the OEL sections kept.
2. `--viva` project overrides (for example `--lambda`, `--bays`, `--capacity`, `--fleet`, `--slip`, `--parcels`, `--disruption`) → a
   reduced rerun of every task in **under 5 minutes**, with the time measured.
3. Fresh-venv check: `pip install -r requirements.txt` then `python run_all.py --quick`.

## Stage 10: Report, ethics, viva prep, final review
1. `report/project/build_report.py` (reuses the OEL python-docx IEEE builder) → 8-10 pages: formal models (PEAS update,
   CSP, BN), implementation, results (tables read from `report/project/tables/*.md`, no hand-typed numbers), limitations,
   **half-page ethics** (neighbourhoods delayed by the risk model, a confidently wrong dispatcher, safeguards), team contributions.
2. `docs/project/viva_guide.md` (every module, likely questions, demo script 5-7 min + walkthrough 3-5 min).
3. Final review: the full slow suite, the full `run_all.py`, every output stamped, the requirements tracker all ✔, README complete. Then commit and push.

---

## Risks and how we handle them
| Risk | Handling |
|---|---|
| CSP checks call the planner too often (slow) | Precomputed / cached cost and burn tables per destination. A* only for final routes |
| Stress instance infeasible (149 parcels > capacity bound, D-3) | Counting bound proven in the doc. Min-conflicts reports its minimum vs the bound. Not hidden |
| Cold-chain parcels after V0 breaks down | Reported as unservable by rule D-11, shown in the demo |
| Day simulation too slow with game search | Game search only when the rival is inside a vehicle's 7×7 window. Quick mode with fewer days |
| Gemini keys / rate limits | Cache + replay (as in the OEL), mock LLM in tests, live calls only once |
| pinned versions vs Python 3.13 | Relax pins in Stage 0, record the versions used |
| OEL regressions | The OEL test suite runs before every commit |

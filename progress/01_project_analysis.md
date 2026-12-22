# CS-370 Semester Project: Smart City Delivery Control Tower (analysis before coding)

Written: 2026-12-22. Nothing has been coded yet. This file covers what the instructor asked for, what the OEL
already gives us, what is still missing, and a proposed order of work.

---

## 1. The instructor files and how they relate

| File (now in `instructor_docs/`) | Size | What it is |
|---|---|---|
| `oel_original/CS-370 ... OEL ... Fall 2026.pdf` | 471 KB | The **original OEL spec** we built. It has Parts A to E: world model, search, **rival game**, **LLM dispatcher**, UI and experiments. |
| `oel_original/oel_instance.py` | 2.6 KB | The original instance generator (same as the one in the repo, apart from line endings). |
| `project/CS-370 ... OEL ... Autonomous Delivery Agent.pdf` | 227 KB | A **cut-down OEL** (Parts A, B and C, where C is now "experiments and report"). The rival game and the LLM dispatcher are taken out and moved into the semester project. It seems to be the OEL version for later batches. We already did everything in it, and more. |
| `project/CS-370 ... Semester Project Smart City Delivery Control Tower.pdf` | 233 KB | **The project spec.** This is what we are building. |
| `project/oel_instance_project.py` | 5.1 KB | The original generator plus a `--project` flag. The OEL part uses hash characters `[:16]` and the project part uses `[16:32]`, so **our OEL city does not change** (checked: instance `b4af44b6`). |

The main point: the old OEL already covered the rival game (Minimax and Alpha-Beta), the slips and the
LLM dispatcher. Project Task 1 is therefore mostly reuse, and Task 4's dispatcher builds on the OEL's Part D.

## 2. Our project instance

Command: `python oel_instance.py --project 466810 457366 486682 465967` (full output in `progress/project_instance.json`)

OEL city (unchanged): 34x34 grid, road 5 / grass 7 / mud 8 / ford 9, start/depot (29,15), stops (27,23) (14,24) (21,24),
blocker rival with depth 5, slip 0.20, twists one_way_streets + fuel_limit_with_charging_stations, and our third twist, fragile cargo.

| Project setting | Value | Notes |
|---|---|---|
| fleet_size | **3** | |
| vehicle_capacity | **4** | parcels on board at once |
| vehicle_capabilities | V0: standard, cold_chain, fragile. V1: standard, fragile. V2: standard, fragile | **V0 is the only vehicle that can carry cold-chain parcels** |
| special_parcel_classes | cold_chain, fragile | `fragile` matches our OEL third twist, so we can reuse the rough-terrain cost rule |
| parcels_per_day | **31** | daily CSP, solved by backtracking + MRV + forward checking |
| stress_test_parcels | **149** | stress CSP, solved by min-conflicts |
| horizon_slots | **12** | |
| time_window_width_slots | **3** | |
| charging_bays | **1** | this is constraint (e): at most 1 vehicle at the depot per slot |
| bn_extra_causes | **driver_fatigue, public_event** | |
| risk_lambda | **1.43** | risk-aware cost = c x (1 + 1.43 x P(delay)) |
| disruptions | slot 3: **road_closure** of segment 2. Slot 4: **vehicle_breakdown** of vehicle 0. Slot 8: **rival_swarm** with 2 rival moves | |

### Things in this instance that need attention
1. **Vehicle 0 breaks down at slot 4, and it is the only vehicle that can carry cold-chain parcels.** After slot 4, no
   cold-chain parcel can be delivered. Rescheduling has to report these parcels as undeliverable, or (by a rule we
   choose and justify) move them earlier. This makes a good demo and report point.
2. **The stress test may have no solution.** If capacity is read as "at most 4 parcels per vehicle per slot", the fleet
   can handle at most 3 x 12 x 4 = **144** parcels, which is fewer than 149. Min-conflicts would then never reach 0 conflicts. We have to
   fix the meaning of capacity (per slot, or per trip from the depot) before building the model, and either way
   report the result honestly.
3. The spec does not say what a "road segment" (for road_closure targets 0-3) is or how long a "time slot" is. We have to
   define both ourselves, seeded from the CMS IDs, like the one-way streets and stations in the OEL.
4. The PDF says "the CMS IDs of all three members", but we are four. The OEL already passes all four IDs, and the instance matches.

## 3. What each task needs and what the OEL already has

| Task | Requirement | Already in the OEL repo | Still to do |
|---|---|---|---|
| Setup | `plan(start, goals)` returns a route; `cost(a, b)` returns the travel cost | `GameContext.plan(state)`, `GameContext.dist(a,b)`, `DeliveryProblem`, `astar` | A small public module (for example `src/api.py`) with exactly these two functions, cached, honouring all twists and (later) risk-aware costs |
| **T1 Rival** | 7x7 window game, Minimax + Alpha-Beta, own eval >= 4 features + tuning, slip + replanning, node counts per depth, >= 30 games W/D/L with 95% CI, replanning frequency | **All done** in OEL Part C (`src/game/`, `src/sim.py`): 5-feature eval, own move ordering, Wilson CIs, node counts at depths 2-5, paired outcome definition | Reuse and re-present. Possibly: the rival meets several vehicles, the `rival_swarm` disruption (2 extra rival moves). Known weak point: the game agent does not beat the naive follower (OEL finding). We could try to improve it, but it is optional. |
| **T2 CSP** | Variables (vehicle, slot) per parcel; constraints (a) time window, (b) special class to capable vehicle, (c) capacity, (d) travel time between consecutive parcels with the OEL `cost()`, (e) depot bays per slot, (f) one rule from a twist; backtracking + MRV + forward checking (daily, 31 parcels); min-conflicts (stress, 149); table of assignments tried + runtime for both methods on both instances | Nothing (only `cost()` via the planner) | Everything: parcel generator (destinations, windows, classes), constraint table, solvers written from scratch, experiments, discussion |
| **T3 Risk** | BN with >= 6 nodes (weather, rush hour, congestion, driver_fatigue, public_event, delay); draw the graph; simulate >= 2000 times and estimate CPTs by counting; >= 3 exact pgmpy queries, one showing explaining away; our own rejection sampling vs exact at 1,000 and 100,000 samples; risk-aware cost c x (1 + 1.43 P(delay)) used by the planner; an example route that changes | Nothing | Everything. pgmpy is allowed for building the network and exact inference only |
| **T4 Integration** | Daily loop: CSP schedule, then risk-aware routing per vehicle, then the vehicles move with slips and the rival, and rescheduling on each disruption | Single-vehicle simulator with slips and rival (`src/sim.py`) | Multi-vehicle day simulator, disruption handling, rescheduling |
| **T4 Dispatcher** | LLM agent with 4 tools (plan_route, simulate, reschedule, query_risk), 10 plain-language requests, argument validation, record wrong tools and invented values | OEL Part D: own ReAct loop, Gemini KeyPool/ModelPool, disk cache + replay, validator (13 error types), mock LLM for tests, tools plan_route / simulate / check_fragile_exposure | Add `reschedule` and `query_risk`, write 10 new requests with gold answers, extend the validator, run live once, cache the answers |
| **T4 Comparison** | C0 (OEL planner only), C1 (+CSP), C2 (+risk-aware costs), >= 10 days, on-time rate, total route cost, rival interceptions, mean + 95% CI | Wilson CI and experiment helpers | New experiment (C0 needs a simple non-CSP assignment, for example nearest-vehicle or round-robin) |
| Dashboard | map, routes, schedule, risk values, rival, dispatcher | Streamlit app with route / rival / algorithms / LLM / results tabs | New tabs: Schedule (CSP), Risk (BN graph + per-segment risk), Day simulation, Dispatcher with the 4 tools |
| Report | 8-10 pages IEEE, formal models (PEAS, CSP, BN), results, limitations, half-page ethics | `report/build_report.py` (python-docx, IEEE two-column) | A new report built with the same machinery |
| Reproducibility | one command, stamp everywhere, live parameter change at the viva | `run_all.py`, `stamp()`, one `Config`, `--viva` overrides | Add project sections and project config fields |

Rules to remember: backtracking, forward checking, min-conflicts and rejection sampling are **from scratch**.
No python-constraint, no OR-Tools, no networkx path functions. pgmpy is used only to build the BN and run exact inference.

## 4. Design decisions to take (my recommendation in **bold**)

> Superseded by `progress/DECISIONS.md` (the register we keep up to date). In particular, capacity is now read **per trip** with
> reload slots (D-2, D-3), and the stress instance is infeasible under every reading. The list below is the first draft, kept for history.

1. **Time slot length**: define one slot as a fixed amount of travel cost (for example derived from the OEL optimal
   tour 418 so a vehicle can do about 2-4 deliveries per slot). Constraint (d) then becomes:
   `cost(prev_parcel, next_parcel) <= slot_length x (slot_next - slot_prev)`, or the same within one slot's budget.
2. **Capacity meaning**: **at most 4 parcels per vehicle per trip, and a trip starts at the depot**. The depot is also
   the one charging bay, so constraints (c), (e) and (f) work together. The alternative, "per slot", is simpler, but then
   the stress test cannot be solved (144 < 149). Either choice is fine if we explain it.
3. **Constraint (f) from a twist**: **fuel**. Between two depot or charging visits, the fuel a vehicle burns along its
   assigned parcels (OEL fuel model, tank 160) must not exceed the tank. Another option is one-way: travel time is
   asymmetric, cost(a,b) != cost(b,a). That one comes for free from `cost()`, so it does not feel like a separate rule.
4. **Road segments**: **4 named corridors** (for example north, east, south, west, which matches the spec's own example
   "is the east corridor risky now"). They are picked by seeded RNG from the road cells. A road_closure on segment 2 blocks its cells.
   The same corridors carry the BN risk values, so query_risk and the dashboard can use them.
5. **BN structure**: Weather -> Congestion <- RushHour, PublicEvent -> Congestion, Congestion -> Delay,
   DriverFatigue -> Delay, Weather -> Delay. Congestion has two independent parents (RushHour, PublicEvent), which gives a v-structure, so
   **explaining away** can be shown: P(PublicEvent | Congestion) falls once we also observe RushHour.
6. **C0 baseline**: **each parcel goes to the nearest capable vehicle in round-robin order, with no time-window reasoning**.
   It uses the plain OEL planner and ignores slots.
7. **Code layout**: add a `src/project/` package (api, parcels, csp, bn, day_sim, dispatcher tools) and keep the OEL code
   untouched where possible, so OEL results stay reproducible.

## 5. Proposed order of work (each stage: plan, implement, test, document, commit)

0. **Setup**: create `.venv`, install requirements + pgmpy, run the fast tests, put the new `oel_instance.py` and the
   project PDF into the repo, add a project section to CLAUDE.md.
1. **API + project instance**: `plan(start, goals)`, `cost(a, b)`, load the project extension into Config, parcel
   generator for the daily (31) and stress (149) instances, corridor definitions.
2. **Task 2 CSP**: constraint table, backtracking + MRV + FC, min-conflicts, experiment table.
3. **Task 3 BN**: ground-truth simulator, CPTs by counting, pgmpy queries, explaining away, own rejection sampling,
   risk-aware costs, route-change example.
4. **Task 1 Rival**: reuse the OEL Part C, extend it for the fleet and rival_swarm, regenerate tables with the stamp.
5. **Task 4a**: daily simulation loop with the three disruptions, then C0/C1/C2 over >= 10 days with CIs.
6. **Task 4b**: LLM dispatcher with 4 tools, 10 requests, validation, failure log.
7. **Dashboard, run_all, report (8-10 pages IEEE), ethics, viva guide.**

## 6. Environment notes
- `.venv` is not in the repo (gitignored), so it must be created again. `requirements.txt` was pinned under Python 3.14; this
  machine's default Python is 3.13.7. The instance ID still matches with the system numpy.
- `report/figures/` is gitignored. Figures are regenerated by `run_all.py`.
- Gemini keys live only in `.env` (gitignored), so the new machine needs its own `.env`. Cached LLM answers are committed,
  so replay works without a key.
- Repo rule (CLAUDE.md): commit messages use the form `<Part/Task>: <what>`, and **no Claude co-author line**.

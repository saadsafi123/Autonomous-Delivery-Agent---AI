# CS-370 Semester Project: Smart City Delivery Control Tower (built on our OEL)

Read this file fully at the start of every session. Two specs, the PDF wins if anything here conflicts:
- PROJECT (current work): `docs/specs/project/CS-370 AI — Semester Project Smart City Delivery Control Tower.pdf`
- OEL (finished, the code we build on): `docs/specs/oel_original/CS-370 AI — Open Ended Lab (OEL) Autonomous Delivery Agent Fall 2026.pdf`

## PROJECT (branch `project`): read progress/ first
- `progress/PLAN.md` = the plan we follow (stages 0-10). `progress/DECISIONS.md` = every design choice (D-0..). `progress/REQUIREMENTS_TRACKER.md`
  = PDF requirement -> stage -> status. `progress/PROGRESS_LOG.md` = dated log. Update log + tracker (+ decisions if changed) at the end of every stage, same commit.
- Instance: `python oel_instance.py --project 466810 457366 486682 465967` (new generator; OEL part unchanged, tested in tests/project/test_generator.py).
  Project extension: fleet 3, capacity 4, capabilities V0 {standard, cold_chain, fragile}, V1/V2 {standard, fragile}; classes cold_chain + fragile;
  31 parcels/day; stress 149; 12 slots; window width 3; 1 charging bay; BN extra causes driver_fatigue + public_event; risk lambda 1.43;
  disruptions slot 3 road_closure segment 2, slot 4 vehicle_breakdown V0 (the only cold-chain vehicle), slot 8 rival_swarm 2.
- Project rules (on top of the OEL rules below): backtracking, MRV, forward checking, min-conflicts and rejection sampling written from scratch;
  pgmpy ONLY to build the BN and for exact inference; no python-constraint / OR-Tools. Required interface: `plan(start, goals)` and `cost(a, b)`.
- Layout: new code in `src/project/` (instance, api, city, parcels, csp/, risk/, rival/, fleet/, dispatcher/); tests in `tests/project/`;
  docs in `docs/project/` (OEL docs moved to `docs/oel/`); outputs in `report/project/{tables,figures,traces}` named T1_..T4_ by task, never by stage.
- Commits: `Project <stage>: <what changed>`; push branch `project` after each stage. Same no-attribution rule as below.
- Python env: `.venv` only (never install globally). Fast installs: `.venv/Scripts/uv.exe pip install --python .venv/Scripts/python.exe <pkg>`.
- PROJECT STATUS (update every stage): Stage 0 done (86f9aca, pushed). Stage 1 done: src/project/{instance,api,city,parcels,plots,output,foundation}.py,
  tests/project/test_{generator,foundation}.py, docs/project/foundation_explained.md, T0_city_facts / T0_city_map. Key numbers: plan(depot, OEL stops) = 418
  (4,355 exp, = OEL); fuel network 438/858 cells; slot length L = 495; segments S0..S3 (S2 closed at slot 3); day 0 = 18 std / 7 fragile / 6 cold chain;
  stress 149 = 102 / 26 / 21. Fast suite 265 passed + 2 skipped (need report/figures from a full run_all).
  Stage 2 done: src/project/csp/ (T2_*; daily solved with 31 assignments by BT+MRV+FC, stress bound 56 of 149, min-conflicts serves 47-51; prune (d)/(f) only on FINAL trips, D-6b).
  Stage 3 done: src/project/risk/ (T3_*; 6-node BN from 5,000 runs, pgmpy exact, own rejection sampling, risk per 7x7 zone and slot, D-22; DayConditions is shared with Task 4).
  Stages 4-10 done: src/project/rival/ (drive.py = OEL game on fleet drives), fleet/ (day_sim, baseline = C0, compare), dispatcher/ (tools, validator, agent, run; committed cache),
  app/control_tower.py, src/project/viva.py, report/project/build_project_report.py, docs/project/viva_guide.md. Decisions D-23..D-32.
  Commands: `run_all.py --project-only` | `run_all.py --viva-project --slip 0.1` | `streamlit run app/control_tower.py` | `python report/project/build_project_report.py`.
  Pitfalls: cap solvers by COUNT, not seconds, inside the day simulation (reproducibility). Viva changes reach all modules only through the env variables TOWER_CITY / TOWER_PROJECT
  (read once in src/config.py and src/project/instance.py). Changing dispatcher prompts, tool specs or tool results invalidates the LLM cache (needs a --live run).
  Final check done: tests/project/test_requirements.py = one test per PDF instruction (run it after every change). D-31: evaluation weights rival 1, fuel 0.5, exits 3.
  Free dispatcher questions are cached in cache_free/ (gitignored); cache/ holds only the test requests.
  UI redesign done (UI 1-5, D-32): newest OEL merged into `project`; day_sim.Tape records a day (trace=True only, results unchanged); src/project/ui_map.py (data, no streamlit) feeds
  app/fleet_map.html (several vans, "day" and "lines" modes) and the OEL's app/city_map.html (rival game, dispatcher trip); painters are copied from city_map.html at run time by painters(),
  which needs the two section comments "small drawing helpers" and "playback state and camera" there. control_tower.py: 7 pages, only the open one runs, settings in S + the link (?page=..),
  light / dark button writes Streamlit's own localStorage key (stActiveTheme-<path>-v2, checked with streamlit 1.67) and reloads. Explained in docs/project/dashboard_explained.md.
  UI 6-9 (compact layout): the `default` of st.tabs must never change during a visit (else a click is lost, test_a_click_on_a_tab_is_never_lost); show_map() = loading note + map; settings in the popover what_if(), no sidebar;
  root font size and map height come from the CSS block (rem, --map), checked at 1280x590 and 1920x950; ui_map.plan_payload plays the schedule exactly as model.simulate_trip times it; a rival that gave up is drawn parked.
  Known quirk (not changed, it would change the T4 tables): the rival's hunt budget is renewed when the FIRST van's own clock reaches a new slot, which can be earlier than the other vans' clocks.
  Git: commit AND push every small step to `project`; never touch `main` (user rule, 2026-12-23).
  Open: the group fills in Team Contributions in the report.
- Keys: `.env` accepts `GEMINI_API_KEYS=k1,k2` and/or `GEMINI_API_KEY_1=..` .. `GEMINI_API_KEY_7=..` (merged by KeyPool.from_env).

## Group (this stamp must appear on EVERY plot, table, console log, UI screen and report figure)
Use `stamp(MEMBERS)` from `oel_instance.py`. Never hand-type it elsewhere.

MEMBERS = [
  ("Saad Safi", "466810"),
  ("Muhammad Aitazaz Ahsan", "457366"),
  ("Ehtisham Ahmed", "486682"),
  ("Hina Mehboob", "465967"),
]

## Fixed instance (generated by oel_instance.py; do NOT edit that file)
Command: `python oel_instance.py 466810 457366 486682 465967`
Expected output (verify on first run; if instance_id differs, STOP: numpy version problem):
- instance_id: b4af44b6, grid 34x34, obstacle_density 0.256
- terrain_cost: road 5, grass 7, mud 8, ford 9   (grid codes 0=road,1=grass,2=mud,3=ford,-1=blocked)
- start (row,col): (29,15); delivery_stops: (27,23), (14,24), (21,24)   [3 stops]
- adversary: blocker, search depth 5, slip_probability 0.20
- assigned twists: one_way_streets, fuel_limit_with_charging_stations
- third twist: Fragile Cargo with Rough-Terrain Damage (approved). Fragile stop (21,24), multiplier x2; while it is undelivered, entering mud or ford costs 2x. Cost-only (no extra fuel, no extra state). Config: fragile_enabled (default True), fragile_stop, fragile_multiplier, rough_terrains.

Known issues to keep in mind:
- PDF says 4-6 stops; the script yields 3-6. Our instance has 3. Do not change the script; mention in report.
- The script does NOT generate twist parameters or the rival's start. We generate them deterministically
  from the same hash via `derived_rng(tag)` in `src/config.py` (seed = sha256 of sorted upper-cased CMS IDs + tag).

## Hard rules from the spec
- Write from scratch: BFS, DFS/DLS, UCS, IDS, Greedy, A*, Minimax, Alpha-Beta. NO networkx shortest-path,
  simpleai, AIMA, gym solvers, or ready-made minimax packages. networkx drawing only.
- Allowed: numpy, scipy, pandas, matplotlib, streamlit/pygame/tkinter, LangChain or any LLM wrapper, Gemini.
- Both assigned twists AND the third twist must change the state space, cost function or transition model, not just the UI.
- Own heuristic (Part B) and own evaluation function (Part C, >=4 weighted features) must differ from textbook ones and be justified.
- Everything config-driven: slip probability, stop locations, twist flags, rival depth in ONE config so a live viva
  change reruns everything in < 5 minutes.
- `python run_all.py` regenerates every table and figure in the report, all seeded from the CMS IDs.
- Every member must be able to explain every line in the viva. Keep code simple, commented where non-obvious.

## Working style (user preference, follow always)
Research -> Analyze -> Plan -> Implement -> Test -> Debug -> Review -> Finalize.
- Plan before substantial changes. Implement incrementally; run tests after every step.
- On failure find the root cause, do not patch symptoms. Never claim something works without running it.
- After each Part/step write `docs/part_<a-e>_<topic>_explained.md`: plain-language walkthrough of each file/function
  (the user is a beginner at this lab work; assume step-by-step explanations are wanted) plus 5 likely viva questions with answers.
- Keep decisions brief but reasoned. Prefer robust, production-quality over quick hacks.

## Layout
src/config.py        instance loading, derived_rng, twist params, MEMBERS, one tunable config
src/world.py         NumPy grid, cost map (vectorised) + pure-Python loop version, benchmark
src/twists/          one module per twist (one_way, fuel, third) exposing neighbours()/step_cost()/state hooks
src/search/          bfs.py dfs_dls.py ucs.py ids.py greedy.py astar.py, common Node/State, metrics (nodes, time, memory, cost)
src/heuristics.py    own heuristic + 2 baselines + admissibility proof checks + consistency test
src/sim.py           stochastic simulator (slip, replan trigger counting)
src/game/            reduced rival game, minimax.py, alphabeta.py, evaluation.py, game_experiments.py (Part C tables/figures), paired.py, diagnose.py
src/llm/             tools.py, agent.py, validator.py, keypool.py (Gemini), requests_20.json, traces/
app/city_map.html    animated city map page used by the UI
app/streamlit_app.py UI (first screen: names, instance facts, tab guide; tabs named by Part)
src/results_index.py readable titles of every saved table/figure, grouped by Part A-E (used by the UI 'Saved results' tab)
experiments/         scenarios, ablation, CI stats, failure analysis
run_all.py  README.md (docs index in section 8)  requirements.txt  tests/  docs/  report/
Naming: report/tables, report/figures, report/traces and docs/ are named by PART and content (A_..., B_..., C_..., D_..., E_...; part_a_...md), never by stage.
run_all.py section keys: a_world a_twists b_search b_heuristic c_game c_diagnose d_llm d_fault e_scenarios e_ablation e_game e_failure.
Secrets: Gemini keys only in `.env` (GEMINI_API_KEYS=k1,k2,k3), `.env` in .gitignore, never print keys.

## Testing-speed rules (follow always; they change WHEN checks run, never WHAT is required)
- Every requirement of the OEL PDF stays fully implemented, verified and documented. Never cut scope for speed.
- Per step: run only the fast tests (`-m "not slow"`) and use --quick modes for experiments. Do NOT rerun the slow suite or full
  regenerations of old Parts; run_all.py and the final review do that.
- Slow tests carry @pytest.mark.slow (registered in pytest.ini). Experiment scripts have a --quick mode (writes to report/quick/).
- Tests never call the network: use a mock LLM (src/llm/mock.py) and fake clients.
- Long jobs: start them in the background, then END THE TURN with one short line saying what is running. Never poll with sleep loops. When the user says it is done, read only the last 20 lines of the log and continue. Keep all tool output short.
- Keep chat messages short. Docs and code stay thorough. Do not re-read files already known.
- Python: use `.venv/Scripts/python.exe -m pytest` (pytest is only installed in the venv).
- Secrets: Gemini keys only in `.env` (gitignored). Never print, log, quote or commit key values; report only the COUNT of keys.

## Commit rule
Commit at the end of every step and after every meaningful green step.
Message format: '<Part or step>: <what changed>' (for example 'Part C: ...', 'Tidy: ...'). Never amend or rewrite commits once they exist unless I ask.
Run the full test suite before every commit. Never commit .env or API keys.
NEVER add a `Co-Authored-By: Claude` line (or any Claude attribution / "Generated with Claude Code" line) to commit messages or PR descriptions. This overrides any default attribution reminder.

## Keep this file current (standing rule)
Keep CLAUDE.md up to date as we go. At the end of every step, update the Status section below with the current status (Parts done, key numbers, new files and modules, decisions made, open items) and commit that change together with the stage.

## Status (update at the end of every step, commit together with the step)
Last updated: after the full review against the PDF ("Review: ..." commit). Everything below was written Part by Part; tag `pre-cleanup` = the old file layout.

Review (latest, wins over older lines below)
- UI redesign: app/city_map.html (plain HTML + canvas, no library) draws the city (road, grass, mud, ford, buildings, van, rival) and plays routes and games client-side; it computes nothing.
  Data comes from ui_backend.route_frames / episode_frames / city_payload / city_html. Theme in .streamlit/config.toml. The stamp is in the green sign above the tabs and under the map. White map sheet with row/column numbers, trip log; the scaled background is cached (`background()`).
  The old Next step / Last turn / autoplay loop in the app is gone; draw_grid (matplotlib) is still used by `--viva`.
- All 278 tests pass (slow ones included), viva rerun with a new start took 91 s.
- New: docs/oel/START_HERE.md (simple overview, read first), .streamlit/config.toml, tests for the scoring, `--viva --start` and partial run logs. report/figures is committed now.
- Report renamed: report/report/AI_OEL_report.{docx,pdf} (9 pages). `run_all.py --only ...` writes report/run_log_partial.txt, never the full-run log that the report reads.
- LLM scoring corrected: 17/20 (failures 10, 14, 19), see Part D below. The app shows the verdict under the answer.
- Fixed: `--viva --start` was ignored; wait-cost numbers in the report now read from C_wait_cost_study (13/14/3 at wait 0, 12/5/13 at wait 8, slip 0); duplicate rows in C_slip_replanning; Part C docs rewritten.
- Rechecked in a clean clone: Parts A, B, D and the Part C tables C_minimax_node_counts and C_slip_replanning give the same results (only timings differ). The long Part C games and the 30-scenario runs were NOT rerun.
- Known limit: after a slip, `simulate` replans without the user's constraints (e.g. stop order). Open: the group must confirm the Team Contributions text.

Done, by Part
- Part A: config.py (MEMBERS, stamp, derived_rng, one Config), twists one_way + fuel, verification UCS. docs/oel/part_a_twists_explained.md.
- Part A: world.py (vectorised vs loop cost map + benchmark), docs/oel/part_a_peas.md, docs/oel/part_a_environment_and_agent_type.md. docs/oel/part_a_world_model_explained.md.
- Third twist (fragile cargo) + housekeeping: fragile_enabled default True, commit rule.
- Part B: Part B algorithms (BFS, DLS, IDS, UCS, Greedy, A*), DeliveryProblem, comparison table + figures. docs/oel/part_b_search_explained.md.
- Part B: own heuristic + proof (docs/oel/part_b_heuristic_proof.md), exhaustive admissibility/consistency checks, A* heuristic comparison,
  weighted A* on real scenarios, IDS vs A* under a memory budget. docs/oel/part_b_heuristic_explained.md.
- Part C: reduced rival game (7x7 window), Minimax + Alpha-Beta with own ordering, own 5-feature evaluation + tuning,
  simulator with slips + replanning, 30-game evaluations with Wilson CIs, slip sweep. docs/oel/part_c_rival_game_rules.md, docs/oel/part_c_rival_game_explained.md.

Key numbers (all three twists on, fuel on)
- Instance b4af44b6, 34x34, start (29,15), stops (27,23) (14,24) (21,24), blocker depth 5, slip 0.20.
- One-way: 314 of 1256 pairs (actual fraction 0.250, 49 orientations rejected). Fuel: capacity 160, depot + 5 stations
  (12,19) (14,29) (18,24) (20,20) (25,8); least fuel any tour needs 323. Fragile stop (21,24), x2 on mud/ford.
- Optimal tour: 418 (fuel-free 407). Twist-off comparisons: 359 (fuel, no fragile), 323 (one-way only), 290 (plain grid).
- Reachable (pos, mask, fuel) states: 239,919 (576,055 edges); 8,259 of them cannot finish (h* infinite).
- Part B search (cap 300k expansions / 60 s): UCS 418 (49,335 exp), BFS 437 (54 moves), Greedy 456, DLS and IDS did not finish.
- Own heuristic h = max(nearest + MST(undelivered), farthest): h(start) = 304 vs 418; 0 admissibility and 0 consistency violations
  over all states/edges. A* expansions: own 4,355, own + refuel term 3,064, baseline 2 (farthest Manhattan x5) 25,010,
  baseline 1 (nearest Manhattan x5) 32,918, UCS 49,335; all cost 418. Precompute 0.11 s.
- MST without the nearest leg is admissible but inconsistent (365 / 1,257 violating edges); A* re-opens, still 418.
- Weighted A* (own h), 17 seeded scenarios x w in 1.5/2/3/5: worse plan in 8 of 17 scenarios for some w; none at the defaults.
  Real case: fragile stop (27,23): optimum 413 (3,852 exp), w=1.5 gives 462 (+11.9%, 1,321 exp). Largest gap +50.6%.
- IDS vs A*, budget 4 x (depth+1): IDS always fits (10 to 42 stored) and is depth-optimal; UCS, BFS and A* with the baseline
  heuristic exceed it; A* with own h never does (11 to 62), but IDS expands about 1000x more nodes at depth 20.

Part D: LLM dispatcher (Part D)  (docs/oel/part_d_llm_agent.md, docs/oel/part_d_llm_dispatcher_explained.md; python -m src.llm.run = REPLAY from cache, no key)
- SDK google-genai; own Thought/Action/Observation loop; tools plan_route / simulate / check_fragile_exposure (routes by route_id); constraints wrapper
  (stop_order, avoid_terrains, max_fuel = total burn, forbidden_cells; defaults change nothing); validator with 13 error types; 20 requests with hidden gold
  (src/llm/requests_20.json); KeyPool (round robin, backoff + jitter per key and model), ModelPool (first model primary, fallback only on quota / rate limit /
  unavailable / not found), committed disk cache src/llm/cache (no keys), replay default, --live to call Gemini, --smoke.
- Smoke test: 14 keys found (count only); gemini-3.5-flash-lite and gemini-3.5-flash OK; gemini-flash-lite-latest 404 not found -> dropped (src/llm/dropped_models.json).
- Live run was stopped after 53 cached calls (49 flash-lite, 4 flash) because the free keys were being rate limited. Request 3 (main) was never answered = NOT RUN (excluded, not a
  failure); gemini-3.5-flash bonus column almost empty (1/20). No further live calls unless the user asks.
- Results (flash-lite, validator ON): 19/19 run requests succeed, mean cost gap 0.32 % (greedy request), 1.37 tool calls vs 1.10 direct; 4 runs called an unneeded tool; 1 invented argument
  (typo avoid_terrens in request 9, blocked by the validator, corrected); 0 ignored constraints. Validator ON vs OFF: 19/19 vs 19/19, gain zero on this data (model self-corrected from the
  applied_constraints echo). No real LLM failure exists in the data, so the docs do not invent one (viva "request 14": it succeeded, cost 472).
- Instance facts: avoiding any single terrain makes the stops unreachable (infeasible); min possible burn 304, cost-optimal tour burns 359 (fuel caps below 359 infeasible).
- Tests use OracleLLM / ScriptedLLM / fake clients (src/llm/mock.py); no key can appear in logs, traces, cache or docs (tested).


Part E: Streamlit UI (docs/oel/part_e_ui_explained.md, README "Running the UI"). `streamlit run app/streamlit_app.py`. Files: app/streamlit_app.py (widgets, caches, 5 tabs
Route planning / Play vs rival / Algorithm comparison / LLM dispatcher / Saved results / About, the stamp is shown ONCE in a banner above the tabs (overview()); figures keep it inside the image) and src/ui_backend.py (no streamlit: make_config, param_problems, structural() cache key,
get_context_safe -> message for infeasible settings, run_algorithm with caps, fuel_profile, draw_grid/draw_fuel/draw_bars with stamp). streamlit installed in .venv.
Decisions: slip/rival changes reuse world + plan (structural key); Play plays one seeded episode then steps through the trace; LLM replay uses default config (cache key contains the
system prompt); live checkbox only if keys exist (count only); figures cached as PNG bytes. Measured: A* 418 in ~1 s, UCS ~5 s, UI rerun ~4 s uncached; first world build ~8 s;
tank 20 takes ~25 s once to report "no feasible station set". Open: Part E (run_all.py, experiments, README full, report).

Part E: report/build_report.py (python-docx, two-column IEEE, PDF via Word COM; no LaTeX installed) -> report/report/AI_OEL_report.{docx,pdf}, 9 pages; report/mdtables.py reads
report/tables/*.md so no number is typed by hand; report/screenshots/ui_plan.png (headless Chrome of the live app); tests/test_report.py; docs/oel/part_e_report_explained.md. Team Contributions is filled (even split, see build_report.py; group may adjust). Was a
PLACEHOLDER for the group. Open: group fills Team Contributions; final review reruns slow suite + full run_all.py. Fast suite 260 passed.

Part E: experiments + run_all.py + docs (docs/oel/viva_guide.md, part_e_ethics.md, part_e_failure_analysis.md, requirements_checklist.md; README.md full; requirements.txt pinned)
- run_all.py: `python run_all.py` = FULL (12 sections, each its own process: a_world a_twists b_search b_heuristic c_game c_diagnose d_llm d_fault e_scenarios e_ablation e_game e_failure; run log
  report/run_log.txt with timings); `--quick` (report/quick/, ~10-14 min); `--only a,b`; `--list`; `--viva` + overrides (--slip --stops --fragile-stop --start --capacity --no-fuel
  --no-one-way --no-fragile --rival-depth --stay --games) = src/viva.py (plan + 9-algorithm comparison + 6 paired games per agent, report/viva/). Measured viva wall times 35-102 s (limit 300).
  Added --quick to src.world, src.twists.verify, src.search.compare, src.search.heuristic_experiments (they had none).
- experiments/: scenarios.py (derived_rng(f"scenario:{i}"); 3-5 stops, depot, fragile stop, station draw via NEW Config fields station_tag / station_attempt / station_attempts, slip+rival-start
  seed = tag; discards counted; cache experiments/scenarios_cache.json = 32 scenarios, 24 candidates discarded, stops 15x3 / 9x4 / 7x5; building takes ~1-2 min each, 6 in parallel, one-off),
  partb.py (UCS, A* own, A* own+refuel, A* b1, A* b2, Greedy, weighted A* w=1.5; caps 150k exp / 25 s; DNF counted, not averaged; optimum = cost all finished admissible algorithms agree on),
  ablation.py (6 variants incl. Manhattan tables; exhaustive admissibility on the assigned instance + on-path check on every scenario), partc.py (game vs naive, stay 0/2 x slip .05/.20,
  paired outcome, Wilson), failure.py (summary table; rewrites the marked block at the end of docs/oel/part_e_failure_analysis.md in full mode), common.py. Tables stage7_*.{csv,md}, figures stage7_*.png.
- Ablation facts (assigned instance, exhaustive): all 6 variants admissible; "no nearest leg" has 365 consistency violations, others 0; h(start) full 304, Manhattan 120, no nearest/no MST 223.
- Timing per scenario (unloaded): Part B ~65 s, ablation ~55 s (4-stop scenarios; 5-stop longer). Estimated FULL run about 2.5-3 h (diagnose ~35 min, partb ~40, ablation ~35, partc ~15, game ~15).
- Fresh venv check: pip install -r requirements.txt OK (Python 3.14.6) and `run_all.py --quick` completes with it (the failure section was fixed afterwards).
- Pitfall: do NOT put backslash escapes inside `python - <<EOF` replacement strings (they became real newlines and broke f-strings twice); use the Edit tool.
- Open: the numbers of the full scenario run go into the report (read report/tables/E_*.md and docs/oel/part_e_failure_analysis.md generated block).

Part D: request 3 answered live (`python -m src.llm.run --live --only 3`, one call run); all 20 requests now answered: 20/20 success (flash-lite, validator ON and OFF),
mean gap 0.30 %, 1.45 tool calls vs 1.10 direct, 5 runs with an unneeded tool (requests 3, 6, 7, 12, 17), 1 invented argument (request 9). Supersedes the "19/19 / request 3 NOT RUN" lines above.
- SCORING CORRECTED (final review): the scoring checked only the route. Now the final plan must carry every constraint and the final answer must not contradict the tool result (event `misreport`).
  Real result: 17/20 (ON and OFF), gap 0.35 %; failures 10 (dropped max_fuel, false "infeasible"), 14 (cost 472 compared with fuel limit 450), 19 (tool call printed as text). Fault injection OFF: 182/200.
- Fault injection (src/llm/fault_injection.py, `python -m src.llm.fault_injection`, ~1 min, CONTROLLED experiment not LLM behaviour; table D_validator_fault_injection): 10 seeds x 20
  requests, rate 0.30, 5 fault kinds. Validator ON: 87/87 caught, 0 reached a tool, 200/200 succeed. OFF: 64/64 reached a tool, 184/200 succeed (bad fuel worst: 4/14).

Part C: PRIMARY OUTCOME DEFINITION CHANGED (after the Part C diagnosis; Part C is closed)
- Why: with no fuel limit and no rival only 3 % of games fit absolute B1 (1.25 x 418) and 80 % fit B2 (2 x 418) at slip 0.20, so the absolute outcome measured the slip.
- Primary = PAIRED budgets (src/game/paired.py): win <= 1.25 x, draw <= 2.0 x the same seed's cost of the same agent WITHOUT the rival (same slip stream); else loss.
  A baseline that strands = fuel loss in BOTH definitions, listed as `baseline failed` (8 / 16 / 23 of 30 at slip 0.05 / 0.10 / 0.20). Secondary = the original absolute
  definition from the same games. Rival rules, agent, weights, reserve, wait cost 8 untouched. Tables C_paired_outcomes / absolute / head_to_head / slip_fuel, figure C_paired_outcomes.png.
- Results (tank 160, 30 seeds): stay 0: rival has no effect (cost ratio 1.00-1.02), game agent = naive; losses are baseline fuel strandings. Stay 2: game agent W/D/L at
  slip 0 / .05 / .10 / .20 = 12/5/13, 7/3/20, 5/1/24, 1/0/29; naive = 12/18/0, 7/12/11, 4/6/20, 1/0/29. Game agent does NOT beat the naive follower and is worse
  against the patient rival (corridor topology: no detour, forced waits; game agent is bimodal, naive never loses at slip 0; cause of bimodality not isolated).
- Tuned weights are weakly determined: every tuning game was lost (delivered 0-8 %), so (0, 0.5, 1, 3) and reserve 0 carry no real evidence.
- Verified viva claims: 0 wins at slip 0.20 (absolute) = 3 % / 80 % budget fit + 23 of 30 baselines strand; a slip adds 12.8-13.7 fuel and 16.5-19.1 cost (measured, fuel off);
  at slip 0.5 the agent needs ~434 slips, ~870 turns and 6,259 fuel vs 323 (19 x), so a 160 tank strands 30 of 30.


Part C numbers (supersede Part C / 4b; python -m src.game.diagnose --tag after, python -m src.game.game_experiments, ~50 min total)
- Diagnosis grid (slip 0/.05/.10/.20 x patience 0/2 x tank 160/240, 30 games each, before and after fixes; tables C_diagnosis_*, traces in report/traces/):
  audit of 36,876 / 35,908 trace steps: 0 cost/fuel mismatches (no double counting); turn limit hit 0 times in 960 games (longest game 132 turns).
- Root causes: (1) B1 is unreachable at slip 0.20 even with no fuel limit and no rival (3 % of games within 1.25x, 80 % within 2x; median 682 vs 407);
  (2) fuel geometry: depot -> first station (20,20) = 119 of 160, 41 spare, one slip ~13 fuel (measured), so 62 % of losses at tank 160 and 47-50 % at 200/240 are strandings;
  (3) rolling blockade: patient rival walks ahead in one-way corridors, 83-90 % of waits are next to the rival, waiting priced at 8 is 43-57 % of the cost of stay-2 games;
  wait_cost 0 gives 19 wins / 8 draws / 3 losses at slip 0 (vs 11 / 2 / 17).
- Bugs fixed: fuel feature counted undelivered stops as refuel points (made waiting attractive); reserve exempted the move entering a station (now applied on arrival,
  waived when already below, ladder R, 2R/3, R/3, 0); agent search ignored the rival's stay counter; no stall handling (added standoff_waits 3 / standoff_hold 10:
  commit mode = greedy exact-distance moves, detour with the rival cell closed only if the tank can pay). Outcome counts barely changed (the bugs were not the cause).
- Re-tune (tuning seeds, all tuning games lost): weights (w_rival 0, w_fuel 0.5, w_fragile 1, w_mobility 3), reserve 0 from {0,20,40,60}. Weakly determined.
- Naive vs game agent (paired, 30 seeds): slip 0.20 identical (0 wins); slip 0.05 patience 2: both 23 % wins, game agent 7 % draws vs 30 %, worse in 7 games, better in 0.
  Game search does not help. Robustness wins at slip 0/.05/.10/.20: 40/23/7/0 %.
- Sensitivity: budgets all ~93-97 % losses at slip 0.20; tanks 160/200/240: states 239,919/406,698/605,109, A* expansions 3,064/4,257/6,600, 0 wins.
- Pruning depth 5 (patience 2): Minimax 17,044; AB default 4,403 (74.2 %); ours 2,639 (84.5 %); worst 12,502 (26.6 %).

Files and modules
- src/config.py, src/world.py, src/heuristics.py, src/twists/{base,graph,one_way,fuel,third,build,verify}.py
- src/game/{context,game,evaluation,minimax,alphabeta,game_experiments,paired,diagnose}.py, src/sim.py, tests/test_game.py, pytest.ini
- src/search/{common,problem,bfs,dfs_dls,ids,ucs,greedy,astar,placeholder,state_graph,compare,heuristic_experiments}.py
  (placeholder.py is the Part B test heuristic and baseline 2; state_graph.py = exhaustive checks)
- tests/: test_config, test_twists, test_third, test_world, test_part_a_claims, test_search, test_search_report,
  test_heuristics, test_heuristic_experiments
- report/tables: A_world_benchmark, A_twist_verification, B_algorithm_comparison, B_ids_scaling, B_heuristic_comparison (+ csv files);
  report/figures: A_world_benchmark, B_*.png (and C_*, D_*, E_*)
- Regenerate: python -m src.twists.verify | python -m src.world | python -m src.search.compare (~4 min) |
  python -m src.search.heuristic_experiments (~10 min)   | python -m src.game.game_experiments (~12 min)   (all of these are now sections of run_all.py)

Decisions
- State = (position, delivered bitmask, fuel); fuel None when the fuel twist is off. Fragile cost derives from the bitmask (no extra field).
- Interface: TwistStack.moves(pos, extras, delivered); only fuel may carry search state in DeliveryProblem.
- Fuel burn = terrain cost (not travel cost); stranded pruning and the "fuel binds" check use terrain cost.
- Costs are for ENTERING a cell. Blocked cells are inf in the cost map. Same caps for every algorithm; capped runs are reported, not tuned.
- IDS uses a current-path cycle check only (no global closed set). DLS limit on the full problem = BFS fewest moves (54).
- One-way streets are cached per component (result does not depend on the start cell).
- Heuristic: refuel term is optional and OFF in the main variant (proved admissible); heuristic tables ignore fuel and the fragile surcharge.
- Memory budget for IDS vs A* is a formula, 4 x (depth + 1) stored nodes, fixed before looking at results.
- Dependencies installed in .venv: numpy, scipy, pandas, matplotlib, pytest only.

Decisions (Part C, 4b, 4c)
- Utility = minus estimated cost, agent = MAX. Depth = plies; agent and rival both search rival_depth (5).
- Waypoints (next delivery or station of the A* plan) steer the window game; replan with A* after every slip (memoised in GameContext).
- Slip: random OTHER legal neighbour (not rival cell, fuel payable); pays that cell's step cost and burns that cell's terrain cost ONCE; station refuels, stop delivers;
  no alternative = no slip. Audited per step (src/game/diagnose.py audit_trace). fuel.py burn_on_slip is only a Part A helper, unused by the simulator.
- Agent may WAIT (wait_cost 8 charged to the scored cost, no fuel). Rival patience rival_max_stay (default 2; 0 must move; UNLIMITED_STAY). Same counter in game state and World.
- Budgets are multiples of the slip-free optimum 418 (B1 1.25, B2 2.0); impossible to meet B1 at slip 0.20 even in a perfect world.
- Loss causes (fixed before data, in order): fuel (stranded) > limit (max_turns) > standoff (waits >= 30 % of turns) > budget > other. Single definition: sim.loss_cause.
- Stall rule: standoff_waits k=3 (0 = off), standoff_hold 10. fuel_reserve default 0 (chosen on tuning seeds); ReserveFuelTwist applies on arrival.
- Tuning procedure: tuning seeds, graded objective, ties -> fewer losses, more active features, grid order; reserve ties -> smaller. Both json files are checked by tests.
- get_context() shares one context across NON_STRUCTURAL config fields; capacity is structural.
- Pytest: use .venv/Scripts/python.exe -m pytest; heavy tests marked slow.

Open items / next
- Part E done; next: final review (fill Team Contributions); the final review reruns the slow suite and the full run_all.py. Part E full run: see report/run_log.txt.
- Later: IEEE report only (everything else for Part E is done).
- Known weak spots to mention in the report (numbers in docs/oel/part_c_rival_game_explained.md, Part C): game search never beats the naive agent and is worse at slip 0.05 vs the patient
  rival; wait pricing makes a rolling blockade a loss; fuel geometry strands the agent at slip >= 0.10; B1 unreachable at slip 0.20; the tank-240 patience-2 row got worse after the stall rule.
- Ideas not done (not to be tuned in after the fact): budgets from expected slip cost, slip-inflated fuel planning, time-priced waiting, rival-aware global replanning.
- Part C done: reduced game, Minimax, Alpha-Beta + own ordering, slips + replanning report, own evaluation + tuning, 30+ games with CIs.

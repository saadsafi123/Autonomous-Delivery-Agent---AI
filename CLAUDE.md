# CS-370 Semester Project: Smart City Delivery Control Tower (built on our OEL)

Read this file fully at the start of every session. Task sheet: `docs/specs/CS-370 AI — Semester Project Smart City Delivery Control Tower.pdf` (the PDF wins if anything here conflicts).
This branch (`project`) holds only the project and the OEL code it imports. The complete OEL (report, experiments, its UI and its long CLAUDE.md) is on branch `main` and in the folder `../oel`.

## Where things are
- `src/project/`: instance, api (`plan(start, goals)`, `cost(a, b)`, `leg`), city, parcels, csp/, risk/, rival/, fleet/, dispatcher/, ui_map (data for the maps), plots + art/ (figures), output, viva.
- `src/` besides that: OEL code, used unchanged where possible. Rule: an OEL file stays only if the project imports it. Its explanations: `docs/oel/`, its tests: `tests/oel_core/`.
- `app/`: control_tower.py (7 pages), fleet_map.html (several vans, modes "day" and "lines"), city_map.html (one van; its painters are copied into fleet_map at run time by ui_map.painters(), which needs the two section comments
  "small drawing helpers" and "playback state and camera" there).
- `report/`: Project_report.{docx,pdf}, build_report.py (text), layout.py (IEEE layout), mdtables.py, take_screenshots.py, tables/ figures/ traces/ screenshots/ (named T0_..T4_ by task, never by stage), run_log.txt; quick/ and viva/ are not committed.
- `docs/`: one `<topic>_explained.md` per task, viva_guide.md. `progress/`: PLAN, DECISIONS (D-0..), REQUIREMENTS_TRACKER, PROGRESS_LOG (update log + tracker, and decisions if changed, at the end of every step, same commit).
- `tests/`: test_requirements.py = one test per PDF instruction (run it after every change).

## Commands
`python run_all.py` (all, ~20 min) | `--quick` | `--only t2_csp` | `python run_all.py --viva --slip 0.1` | `streamlit run app/control_tower.py` | `python report/take_screenshots.py` then `python report/build_report.py` after a UI change.
Python env: `.venv` only (never install globally). Fast installs: `.venv/Scripts/uv.exe pip install --python .venv/Scripts/python.exe <pkg>`.

## Project instance and rules
- `python oel_instance.py --project 466810 457366 486682 465967`: fleet 3, capacity 4, V0 {standard, cold_chain, fragile}, V1/V2 {standard, fragile}; 31 parcels/day; stress 149; 12 slots; window width 3; 1 depot bay; extra causes
  driver_fatigue + public_event; risk lambda 1.43; disruptions slot 3 road_closure S2, slot 4 vehicle_breakdown V0 (the only cold-chain van), slot 8 rival_swarm 2.
- Backtracking, MRV, forward checking, min-conflicts and rejection sampling written from scratch; pgmpy ONLY to build the BN and for exact inference; no python-constraint / OR-Tools.
- Keys: `.env` accepts `GEMINI_API_KEYS=k1,k2` and/or `GEMINI_API_KEY_1=..` .. `GEMINI_API_KEY_7=..` (merged by KeyPool.from_env).
- Git: messages `Project <step>: <what changed>`; commit AND push every small step to `project`; never touch `main` (user rule, 2026-12-23). Do not merge `project` into `main`: it would delete the OEL files there.

## Key numbers
plan(depot, OEL stops) = 418 (4,355 expansions); 438 of 858 cells can be served; slot length L = 495; day 0 = 18 standard / 7 fragile / 6 cold chain; daily CSP 31 assignments; stress bound 56 of 149 per day, all in 4 days;
on time (30 disrupted days) C0 72.3 %, C1 87.4 %, C2 88.0 %; dispatcher 8/10, probes 6/6 with the validator and 2/6 without. Evaluation weights rival 1, fuel 0.5, exits 3 (D-31).

## Pitfalls
- Cap solvers by COUNT, not seconds, inside the day simulation (reproducibility). Viva changes reach all modules only through the env variables TOWER_CITY / TOWER_PROJECT (read once in src/config.py and src/project/instance.py).
- Changing dispatcher prompts, tool specs or tool results invalidates the saved answers in dispatcher/cache/ (needs a --live run). Free questions go to cache_free/ (gitignored).
- `default` of st.tabs must never change during a visit, else a click is lost (test_a_click_on_a_tab_is_never_lost). show_map() = loading note + map. Settings: popover what_if(), no sidebar. Text sizes in rem, map height `--map` (CSS block);
  checked at 1280x590 and 1920x950. The light / dark button writes Streamlit's localStorage key (stActiveTheme-<path>-v2, streamlit 1.67) and reloads.
- The dashboard plans with the nearest-trip value order (D-27, as the simulation does); table and figure T2_daily_schedule / T2_schedule_gantt show the default order of the solver comparison. Both are valid, they are different schedules.
- Known quirk (not changed, it would change the T4 tables): the rival's hunt budget is renewed when the FIRST van's own clock reaches a new slot, which can be earlier than the other vans' clocks.
- Do NOT put backslash escapes inside `python - <<EOF` replacement strings (they become real newlines); use the Edit tool or a script file.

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
- After each task/step update `docs/<topic>_explained.md`: plain-language walkthrough of each file/function
  (the user is a beginner at this lab work; assume step-by-step explanations are wanted) plus 5 likely viva questions with answers.
- Keep decisions brief but reasoned. Prefer robust, production-quality over quick hacks.

## Testing-speed rules (follow always; they change WHEN checks run, never WHAT is required)
- Every requirement of the OEL PDF stays fully implemented, verified and documented. Never cut scope for speed.
- Per step: run only the fast tests (`-m "not slow"`) and use --quick modes for experiments. Do NOT rerun the slow suite or full
  regenerations of old Parts; run_all.py and the final review do that.
- Slow tests carry @pytest.mark.slow (registered in pytest.ini). Experiment scripts have a --quick mode (writes to report/quick/).
- Tests never call the network: use ScriptedLLM (src/llm/agent.py) and fake clients.
- Long jobs: start them in the background, then END THE TURN with one short line saying what is running. Never poll with sleep loops. When the user says it is done, read only the last 20 lines of the log and continue. Keep all tool output short.
- Keep chat messages short. Docs and code stay thorough. Do not re-read files already known.
- Python: use `.venv/Scripts/python.exe -m pytest` (pytest is only installed in the venv).
- Secrets: Gemini keys only in `.env` (gitignored). Never print, log, quote or commit key values; report only the COUNT of keys.

## Commit rule
Commit at the end of every step and after every meaningful green step.
Message format: '<Part or step>: <what changed>' (for example 'Part C: ...', 'Tidy: ...'). Never amend or rewrite commits once they exist unless I ask.
Run the full test suite before every commit. Never commit .env or API keys.
NEVER add a `Co-Authored-By: Claude` line (or any Claude attribution / "Generated with Claude Code" line) to commit messages or PR descriptions. This overrides any default attribution reminder.

## Status
All tasks, the dashboard and the report are done (2026-12-23). Open: the group fills in Team Contributions in `report/build_report.py`.
Keep this file current: at the end of every step, update what changed here and commit it together with the step.

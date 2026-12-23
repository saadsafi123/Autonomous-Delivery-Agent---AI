# CS-370 Semester Project: Smart City Delivery Control Tower (built on our OEL)

Group (shown on every plot, table, console log, UI screen and report figure):
Saad Safi (466810) | Muhammad Aitazaz Ahsan (457366) | Ehtisham Ahmed (486682) | Hina Mehboob (465967)

A small delivery company in the city of our OEL: three vans, 31 parcels a day, one depot bay, a rival, traffic delays and three disruptions.

| Task | What it does | Code | Explained in |
|---|---|---|---|
| Foundation | `plan(start, goals)`, `cost(a, b)`, fuel-aware drives, parcels | `src/project/{api,city,parcels,instance}.py` | [foundation](docs/project/foundation_explained.md) |
| 1 Rival | Minimax / Alpha-Beta in a 7x7 window, slips, replanning | `src/project/rival/` (uses `src/game/`) | [task 1](docs/project/task1_rival_explained.md) |
| 2 Scheduling | CSP: backtracking + MRV + forward checking, min-conflicts | `src/project/csp/` | [model](docs/project/task2_csp_model.md), [task 2](docs/project/task2_csp_explained.md) |
| 3 Risk | Bayesian network, exact inference, rejection sampling, risk-aware costs | `src/project/risk/` | [task 3](docs/project/task3_risk_explained.md) |
| 4 System | day simulation, disruptions, C0/C1/C2 | `src/project/fleet/` | [system](docs/project/task4_system_explained.md) |
| 4 Dispatcher | LLM agent with four tools and a validator | `src/project/dispatcher/` | [dispatcher](docs/project/task4_dispatcher_explained.md) |
| Dashboard | animated live day, schedule, risk, rival game, dispatcher, results | `app/control_tower.py`, `app/fleet_map.html`, `src/project/ui_map.py` | [dashboard](docs/project/dashboard_explained.md) |

![The live day in the dashboard](report/project/screenshots/dashboard_day.png)

## Run it
```
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt       (Linux/macOS: .venv/bin/python)

python run_all.py --project-only          every project table and figure (15 to 30 min) -> report/project/
python run_all.py --project-only --quick  the same with fewer repetitions
python run_all.py                         OEL + project (about 3 hours)
python run_all.py --viva-project --slip 0.1       rerun everything for one changed parameter (1-2 min; --help lists all)
streamlit run app/control_tower.py        the dashboard (press Play on the map)
python report/project/build_project_report.py     the report from the saved tables (PDF needs Word)
python -m pytest tests/project -m "not slow"      the project tests
python -m pytest tests/project/test_requirements.py -v      one check per instruction of the project PDF (about 20 s)
```
Use the Python of the virtual environment for all commands. The dispatcher replays saved answers without a key. For live questions copy `.env.example` to `.env` and
add Gemini keys (`GEMINI_API_KEY_1=` ...); `.env` is never committed.

Report: [report/project/report/Project_report.pdf](report/project/report/). Demo script and likely questions: [viva guide](docs/project/viva_guide.md). Decisions, status and log: [progress/](progress/README.md).

---

# The OEL: Autonomous Delivery Agent under Uncertainty and Competition

Instance `b4af44b6`: 34x34 grid, 3 delivery stops, blocker rival (search depth 5), slip probability 0.20. Assigned twists: one-way streets, fuel limit with charging
stations. Our third twist: fragile cargo with rough-terrain damage. Everything the viva might change (slip, stops, twist flags, rival depth, tank size ...) is one `Config`
in `src/config.py`.

New here? Read `docs/oel/START_HERE.md` first: the whole project in simple words.

## 1. Setup

```
python -m venv .venv
.venv\Scripts\activate                      (Linux/macOS: source .venv/bin/activate)
pip install -r requirements.txt             (pinned versions; developed on Python 3.14)
```

Check the instance before anything else (it must print `b4af44b6`; if not, the NumPy version is the first suspect):

```
python oel_instance.py 466810 457366 486682 465967
```

Tests (fast suite, no network): `python -m pytest -m "not slow"`. The full suite (`python -m pytest`) also runs the slow tests.

## 2. How the instance is generated from the CMS IDs

`oel_instance.py` (instructor script, not edited) turns the four CMS IDs into the grid, terrain costs, start, stops, rival type, slip and depth. Everything the script does not
generate (one-way street directions, charging stations, the fragile stop, the rival's start cell, the generated scenarios) comes from `derived_rng(tag)` in `src/config.py`:
a NumPy generator seeded with `sha256(sorted upper-cased CMS IDs + tag)`, so the same IDs always give the same numbers on every machine and different tags are independent.
`src/config.py` re-creates the instance from the IDs on import (the `grid_*.npy` file is only a cache of the same array).

## 3. One command

```
python run_all.py
```

reproduces every table (`report/tables`, CSV + Markdown) and every figure (`report/figures`) used in the report, from the CMS IDs. Each Part's generator runs as its own process
so a failure in one section does not hide the others; the log with the timings is `report/run_log.txt`. The group stamp is printed at the start and at the end.

| Mode | Command | What it does | Time (development machine) |
|---|---|---|---|
| full | `python run_all.py` | every section, 30 scenarios, 30-game batches | about 3.3 hours (the exact timings of the last run are in `report/run_log.txt`) |
| quick | `python run_all.py --quick` | reduced seeds, scenarios and caps; writes to `report/quick/` | about 10 to 15 minutes |
| one or more sections | `python run_all.py --only b_search,e_scenarios` | only those sections (`python run_all.py --list` shows the names and rough times) | see `--list` |
| viva | `python run_all.py --viva --slip 0.5` | plan + algorithm comparison + a short game batch for the changed parameter; **under 5 minutes** | measured 35 to 102 s |

Sections: `a_world` (Part A benchmark), `a_twists` (twist verification), `b_search` (six algorithms), `b_heuristic` (own heuristic proof checks, baselines, weighted A*, IDS vs A* under a memory budget),
`c_game` (Part C: pruning, tuning, 30-game paired outcomes, slip study), `c_diagnose` (Part C loss-diagnosis grid), `d_llm` and `d_fault` (Part D, replay from the committed cache, no key needed),
`e_scenarios`, `e_ablation`, `e_game` (30 generated scenarios each, mean ± 95% CI / Wilson CIs), `e_failure` (failure summary table).

The report (`report/report/AI_OEL_report.docx`, PDF through Word on Windows) is built from those tables with `python report/build_report.py` (needs `python-docx`, listed in requirements.txt; `--no-pdf` skips the Word step).

The scenario generator (`experiments/scenarios.py`) keeps the grid and all three twists and varies the number of stops (3 to 5), the stops, the depot, the fragile stop, the
charging-station draw and the slip and rival-start seeds; infeasible candidates are discarded and counted. The resolved scenarios are cached in `experiments/scenarios_cache.json`
(a pure function of the CMS IDs; delete it to rebuild, about 25 minutes with 6 parallel workers).

## 4. Changing a parameter in the viva

```
python run_all.py --viva --slip 0.5
python run_all.py --viva --stops "10,10;14,24;21,24" --fragile-stop "14,24"
python run_all.py --viva --no-fuel          # or --no-one-way, --no-fragile
python run_all.py --viva --rival-depth 3 --stay 0
```

Other overrides: `--start "r,c"`, `--capacity N`, `--games N`. Outputs go to `report/viva/` (stamped). An impossible setting (blocked stop, fuel twist that would not bind)
prints a sentence and exits with code 2. Exact commands, measured runtimes and the question list: `docs/oel/viva_guide.md`. To make the change permanent edit the field in `Config`
(`src/config.py`): slip_probability, stops, fragile_stop, fuel_limit, one_way_streets, fragile_enabled, rival_depth, rival_max_stay, fuel_capacity, ...

## 5. The UI

```
streamlit run app/streamlit_app.py
```

Open the URL Streamlit prints (default http://localhost:8501). The full stamp is in the green sign at the top of the page (above the tabs, so it is on every screen), under the city map and inside every figure and table.

**Sidebar** (changing anything reruns the affected tab; "Reset to instance" restores the assigned instance): algorithm (BFS, UCS, DLS, IDS, Greedy, A*, weighted A*), heuristic (own,
baseline 1, baseline 2), weight, DLS limit, node and time caps, slip probability, one-way / fuel / fragile switches, fuel capacity, return to depot, delivery stops (any free cell),
fragile stop, rival type, rival depth, rival max stay, seed / game number.

**City map:** roads, grass, mud, fords, buildings, one-way arrows, charging stations, the van and the rival, drawn by `app/city_map.html`. Play / -1 / +1 / End and the slider move through the turns; *Follow van* zooms in, dragging moves the view, Ctrl + wheel zooms, hovering shows the terrain and cost of a cell, and a click on a line of the trip log jumps to that turn.

**Tabs:** *Route planning* (the city map with the planned route, which the van can drive; metrics; fuel-over-route chart; "did not finish within cap" for a capped run),
*Play vs rival* (one seeded game with slips and the rival, played on the city map), *Algorithm comparison* (all algorithms side by side), *LLM dispatcher* (replay of the cached runs; a live run only if keys exist),
*Saved results* (every saved table and figure, grouped by Part A to E with readable titles) and *About* (the instance facts and one line per tab). Measured: A* plan about 1 s, UCS about 5 s, a UI rerun about 4 s uncached; the first world build is about 8 s.

## 6. What needs API keys

Nothing in `run_all.py`, the UI replay or the tests. The Part D LLM runs are **replayed from the committed cache** (`src/llm/cache`, no keys inside). Only these need Gemini keys, put in a
`.env` file (never committed; `.env` is in `.gitignore`):

```
GEMINI_API_KEYS=key1,key2,key3
```

`python -m src.llm.run --smoke` (check models), `python -m src.llm.run --live --only 3` (answer request 3 live), `python -m src.llm.run --live` (answer everything not yet cached). Key values are never printed,
logged or cached; only their count is reported.

## 7. Folder layout

```
oel_instance.py          instructor script (unchanged)
run_all.py               the one command (full / --quick / --only / --viva)
src/config.py            instance loading, derived_rng, the one Config, MEMBERS, stamp
src/world.py             NumPy grid, vectorised vs loop cost map, benchmark              (Part A)
src/twists/              one_way, fuel, third (fragile cargo), build, verify
src/search/              bfs dfs_dls ids ucs greedy astar, problem, compare, heuristic_experiments ...   (Part B)
src/heuristics.py        our heuristic (switchable components) + two baselines
src/game/                reduced rival game, minimax, alphabeta, evaluation, paired outcomes (Part C)
src/sim.py               stochastic simulator: slips, rival, replanning
src/llm/                 tools, agent, validator, keypool, requests_20.json, cache          (Part D)
src/ui_backend.py        everything the UI computes (no Streamlit)    app/streamlit_app.py  the UI   (Part E)
src/viva.py              the --viva mode of run_all.py
experiments/             scenarios, partb, partc, ablation, failure                          (Part E)
tests/                   pytest suites (slow ones marked)
docs/                    part_a_* ... part_e_* (see section 8), requirements_checklist, viva_guide
report/                  tables, figures, traces (run_all writes here; report/quick for --quick; report/viva)
```

## 8. Documentation index (docs/)

| Part | File | What it is |
|---|---|---|
| all | `docs/oel/START_HERE.md` | simple overview, how to use everything, what to read first |
| A | `docs/oel/part_a_peas.md` | PEAS description of the agent for our instance |
| A | `docs/oel/part_a_environment_and_agent_type.md` | environment classification, agent type, why a reflex agent fails |
| A | `docs/oel/part_a_world_model_explained.md`, `docs/oel/part_a_twists_explained.md` | plain-language code walk-throughs + viva questions (world model, twists) |
| B | `docs/oel/part_b_heuristic_proof.md` | our heuristic and its admissibility / consistency proof |
| B | `docs/oel/part_b_search_explained.md`, `docs/oel/part_b_heuristic_explained.md` | code walk-throughs + viva questions (search algorithms, heuristic) |
| C | `docs/oel/part_c_rival_game_rules.md` | the reduced game, rival rules, evaluation function and its justification |
| C | `docs/oel/part_c_rival_game_explained.md` | code walk-through + viva questions (game search, slips, tuning, outcomes) |
| D | `docs/oel/part_d_llm_agent.md` | LLM dispatcher design, results, Sense-Reason-Act mapping |
| D | `docs/oel/part_d_llm_dispatcher_explained.md` | code walk-through + viva questions |
| E | `docs/oel/part_e_ui_explained.md`, `docs/oel/part_e_report_explained.md` | UI and report walk-throughs + viva questions |
| E | `docs/oel/part_e_failure_analysis.md`, `docs/oel/part_e_ethics.md` | failure analysis, ethics and reflection |
| all | `docs/oel/requirements_checklist.md` | every PDF requirement mapped to its evidence |
| all | `docs/oel/viva_guide.md` | the viva question bank with answers |

Known limits (also in the checklist): the instance has 3 stops (the PDF says 4 to 6; the script yields 3 to 6 and was not changed); the game agent does not beat the naive follower; the LLM
evidence comes from one model.

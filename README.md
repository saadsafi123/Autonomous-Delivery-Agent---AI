# Smart City Delivery Control Tower (CS-370 semester project)

Saad Safi (466810) | Muhammad Aitazaz Ahsan (457366) | Ehtisham Ahmed (486682) | Hina Mehboob (465967)

A small delivery company in the city of our Open Ended Lab (OEL), instance `b4af44b6`: three vans, 31 parcels a day, one depot bay, a rival that blocks the way,
traffic delays and three disruptions. The system plans the day, drives it, repairs the plan when something goes wrong, and answers questions in plain language.

![The live day in the dashboard](report/screenshots/live_day.png)

**Report:** [report/Project_report.pdf](report/Project_report.pdf) | **Demo script and viva questions:** [docs/viva_guide.md](docs/viva_guide.md) | **How to read the dashboard:** [docs/dashboard_explained.md](docs/dashboard_explained.md)

## Start
```
python -m venv .venv
.venv\Scripts\activate                    Git Bash: source .venv/Scripts/activate      Linux, macOS: source .venv/bin/activate
pip install -r requirements.txt

streamlit run app/control_tower.py        the dashboard; the first start takes 20 to 60 seconds, then press Play
```

## All commands
| Command | What it does |
|---|---|
| `python run_all.py` | every table, figure and the report (about 20 minutes) |
| `python run_all.py --quick` | the same with fewer repetitions, into `report/quick/` |
| `python run_all.py --only t2_csp` | one section (`--list` shows the names) |
| `python run_all.py --viva --slip 0.1` | rerun the system for one changed parameter in 1 to 2 minutes (`--viva --help` lists all) |
| `python report/build_report.py` | the report from the saved tables (the PDF needs Word) |
| `python report/take_screenshots.py` | all dashboard pictures again (needs Google Chrome) |
| `python -m pytest -m "not slow"` | the tests (without the option: also the slow ones) |
| `python -m pytest tests/test_requirements.py -v` | one check per instruction of the project PDF |

The dispatcher replays saved answers and needs no key. For live questions copy `.env.example` to `.env` and add Gemini keys; `.env` is never committed.

## What is where
| Task | What it does | Code | Explained in |
|---|---|---|---|
| Foundation | `plan(start, goals)`, `cost(a, b)`, drives that fit the tank, parcels | `src/project/{api,city,parcels,instance}.py` | [foundation](docs/foundation_explained.md) |
| 1 Rival | Minimax and Alpha-Beta in a 7x7 window, slips, new plans | `src/project/rival/`, `src/game/` | [task 1](docs/task1_rival_explained.md) |
| 2 Scheduling | CSP: backtracking + MRV + forward checking, min-conflicts | `src/project/csp/` | [model](docs/task2_csp_model.md), [task 2](docs/task2_csp_explained.md) |
| 3 Risk | Bayesian network, exact answers, rejection sampling, risk-aware costs | `src/project/risk/` | [task 3](docs/task3_risk_explained.md) |
| 4 System | simulated days, disruptions, comparison of C0, C1 and C2 | `src/project/fleet/` | [system](docs/task4_system_explained.md) |
| 4 Dispatcher | AI agent with four tools; every value is checked | `src/project/dispatcher/` | [dispatcher](docs/task4_dispatcher_explained.md) |
| Dashboard | seven pages, animated maps | `app/`, `src/project/ui_map.py` | [dashboard](docs/dashboard_explained.md) |

```
app/                 control_tower.py (pages), fleet_map.html and city_map.html (animated maps)
src/project/         the project code (see the table)
src/ (the rest)      the OEL code that the project uses: config, heuristics, sim, ui_backend, search/, twists/, game/, llm/
report/              Project_report.pdf / .docx, tables/, figures/, traces/, screenshots/, build_report.py
docs/                one explanation per task, viva guide; docs/oel/ explains the reused OEL code; docs/specs/ the task sheet
tests/               project tests; tests/oel_core/ tests the reused OEL code
progress/            plan, decisions, requirement tracker, log
oel_instance.py      the instructor's generator (unchanged)      run_all.py   the one command
```

The complete OEL (its own report, experiments and user interface) is on the branch `main` of this repository. Here is only the part that the project imports.

## Changing a parameter
`python run_all.py --viva` with, for example, `--bays 2`, `--risk-lambda 3 --breakdown 1`, `--depot 10,19` or `--no-fuel --parcels 60`. In the dashboard: **What if?**.
Permanent values: `src/config.py` (city, slip, rival) and `src/project/instance.py` (fleet, schedule, risk). All random choices come from our four CMS IDs, so results repeat exactly.

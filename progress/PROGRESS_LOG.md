# Progress log

Newest entries at the top. Each entry says what was done, where, and what comes next.

## 2026-12-24: Every viva change tested

45 changes of one parameter were run through `run_all.py --viva`, among them nonsense values. Found and fixed:
- `--no-fuel` crashed: the audit added the emergency canister to a tank that does not exist.
- `--tank 120` crashed: with a small tank some stations cannot be reached from the depot, but parcels were still sent to places only they could serve. `api.serviceable_cells` now asks for a drive there and back. With our tank of 160 the 438 cells are exactly the same.
- With `--tank 120` a van delivered a parcel although it had broken down during its last step. This never happened in the 180 days of the report (0 audit problems), so no saved result changes.
- Impossible values (slip 1.5, road segment 7, 0 parcels) now give a message.
- The audit follows a changed breakdown, closure and number of bays, and the viva mode prints its result. All changes finish in under 5 minutes.

## 2026-12-23: Folders cleaned, report and documents brought up to date

Asked for by the group: the path to the report was too deep, OEL files were mixed in, and the report still had old pictures.
- **Folders** (D-33): `report/project/report/` -> `report/`, `docs/project/` -> `docs/`, `tests/project/` -> `tests/`. Older entries below still name the old paths.
- **OEL files that the project does not import were removed** from this branch (report, tables, figures, experiments, user interface, saved LLM answers, most documents). Before that we checked that every one of them is in the folder `oel/` (branch `main`).
  The tests of the OEL code we still use stay in `tests/oel_core/`.
- **run_all.py** runs the project only; the options are now simply `--quick`, `--only`, `--viva`.
- **Figures**: maps, timetable, network and comparison chart redrawn in the look of the dashboard, with larger text. Same data; no table was changed.
- **Report**: all pictures new, two added (rival game, dispatcher), text about the dashboard rewritten, 9 pages. `report/take_screenshots.py` takes the dashboard pictures again with one command.
- **Documents** checked one by one; README and CLAUDE.md rewritten for the project.

## 2026-12-23: Dashboard after the first user test (UI 6 to 9)

Done (each step tested, committed and pushed)
- **UI 6** A tab opens with one click. Cause: the page name in the link was also the `default` of the tab bar, so Streamlit rebuilt the bar and lost every second click. A loading note shows what is being computed; before, the first start was an empty page.
- **UI 7** A rival that gives up (after 20 tries, D-24) parks at the roadside instead of vanishing. It vanished in 67 of 80 recorded games and in 54 of them the van then drove over its last cell. Also found: the rest times on the live map were out of order (now tested).
- **UI 8** Compact layout: at 1280 x 590 (a laptop with 150 % Windows scaling) map, buttons, vans, timeline and log are visible together. "What if?" button instead of the sidebar. The Risk page explains the price of both routes. Schedule page: the plan is played as an animation, the table is in words.
- **UI 9** Documents and screenshots.

Known quirk, not changed: the rival's hunt budget is renewed when the first van's own clock reaches a new slot. A van that waits for a time window is ahead of the others, so this can happen early. A change would alter the T4 tables and the dispatcher's saved answers.

## 2026-12-23: New dashboard with an animated live day (UI 1 to 5)

Done (each step committed and pushed on its own)
- **UI 1** Newest OEL code (3 commits of `main`) taken into branch `project`. Only documents conflicted. `run_all.py --project-only` keeps writing the complete log (the new OEL rule would have called it partial). `main` was not touched.
- **UI 2** The day simulator records what every van and the rival do (`Tape`). 9 days (3 x C0, C1, C2): identical results before and after.
- **UI 3** `app/fleet_map.html` + `src/project/ui_map.py`: animated map with the OEL icons, three vans, rival, closed road, breakdown, timeline, risk zones; rival game and dispatcher trips on the OEL map page.
- **UI 4** `app/control_tower.py` rewritten: 7 pages, light / dark button, no Deploy button, settings in the link, only the open page is computed.
- **UI 5** Documents, screenshots, report picture, demo script.

Found on the way
- 2 parcels per van with one depot bay has no valid schedule (at most 14 trips = 28 of 31 parcels). The page now explains this.
- Not run again: the long experiments (`run_all.py`). No algorithm changed, so the saved tables stay valid.

Next: the group fills in Team Contributions in the report and rehearses the demo script (`docs/project/viva_guide.md`).

## 2026-12-23: Final check against the project PDF

Every instruction of the PDF was read again and tested. `tests/project/test_requirements.py` now has one check per instruction. Gaps found and closed:
- **Evaluation function**: tuning had switched two of the five features off, so only three counted; the PDF asks for at least four. New selection rule D-31, all five are active.
- **Stress instance**: one day cannot hold 149 parcels. Postponed parcels now continue on the next day; min-conflicts delivers all 149 in 4 days (`T2_stress_days`).
- **Names and IDs** were missing on the console output of `run_all.py --list` and of the report builder.
- **Ethics** filled only a quarter of a page. It is now half a page and includes a measured check per district (`T4_by_district`).
- **Justification** of the evaluation features and of the network's numbers added to the report. Node counts now start at depth 1. The report is part of `run_all.py` (section `t5_report`).
- **Live Gemini**: a lost connection blocked the page for minutes and showed a raw error. Calls now time out after 25 s, try another key and model, and end in a clear message.
- **A claim was wrong**: "Alpha-Beta's losses disappear without the tank" came from 24 games. With 120 games they fall from 11 to 5 (`T1_why_losses`).
- **A broken van still delivered** (3 of 30 runs): a delivery that had to wait for its window was booked in advance, even if the van broke down in between. Found because the
  event log in a screenshot showed V0 leaving after its breakdown. Waiting is now a real state, and an independent audit rechecks every move of all 180 days: 0 problems.
- The report contained a piece of program code in one sentence (a test now looks for such leftovers).
- Dashboard: every control and all 32 dispatcher combinations tried; a mixed column in the schedule table printed errors in the terminal (fixed).

## 2026-12-23: Stages 4 to 10 (rival, day simulation, comparison, dispatcher, dashboard, one command, report)

Done
- **Stage 4 (Task 1)** `src/project/rival/`: OEL game code drives the fleet's vans. 120 paired games: Alpha-Beta does not beat the follower; its detours cost more than the waits they avoid (`T1_why_losses`).
- **Stages 5-6 (Task 4)** `src/project/fleet/`: day simulation with slips, rival, delays and the three disruptions; C0/C1/C2 on 30 paired days. C1 is about 15 points better than C0 in punctuality; C2 - C1 shows no measurable difference (explained by `T4_risk_isolated`).
- **Stage 7** `src/project/dispatcher/`: four tools, validator with an origin check, 10 requests + 6 probes, one live run, answers cached.
- **Stage 8** `app/control_tower.py`: 8 tabs, `?tab=` links. **Stage 9** `run_all.py --project-only` and `--viva-project` (1-2 min).
- **Stage 10** report builder `report/project/build_project_report.py`, viva guide, explainers for every task.

Mistakes found on the way (all fixed, most have a test)
- The daily solver stopped after 5 *seconds*, so a busy computer could change a day. Now it counts assignments.
- A van on a closing road could be trapped there. It may now drive off.
- With a moved depot some fragile drives had no route and a van waited for ever: `leg()` falls back to the shortest paths (D-29).
- Min-conflicts got stuck on overloaded trips (the hidden lateness was not counted) and could end one repair short of a valid schedule.
- The viva mode crashed with the fuel twist off and with a depot on a blocked cell.
- The first full run took 33 minutes because every worker cached over 1 GB of city tables on an 8 GB computer. Smaller caches fixed that. The built-in way to replace
  workers (`max_tasks_per_child`) then hung for ever; now each 10 days get a fresh pool (with a regression test).
- We wrote that C1 costs more because it needs longer routes. Checking (`T4_planned_routes`) showed that this is wrong; the text now says so.
- The dispatcher evaluation accepted "489 minutes" although no tool returns a unit. It now counts as a failure (8/10 instead of 10/10).

Open for the group
- Fill in "Team Contributions" in `report/project/build_project_report.py`, then rebuild the report.
- Read the explainers and rehearse with `docs/project/viva_guide.md`.
- Optional: a full OEL run (`python run_all.py`, about 3 hours) regenerates the OEL figures, which are not in the repository.

## 2026-12-23: Stage 3 done (Task 3, delivery risk)
- `src/project/risk/`: world_sim (hidden truth), network (structure, counted tables), exact (pgmpy), rejection (own), risk_costs (zones, lambda), experiments. 14 tests. Doc `task3_risk_explained.md`.
- Explaining away 0.35 -> 0.29. Rejection error ~0.02-0.07 at 1,000 and ~0.002-0.01 at 100,000 samples. pgmpy equals our own full enumeration to 1e-9 (test).
- Risk moved from districts to 7x7 zones (D-22) because districts changed almost no route; now 4-21 of 31 drives per day change.
- pgmpy 1.1.2 added to requirements.txt.
- Next: Stage 4 (Task 1 rival), then the day simulation. Open question for Stage 5: with slip 0.20 the OEL vans often ran dry (tank 160), so the day simulation needs a rule for a stranded van.

## 2026-12-23: Stage 2 done (Task 2, CSP)
- `src/project/csp/`: model, checker (`check` + independent `replay`), backtracking (MRV, FC, optional LCV), min_conflicts (max-CSP with DEFER), experiments. 35 tests. Docs `task2_csp_model.md`, `task2_csp_explained.md`.
- Daily: solved with 31 assignments. Stress: no full schedule exists (bound 56 of 149, confirmed by backtracking); min-conflicts serves 47-51 (after the repair step of Stage 9).
- Review found the first pruning rule was not strictly sound; fixed (D-6b) and tested on nine real schedules.

## 2026-12-22: Stage 1 done (foundation: instance, API, city, parcels)

Done
- `src/project/instance.py`: `ProjectConfig` (generator values + our fields), `validate()`, capability helpers.
- `src/project/api.py`: `cost(a,b)` (own Dijkstra, directed, cached), `path`, `burn`, `plan(start, goals)` (the OEL A* + own heuristic through a
  `TwistStack` with two small new twists: `FragileSetTwist`, `ModelTwist`), `CostModel` (fragile / risk / closed, only raises costs),
  `leg(a,b,fuel)` (fuel-aware drive with station chains, reserve rule), `reserve`, `serviceable_cells`, `route_cost`.
  **Check: plan(depot, OEL stops) = 418 with 4,355 expansions, the same as the OEL** (407 without fuel, 359 without fragile).
- `src/project/city.py`: 4 road segments (S2 = the slot-3 closure, south-east), 4 districts. `parcels.py`: seeded parcels, slot length.
  `plots.py`, `output.py`, `foundation.py` → `report/project/tables/T0_city_facts.md` + `figures/T0_city_map.png` (stamped).
- Tests: `tests/project/test_foundation.py` (15) + generator (3) = 18 project tests, all green.
- Doc: `docs/project/foundation_explained.md` (walkthrough + 5 viva questions).

Findings (all in DECISIONS.md)
- D-12 confirmed: the OEL station choice depends on the stops, so the project freezes the OEL's 6 stations.
- The fuel twist shrinks the delivery area: only **438 of 858 cells (51 %)** can be served by a van and left again (D-5b).
  The first random parcels included 4 unreachable ones, so destinations are now drawn only from that area.
- The first leg policy (no reserve) stranded 22 of 31 vans on the way back. The reserve rule (= the OEL's stranded-state pruning) fixed it:
  all day-0 legs, and all 930 parcel→parcel legs from reserve fuel, are drivable.
- **L = 495** (fuel-aware median round trip; the plain one, 302, underestimates the real drive). Rule fixed before any scheduling.

Next: Stage 2 (Task 2 CSP): freeze the formal model (D-2..D-4), then backtracking + MRV + FC, min-conflicts, experiments.

## 2026-12-22: Stage 0 done (setup and reorganisation)

Done
- `.venv` rebuilt on this machine (Python 3.13.7, not 3.14). Everything goes into the venv only, nothing global. Installs use `uv`, itself installed
  *inside* the venv. Every pinned version in requirements.txt installed fine. The download took ~17 min (slow connection, about 250 KB/s, not the installer).
  pgmpy is added in Stage 3, where it is first needed.
- Root `oel_instance.py` replaced by the instructor's new generator (adds `--project`). Test `tests/project/test_generator.py`:
  the OEL instance and grid are identical to the original generator's, and the project extension matches `progress/project_instance.json`.
- OEL docs moved to `docs/oel/` (`git mv`) and every reference updated (code comments, README, CLAUDE.md, the failure-analysis path in
  `experiments/failure.py`). `docs/project/` created. Specs in `docs/specs/`.
- `.env`: created with slots `GEMINI_API_KEY_1..7` (gitignored). `KeyPool.from_env` now reads numbered keys as well as the comma list
  (merged, duplicates dropped). New test for this. The key tests are isolated from the real `.env` (fixture `isolated_env`). The leak test now
  also checks numbered key values. The user has already filled the keys: 7 found (count only, values never printed).
- CLAUDE.md has a PROJECT section at the top. README has a project banner. `.gitignore` covers the project output folders.
- Fast suite: **265 passed, 2 skipped**. The 2 skips (`test_report_builds_and_is_stamped`, `test_saved_results_index...`) need
  `report/figures/`, which is gitignored and so missing on a fresh clone. They now skip with a clear message until `run_all.py` (full) has
  run (Stage 9). This was a gap in the OEL repo, not a regression.

## 2026-12-22: Session 1b (plan written, folder organised)

Done
- Moved `progress/` into the working repo (`project/progress/`), so the records are versioned with the code.
- Put the specs into the repo: `docs/specs/oel_original/` (the original OEL PDF, moved from the repo root with `git mv`,
  plus the original generator) and `docs/specs/project/` (the project PDF, the cut-down OEL PDF, the project generator).
  `instructor_docs/` in the top folder keeps the untouched originals.
- Wrote the development plan `progress/PLAN.md` (stages 0-10, target layout, risks), the decisions register
  `progress/DECISIONS.md` (D-0 to D-21), the requirements tracker `progress/REQUIREMENTS_TRACKER.md` and the `progress/README.md` index.
- Checked the code before planning: 21 code references point into `docs/` (so moving the OEL docs is a Stage 0 code step with tests),
  and nothing references the spec PDF path.

Findings recorded in the plan
- The stress instance (149 parcels) is infeasible under any capacity reading (D-3), so min-conflicts will minimise violations, and we report this.
- The constraint models must keep forward checking sound. Some constraints (depot bays, merging of trips) can only be decided late. Stage 2 freezes the model first.
- `plan()` with arbitrary goals must not move the charging stations (D-12, check in Stage 1).

Not done yet (on purpose)
- Nothing is committed on branch `project` yet. The uncommitted changes are the spec move and the new `progress/` + `docs/specs/` files.
  They will be committed in Stage 0, after the venv is rebuilt and the test suite has run (repo rule: run the tests before every commit).
- The branch is not pushed yet (planned at the end of Stage 0).

Next
- Stage 0 of PLAN.md, when the user says to execute.

## 2026-12-22: Session 1 (setup and analysis, no coding)

Done
- Cloned `https://github.com/saadsafi123/Autonomous-Delivery-Agent---AI.git` into `oel/` (branch `main`, last commit `146c4b5`).
  This copy stays untouched as the reference for the finished OEL.
- Copied it to `project/` and created the local branch **`project`** there. All project work happens in `project/`.
- Tidied the top folder. Instructor files moved to `instructor_docs/` (`oel_original/`, `project/`).
- Ran the new generator with `--project`. The OEL instance is unchanged (`b4af44b6`). Project settings saved in `progress/project_instance.json`.
- Read all three PDFs, both generators, the repo's CLAUDE.md and README, and the main module interfaces.
- Wrote `progress/01_project_analysis.md`: spec comparison, our instance, a task-by-task gap analysis, first design ideas.

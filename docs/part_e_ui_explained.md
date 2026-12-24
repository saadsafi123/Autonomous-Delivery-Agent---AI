# Part E: the Streamlit UI, explained step by step

Run it with `streamlit run app/streamlit_app.py` (URL printed in the terminal, normally http://localhost:8501).

## The idea in one paragraph
Streamlit re-runs the whole Python script from top to bottom every time a widget changes. So the app is written as "read the sidebar, build a
`Config`, ask the backend for results, draw them". Anything expensive is cached so a rerun only recomputes what the changed widget really affects.
The UI contains no algorithm: it calls the same code that produced the report (`src/search`, `src/sim.py`, `src/llm`).

## The three files

### src/ui_backend.py (no streamlit inside, so it can be tested directly)
* `default_params()` the sidebar defaults = the assigned instance (slip 0.20, stops, twists on, tank 160, rival depth 5, rival max stay 2).
* `make_config(p)` turns the sidebar values into the ONE `Config` (this is the "everything config-driven" rule: the UI never has its own copy of a
  parameter). If the chosen fragile stop is not among the chosen stops it falls back to the first stop instead of crashing.
* `param_problems(p)` cheap checks that give a plain-language message before any search: no stops, a stop on the depot or on a blocked cell, more than 8
  stops (the state space doubles with every stop), a tank below the cheapest move.
* `structural(cfg)` resets slip, rival and weight fields to their defaults. It is the cache key for everything the planner computes. Slip and rival
  settings do not change the map, the heuristic tables or the A* plan, so changing the slip reuses all of it and only the simulation is redone.
* `get_context_safe(cfg)` builds (or fetches) the world through `get_context` and turns the expected failures into messages: "the fuel twist would not
  bind" (tank >= the 323 fuel the cheapest tour needs), "no feasible station set" (tank too small), unknown terrain, and so on. It never raises for those.
* `run_algorithm(...)` one search with the node and time caps. For Greedy / A* / weighted A* it builds the chosen heuristic (own, baseline 1, baseline 2).
  Peak memory is measured with `tracemalloc` in a second identical run, but only when the first run took under 3 s (the memory pass is about 4x slower).
* `status_text` maps `cap_nodes` / `cap_time` to "did not finish within cap".
* `fuel_profile` replays a route through the problem and returns the fuel after every move; `route_facts` derives fuel burned, lowest fuel, refuels and the
  delivery order from it.
* `draw_grid`, `draw_fuel`, `draw_bars` the matplotlib figures. One-way streets are one `quiver` call (an earlier version used one `annotate` per street
  and took 4 s). Every figure gets `fig.text(stamp)`.

* `route_frames` and `episode_frames` turn a planned route or a recorded game into a list of "frames" (position, rival, cost, fuel, event). `city_payload`
  adds the grid, stops, stations and one-way streets, and `city_html` puts all of it as JSON into `app/city_map.html`.

### app/city_map.html (the animated city map)
A drawing page in plain HTML + JavaScript with no library. **It calculates no route, cost or outcome: Python sends every number, the page only draws them.**
* One `paint...` function per terrain (`paintRoad`, `paintGrass`, `paintMud`, `paintFord`, `paintBlocked`). The city is painted once into a hidden picture;
  `background` scales it for the current view and keeps the result until the view moves; each frame copies that and draws the route, pins and vehicles on top,
  which keeps it smooth (about 60 pictures per second while playing, about 11 while paused).
* `rng(r, c)` is a small random generator that depends only on the cell, so houses and flowers look the same every time. It is decoration only.
* `turn` and `frac` say where the van is: `frac` runs from 0 to 1 between two recorded turns, and the van is drawn in between.
* `camera` moves the view (whole city or follow the van); `panel` fills the box on the right; `describe` writes the sentence for the current turn;
  the trip log lists the turns where something happened (delivery, refuel, slip, wait), and a click jumps to that turn.

### app/streamlit_app.py
* `sidebar_params()` creates every widget with a `key`; the values live in `st.session_state`. "Reset to instance" is a button callback that writes the
  defaults back into those keys.
* Cached functions: `build_world` (`st.cache_resource`, the world with its fuel station search, about 8 s the first time per structure),
  `plan_cached`, `compare_cached`, `episode_cached` (`st.cache_data`), and PNG caches for the figures.
* `main()` makes the seven tabs and, inside each one, the content. `banner()` prints the green sign above the tabs with `config.stamp()` (all four full names and CMS IDs,
  wrapped, never truncated). Settings errors are shown as `st.error` inside every tab, so the stamp stays on screen.
* Route planning tab: runs the chosen algorithm automatically on every change; city map + metrics + fuel chart; the runtime of the rerun is printed.
* Play vs rival tab: `run_episode(..., trace=True)` plays one whole seeded episode (slips and rival are seeded by the game number); the buttons under the map only move
  an index through that trace, which is why stepping is instant. The rival is drawn where it stands after its reply to the agent's move.
  Under the map, two closed sections open on a click: `agents_explained()` (naive follower and game agent side by side, plus the saved 30-game result read from
  `C_paired_outcomes.csv`) and the final result with the win / draw / loss rule.
* Algorithm comparison tab: runs the selected algorithms under the same caps (button, because DLS and IDS can each use the whole time cap).
* LLM tab: `llm_explained()` is a closed section that explains the dispatcher for the viva (seven steps from request to final answer, Sense-Reason-Act mapping, the three tools, evaluation colours, replay or live mode). Normal mode replays Gemini's
  words from `src/llm/cache` (no key); the tools (planner, simulator, validator) always run now. The live checkbox exists only if `KeyPool.from_env()` finds keys (only the COUNT is shown).
  Every step is shown as Thought / Action / Observation; `ui_backend.tool_sentence()` turns the tool result into words and *Raw tool result* shows the original data. Then the route on the map.
  Colours: green = right answer, blue = a note (`event_sentence()`), yellow = the validator stopped an input, red = Gemini made a mistake. A request without an answer key gets no verdict.
* Saved results tab: the 12 key results first (`KEY_RESULTS` in `src/results_index.py`: question, finding, how to read it), grouped by Part, each behind a click; a test checks that every finding agrees with
  its saved table. The closed section *All saved results* lists every file: `report/tables/*.md` (already stamped) and `report/figures/*.png`.
* How it works tab (`tab_how`): our heuristic in plain words; the chart, the results table and the algorithm list are closed expanders that open on a click. `ui_backend.heuristic_steps()` takes our own h apart at every turn of the A* route
  (nearest, tree links, farthest, h, true cost left); the slider picks a turn and `heuristic_sentences()` writes that turn's real numbers as five short lines.
  The numbers follow the sidebar. "True cost left" is total cost minus cost so far: this is exact because the rest of an optimal route is itself optimal.
  The table under "Results: did our heuristic help?" is a saved result (`B_heuristic_astar_runs.csv`) and says so. Only the slider block reruns (`st.fragment`), so it is quick.

## How the tests work without a browser
`streamlit.testing.v1.AppTest.from_file(...)` runs the script in-process and exposes the widgets and elements. `tests/test_ui.py` checks: it loads with no
exception, the page banner above the tabs contains each member's full name and CMS ID exactly once, changing slip and algorithm reruns, a cap shows "did not finish within cap", tank 400
shows the "would not bind" message on every tab, "Reset" recovers, no stops shows a message, the map contains exactly the planned route and the recorded game, the LLM tab replays a
recorded request. Figure stamps are checked on the backend functions (`fig.texts`).

## Known limits (honest list)
* A tank so small that no station set works is found only after 200 attempts (about 25 s, once; the failure is cached afterwards).
* The Play vs rival tab shows the recorded episode, it does not let you steer the agent.
* Replay mode answers only the 20 recorded requests (the cache key contains the request text and the system prompt, which contains the slip probability,
  so replay always uses the default settings; live mode uses the sidebar).
* `rival_type` has one choice (blocker), because that is the rival of the assigned instance.

## 5 likely viva questions
1. **The examiner says "change the slip probability to 0.5 and show me". What happens?** Move the slider. The script reruns, `make_config` builds a new
   `Config` (slip 0.5). `structural()` ignores slip, so the world and the plan come from the cache; only the Play episode is simulated again (about 1 to 5 s).
   Rerunning the whole report instead is one command: edit `slip_probability` in `Config` (or pass it) and run `run_all.py`.
2. **Examiner: "put a stop at row 10, column 10".** Add the cell in the "Delivery stops" box (any free cell). `param_problems` rejects blocked cells or the
   depot with a message. The world is rebuilt once (stations are re-checked for feasibility, about 8 s), then everything works with 4 stops. The fragile
   stop falls back to the first stop if the old one was removed.
3. **Why does a very large fuel capacity give a message instead of a plan?** The fuel twist only counts if the tank is smaller than the least fuel any tour
   needs (323 here). With 400 the twist would change nothing, so `build_fuel` raises "would not bind", `get_context_safe` turns it into a sentence, and the
   user is told to lower the capacity or switch the twist off.
4. **How do you make sure a parameter change shows up within seconds?** Three caches: the world (`cache_resource`), the plan and comparison results
   (`cache_data`, keyed by `structural(cfg)` plus the algorithm settings), and the rendered PNGs. Only the part whose inputs changed is recomputed. The
   runtime of the rerun is printed under the metrics table.
5. **Where is the stamp, and how do you know it is on every screen?** `banner()` prints `config.stamp()` (the function from `oel_instance.py`, never
   hand-typed) once in the sign above the tabs, the city map shows it under the picture, every figure has it as `fig.text`, every table is preceded by it as a caption, and `test_ui.py` asserts
   that all four names and IDs are in each tab, also when the settings are infeasible.

# Start here: the whole project in simple words

Saad Safi (466810) | Muhammad Aitazaz Ahsan (457366) | Ehtisham Ahmed (486682) | Hina Mehboob (465967)

## The story
A delivery van drives in a grid city of 34 x 34 cells. It starts at the depot (29,15) and must deliver 3 parcels, at (27,23), (14,24) and (21,24).
* Every cell has a price to enter: road 5, grass 7, mud 8, ford 9. Black cells are blocked.
* **Twist 1, one-way streets:** a quarter of the streets can be driven in one direction only.
* **Twist 2, fuel:** the tank holds 160. Entering a cell burns its price. Charging stations fill the tank.
* **Twist 3, fragile cargo (our own idea):** until the parcel for (21,24) is delivered, mud and ford cost double.
* **Slip:** 20 % of moves go to a wrong neighbouring cell.
* **Rival:** a "blocker" that tries to stand in our way.

## What each Part asks, and where our answer is
| Part | Asked, in short | Our answer | Main files |
|---|---|---|---|
| A | Turn the city into a NumPy grid, compare fast and slow code, describe the agent (PEAS), classify the world | Vectorised cost map, 14 x faster than a loop on our grid | `src/world.py`, `src/twists/`, `docs/part_a_*.md` |
| B | Write 6 searches ourselves, invent a heuristic and prove it never overestimates | Best route costs 418. A* with our heuristic looks at 4,355 states, UCS needs 49,335 | `src/search/`, `src/heuristics.py` |
| C | Play against the rival with Minimax and Alpha-Beta, handle slips, 30+ games | Alpha-Beta saves 84.5 % of the work. The agent loses most games at slip 0.20 because it runs out of fuel | `src/game/`, `src/sim.py` |
| D | An AI chatbot that turns sentences into tool calls, 20 test requests, a safety check | 17 of 20 requests correct. The checker caught 87 of 87 errors we planted | `src/llm/` |
| E | A UI, one command for all results, 30 scenarios, ablation, failure analysis, ethics | Streamlit app, `run_all.py`, 30 scenarios with confidence intervals | `app/`, `run_all.py`, `experiments/` |

## How to use it
Open a terminal in the project folder and run `.venv\Scripts\activate` first.

| I want to | Type |
|---|---|
| Open the app | `streamlit run app/streamlit_app.py` |
| Change a parameter in the viva | `python run_all.py --viva --slip 0.5` |
| Run the quick tests (about 5 minutes) | `python -m pytest -m "not slow"` |
| Rebuild a small version of all results (10 to 15 minutes) | `python run_all.py --quick` |
| Rebuild everything (over 3 hours) | `python run_all.py` |
| Rebuild the report | `python report/build_report.py` |

In the app:
1. **Route planning:** choose an algorithm on the left and see the route, its cost and the fuel graph. Press *Play* to watch the van drive it.
2. **Play vs rival:** press *Play* to watch the van drive one game with slips and the rival. *+1* moves one turn, *End* jumps to the result, *Whole city* / *Follow van* change the view. Set slip to 0 to see the van finish. Two sections under the map open on a click: the difference between the two agents, and how win, draw and loss are decided.
3. **Algorithm comparison:** press *Run comparison* for a table of all the chosen algorithms.
4. **LLM dispatcher:** pick one of the 20 requests and press *Run dispatcher*. Gemini's words are saved, so it needs no internet; the routes are calculated now. Click *How the LLM dispatcher works* for the steps and the colours (green = right, blue = note, yellow = stopped by the validator, red = Gemini made a mistake). To write your own sentence, tick *Use live Gemini*.
5. **Saved results:** the 12 key results as questions (click one for the finding, the figure and the table). Every other table and figure is in *All saved results* at the bottom.
6. **How it works:** our own heuristic explained with live numbers (move the slider to any turn). Click a section to open the chart, the results or every algorithm in one line.

## What is extra (not asked for)
These support the results. You do not need them to meet the requirements: weighted A* in the app, the validator fault-injection test, the rival-patience, tank-size, budget and wait-cost studies, the loss diagnosis (`C_diagnosis_*`), and the game replay files in `report/traces/C_*`.

## Weak points to admit in the viva
* At our slip of 0.20 the van usually runs out of fuel before finishing.
* Our game-playing agent does not beat a simple "follow the route and wait" agent.
* The tuned weights are weak evidence, because most tuning games were lost.
* The AI model failed 3 of 20 requests (10, 14, 19): the route was planned well, but its last sentence was wrong. The validator checks arguments, so it could not stop these; only planted errors show its value.
* The script gave us 3 stops although the assignment text says 4 to 6. We did not change the script.

## What to read before the viva, in this order
1. This page. 2. `docs/viva_guide.md` (45 questions with answers). 3. The `..._explained.md` file of each Part. 4. The short algorithm files: `bfs.py`, `ucs.py`, `astar.py`, `dfs_dls.py`, `ids.py`, `greedy.py`, `minimax.py`, `alphabeta.py`.

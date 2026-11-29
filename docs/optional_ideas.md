# Optional ideas (NOT implemented; only if we decide to at the end)

- UI Plan tab: add an expander showing h(start) and the real cheapest distances from the depot to each stop
  (128 / 182 / 223 for our instance) so the heuristic table can be shown live in the viva.
  Where: app/streamlit_app.py (Plan tab) using OwnHeuristic.d() and h(initial_state) from src/heuristics.py.

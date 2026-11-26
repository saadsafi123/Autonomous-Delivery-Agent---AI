# Part D: the LLM dispatcher

Code: `src/llm/` (constraints, tools, validator, agent, keypool, evaluate, mock, make_requests, run). Tables `report/tables/stage5_*`, figure `stage5_llm.png`, traces `report/traces/llm_trace_*`. Regenerate with **`python -m src.llm.run`** (replay mode: reads `src/llm/cache/`, no network, no API key).

## Design in one page
* **SDK:** `google-genai` (current official SDK; `google-generativeai` is deprecated). The Thought/Action/Observation loop is our own (`agent.py`) on Gemini function calling, so no LangChain is needed.
* **Models:** `GEMINI_MODEL` in `.env` (comma list). The first is primary for every request; the others are only fallbacks (quota, rate limit after the keys were tried, unavailable, not found). `gemini-flash-lite-latest` answered 404 not found in the smoke test and is dropped (`src/llm/dropped_models.json`). Keys: `GEMINI_API_KEYS` (14 found, count only), round-robin, exponential backoff with jitter per (key, model), invalid keys skipped.
* **Cache and replay:** one JSON per call in `src/llm/cache/`, key = sha256(model, system prompt, conversation so far, tools, request id, temperature 0). No keys inside. Replay (default) answers only from the cache; `--live` calls Gemini for what is missing.
* **Planner constraints** (`constraints.py`): `stop_order` (stops delivered first), `avoid_terrains`, `max_fuel` (total fuel burn), `forbidden_cells`. Enforced by filtering the transition model; `max_fuel` adds the burn to the state, pruned with our own heuristic (its tables are in terrain cost = burn). Default constraints wrap nothing, so Part B results are unchanged (tested). Impossible requests return `infeasible` with a reason.
  *Instance fact found on the way:* the map is a one-way maze, so avoiding any single terrain disconnects the stops (avoiding mud leaves 115 of 858 cells and no stop reachable). "Avoid mud" is therefore genuinely infeasible, and so is any fuel cap below 359 (the cost-optimal tour already burns 359; the lower bound is 304).
* **Tools** (JSON in, JSON out): `plan_route`, `simulate` (Part C simulator, slip + seed), `check_fragile_exposure` (the custom tool for the fragile twist). Routes are passed by `route_id`, never retyped.
* **Tool layer vs validator:** tools only check shape and are lenient with values (unknown algorithm falls back to astar, unknown terrains/stops are ignored) but echo the constraints really applied. The validator (`validator.py`) checks values against the instance BEFORE execution and returns a corrective message: unknown tool/parameter, wrong type, unknown algorithm, unknown terrain, bad stop number, fuel out of range, bad cell, slip out of range, bad seed, unknown route_id.
* **Evaluation** (`evaluate.py`): arguments compared with a hidden gold spec, the final route re-checked independently (`check_route`), every wrong tool / invented argument / ignored constraint listed in `stage5_failures.md`.

## Sense - Reason - Act (Lab 3) mapping
| Lab 3 | In the dispatcher | Where |
|---|---|---|
| **Sense** | The customer's text; the system prompt (instance facts: stops, terrains, tools); every Observation (tool result JSON, or the validator's rejection message) | `run_request` turns list |
| **Reason** | The model's `Thought:` and its choice of tool and arguments; our validator also reasons about the arguments before acting | model + `validator.py` |
| **Act** | The tool call (plan / simulate / check) executed on the world model; the final answer to the customer | `tools.execute` |
| cycle | Observation goes back into the next Sense; the loop stops at a final answer or after 8 steps | `agent.py` |

Trace `llm_trace_request9_validator_correction.md` shows one full cycle with a correction: step 1 Sense (request), Reason + Act (`plan_route(avoid_terrens=...)`, a typo), Sense (validator: unknown parameter), Reason + Act (corrected call), Sense (planner: infeasible), final answer. `llm_trace_request6_success.md` is a plain success (it also shows an unneeded extra tool call).

## Results (primary model gemini-3.5-flash-lite, temperature 0, cache replay)
Honest scope note: the free API keys were being rate limited, so the first live run was stopped after 53 cached calls (49 flash-lite, 4 flash). Request 3 was then answered with ONE live call run (`python -m src.llm.run --live --only 3`, Stage 5b), so all 20 requests are now answered; the `gemini-3.5-flash` bonus column is still almost empty (1 of 20 requests).
* **Main table:** 20 of 20 requests succeed (Wilson 95 % CI [84, 100] %), mean cost gap to the optimum 0.30 % (the only non-optimal request is the one that asks for greedy search), 1.45 tool calls and 2.50 LLM calls per request, against 1.10 tool calls for the direct planner (which is an oracle with the gold spec, 100 % by construction).
* **Wrong tool:** in 5 of 20 runs the model called a tool nobody asked for (`simulate` in requests 3, 6, 7, 17, `check_fragile_exposure` in requests 3 and 12). The result was still correct; it costs tool calls.
* **Invented argument:** 1 case: `avoid_terrens` (typo) in request 9.
* **Ignored constraint:** 0.
* **Validator:** 20/20 with and without it; it blocked the one typo (the model then corrected itself). **The validator gain on this run is zero.** Without it the lenient tool dropped the typo silently, but the result echoes `applied_constraints` (empty), and the model noticed and retried by itself. With 19 runs, one invented argument and a strong model the data cannot show a gain; the mock-LLM tests show the cases where it matters (unknown terrain silently ignored, so an infeasible request is answered with a route).
* **Model fallback in practice:** in the cached request-9 run one step was answered by `gemini-3.5-flash` while the primary was rate limited.
* **"Thought:"** compliance is low for flash-lite (it often calls the tool without text); `Thought: (none)` is shown as such in the traces.

## Validator fault injection (Stage 5b, CONTROLLED experiment, not real LLM behaviour)
`python -m src.llm.fault_injection` (no network, seeded, about 1 minute; `--quick` = 2 seeds). A perfect mock dispatcher (OracleLLM) has each tool call corrupted with probability 0.30 by ONE invalid argument: a stop number that does not exist (7), the terrain "swamp", the algorithm "dijkstra", `max_fuel` out of range (-100, 0 or 50000), or an unknown parameter. 10 seeds x 20 requests, identical corruption in the validator-ON and validator-OFF arms. Table `report/tables/stage5b_fault_injection.md` (stamped, with per-call CSV).
* **Real result, stated next to it:** Gemini made 1 invalid argument in 20 requests and corrected it from the tool echo, so 20/20 with and without the validator. The real data cannot measure the validator; the injection can.
* **Injected:** 87 faulty calls with the validator (the corrected retry can be corrupted again), 64 without. **Validator ON: 87 of 87 caught, 0 reached a tool, 200/200 requests succeeded.** **Validator OFF: all 64 reached a tool; 184/200 requests succeeded (95 % CI 87 to 95 %).**
* **What the unvalidated tool did:** bad stop ignored, unknown terrain ignored, unknown algorithm replaced by astar, unknown parameter dropped (all silent), bad fuel answered "infeasible" or accepted as given. Silent dropping is harmless only when the lost value did not matter for that request: bad fuel was the worst (4 of 14 runs still correct).
* **Limits:** the corruption rate and the five fault kinds are our choice, the mock retries with gold arguments after a rejection (a real model might not), so these numbers show the mechanism and not a Gemini failure rate.

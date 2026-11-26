Saad Safi (466810) | Muhammad Aitazaz Ahsan (457366) | Ehtisham Ahmed (486682) | Hina Mehboob (465967)

**Validator fault injection (controlled experiment, mock LLM + injected invalid tool arguments)**

**CONTROLLED EXPERIMENT. NOT real LLM behaviour.** A perfect mock dispatcher (OracleLLM) is wrapped so that each tool call is corrupted with probability 0.3 (one invalid argument, kinds listed below), 10 seeds x 20 requests, identical corruption in both arms. Nothing here says how often Gemini makes these mistakes; it shows what the validator does WHEN a model does.

**Real LLM result (Part D, Gemini, 20 requests, no injection):** validator OFF 20/20 (100%) [84, 100], validator ON 20/20 (100%) [84, 100]. The real data cannot show a validator gain because the model made 1 invalid argument in 20 requests and corrected it from the tool's echo. The experiment below is the stress test the real data cannot give.

| arm | runs | success |
|---|---|---|
| no faults (mock dispatcher) | 20 | 20/20 |
| faults, validator ON | 200 | 200/200 (95% CI 98-100%) |
| faults, validator OFF | 200 | 184/200 (95% CI 87-95%) |

| arm | faults injected | caught (blocked, tool not run) | reached a tool | requests that succeeded (runs with a fault) |
|---|---|---|---|---|
| validator ON | 87 | 87 | 0 | 61/61 |
| validator OFF | 64 | 0 | 64 | 45/61 |

Per fault type:

| fault | injected | caught by validator | with validator: request still succeeded | without validator: reached a tool | what the tool did | without validator: request succeeded |
|---|---|---|---|---|---|---|
| bad_stop_index | 18 | 18/18 | 18/18 | 15/15 | 13 x bad stop silently ignored; 2 x tool answered infeasible | 11/15 |
| bad_terrain | 15 | 15/15 | 15/15 | 9/9 | 9 x unknown terrain silently ignored | 9/9 |
| unknown_algorithm | 18 | 18/18 | 18/18 | 13/13 | 10 x silently replaced by astar; 3 x tool answered infeasible | 11/13 |
| bad_fuel | 16 | 16/16 | 16/16 | 14/14 | 10 x tool answered infeasible; 4 x accepted as given | 4/14 |
| unknown_parameter | 20 | 20/20 | 20/20 | 13/13 | 13 x unknown parameter silently dropped | 12/13 |

How to read it: with the validator ON the tool never sees a bad argument; the model gets the error text, re-plans with the corrected call (the mock retries with the gold arguments), and the request still succeeds. With the validator OFF the lenient tool layer accepts the bad value (ignores or replaces it) or errors; the request succeeds only if the lost information did not matter for that request (for example a bad terrain name in a request that avoids nothing), and fails where it did (the user's real stop order or terrain avoidance is dropped, so the route violates it). More faults are counted in the ON arm because the corrected retry is a new call that can be corrupted again. The 'request succeeded' columns are per RUN (the run that contained the fault), so one run can appear in several rows. Per-run failure reasons are scored by the same automatic checker as the real runs.

# Part D explained: the LLM dispatcher (Part D)

Design and results: [part_d_llm_agent.md](part_d_llm_agent.md). This file walks through the code and gives viva answers.

## Files
* `src/llm/constraints.py`: `Constraints` (stop order, avoided terrains, max fuel burn, forbidden cells), `ConstrainedProblem` (filters moves), `BurnTrackedProblem` (adds burn to the state, prunes with our heuristic), `plan()` (runs BFS/UCS/A*/Greedy/DLS/IDS under the constraints, returns ok / infeasible / unfinished), `check_route()` (re-checks any route without trusting the planner). With no constraints nothing is wrapped.
* `src/llm/tools.py`: the three tools and a `Session` that stores routes by id. `src/llm/validator.py`: instance checks before a tool runs.
* `src/llm/agent.py`: the loop and the system prompt. `src/llm/keypool.py`: `KeyPool`, `ModelPool`, disk cache, `GeminiClient`. `src/llm/evaluate.py`: scoring against the hidden gold. `src/llm/make_requests.py` + `requests_20.json`: the 20 requests. `src/llm/run.py`: tables, figures, traces, smoke test. `src/llm/mock.py`: test doubles.

## Viva questions
**1. Why did the LLM fail on request 14?** The request is "stop 1 first, under 450 fuel, avoid the cell at row 22, column 27". The model called the planner correctly and got the best route: cost 472, fuel 380. Then it compared the COST (472) with the FUEL limit (450) and told the user the limit was exceeded. So the plan is right and the answer is wrong, and we count it as a failure (`D_trace_request14_failure.md`). The other failures are request 10 (it planned again without the 400 fuel limit and called 359 "above 400") and request 19 (it wrote a tool call as text instead of answering). Result: 17 of 20.

**2. What does the validator not catch?** Valid but wrong values (stop 2 instead of 3, mud instead of ford), a constraint the user never asked for, a constraint the model left out, a wrong tool choice (e.g. calling `simulate` unasked), a request that is impossible only because of the map (that is the planner's job: it answers `infeasible`), and a correct call whose result the model then misreports. It checks values against the instance, not the user's intent.

**3. Why is the first model primary and the others only fallbacks?** Comparable results need one model answering every request; if any model could answer, the table would mix models. Fallbacks exist only so a rate limit or an outage does not lose a run, and every call records which model and which key INDEX answered, so mixing is visible (the cached request-9 run shows one fallback step). A model that returns not-found (here `gemini-flash-lite-latest`) is dropped.

**4. How do you keep this reproducible without network access?** Temperature 0 and a disk cache keyed by (model, system prompt, conversation so far, tools, request id, temperature); the cache is committed and holds no keys. `python -m src.llm.run` (replay) answers only from the cache and needs no key; a missing entry is reported as "not run", never invented. Everything else (planner, simulator, validator, scoring) is deterministic.

**5. Why return a route_id instead of the route?** A route has about 55 cells; copying it through the model invites typos and invented cells. The id keeps the model out of the data path and lets the tools re-check the route.

**6. Why can "avoid mud" be infeasible?** The map is a one-way maze with every terrain on the way to some stop: avoiding mud leaves 115 of 858 cells and no stop reachable (checked by a reachability test, then by search). The right dispatcher answer is "infeasible", not a quietly relaxed route; request 8 and 9 test that.

**7. Why does the validator show no gain here?** There is one invented argument in 20 runs, and the lenient tool echoes the applied constraints, so the model noticed the dropped argument itself. The three failures have valid arguments, so an argument checker cannot stop them. We report the zero gain as measured; the fault-injection experiment and the mock tests show the cases where the validator decides (unknown terrain silently ignored).

**8. How is the free API quota protected?** Live calls are cached, rate limits trigger backoff and key rotation, and we stopped the first run once the keys were being limited; unfinished requests are "not run".

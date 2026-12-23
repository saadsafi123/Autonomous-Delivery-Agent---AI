# Task 4 explained: the LLM dispatcher

`python -m src.project.dispatcher.run` replays saved answers (no key needed). `--live` calls Gemini for anything not saved. `--ask "..." --live` asks one free question.

## Files
- `dispatcher/tools.py`: the four tools. They call the real planner, simulator, scheduler and network; the model never computes anything itself.
- `dispatcher/validator.py`: checks each call before it runs. The new check is **origin**: a number must appear in the request or in an earlier tool result.
- `dispatcher/agent.py`: the loop: model -> tool call -> check -> run -> result back to the model, at most six times. Key rotation and cache come from the OEL.
- `dispatcher/requests_10.json`: ten requests with an answer key. `probes.json`: six requests with something missing or impossible.
- `dispatcher/run.py`: scoring. Right calls, right arguments, nothing extra, correct figures in the answer, no invented unit.

## Results (gemini-3.5-flash-lite)
| | validator on | validator off |
|---|---|---|
| 10 requests | 8 / 10 | 8 / 10 |
| 6 probes | 6 / 6 | 2 / 6 |

**Failures we saw** (`T4_dispatcher_failures`)
1. *Invented value*: "Is the south corridor risky right now?" -> `slot 0`. Three probes. Blocked when the validator is on; the model then asks for the slot.
2. *Non-existing vehicle*: vehicle 5 was passed on. Blocked.
3. *Invented unit*: "travel time of 489 **minutes**" in two of the ten answers. The tools return plain numbers. The validator checks arguments, not sentences, so it cannot stop this. We found it by reading an answer in the dashboard, then added the check to the scoring.
4. *No "Thought:"* before most tool calls, although the prompt asks for it. Harmless for the result, but the log explains less.

No wrong tool was chosen in the ten requests. Our key for probe x06 was too strict at first (looking the route up before refusing is sensible); we corrected it after reading the run.

## Five likely viva questions
1. **Why check arguments if the model is good?** On clean requests it changes nothing (8/10 both ways). On incomplete ones it decides between a question and a wrong answer (6/6 against 2/6).
2. **What can the validator not catch?** A legal, mentioned value used in the wrong place; a forgotten condition; anything in the final sentence.
3. **How does the origin check work?** It collects all numbers (also "two", "first") from the request and the tool results, and blocks any ID or slot that is not among them.
4. **Why are answers cached?** Results are the same on every run, and the examiner needs no key. The cache contains no keys (tested).
5. **How would you fix the invented unit?** Return the unit with the number ("489 cost units") and check the final sentence before it is shown.

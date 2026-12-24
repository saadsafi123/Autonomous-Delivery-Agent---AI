# Ethics and reflection

Saad Safi (466810) | Muhammad Aitazaz Ahsan (457366) | Ehtisham Ahmed (486682) | Hina Mehboob (465967)

**Who is affected when the rival agent or the LLM dispatcher decides wrongly**

- *Recipients.* A wrong plan or a stranded vehicle means a late or missing parcel. The fragile parcel is the sharpest case: our third twist doubles the cost of mud and ford while it is on board, and a dispatcher that ignores this damages goods someone is waiting for.
- *Other road users.* The rival (a blocker) stands in one-way corridors. A real vehicle doing the same causes queues, and an agent that learns to wait it out, or to push through, shifts the cost to bystanders. Our simulation prices waiting (8 per turn) but does not price delay imposed on others.
- *The operator.* Wasted fuel, a vehicle that cannot refuel (our agent strands in 8 / 16 / 23 of 30 slip-free baselines at slip 0.05 / 0.10 / 0.20, see `report/tables/C_paired_outcomes.csv`), and liability for a decision the operator did not make.
- *Users who trust the dispatcher.* A fluent LLM answer sounds certain. A request such as "use less than 60 fuel" on an instance where every complete tour burns at least 323 can only be answered "infeasible", and a confident wrong plan is worse than no plan.

**Safeguards in the design**

- *Validator* (`src/llm/validator.py`): 13 error types checked against the instance before any tool runs. In the fault-injection experiment 87 of 87 injected faults were caught; without it 64 of 64 faults reached a tool and 16 of 200 requests failed.
- *Infeasibility is reported, not hidden:* an impossible constraint, a fuel tank that cannot reach any station, or an unreachable stop returns a message (UI and `--viva` mode) instead of a route.
- *Fuel limits and stranding checks:* the search prunes states that can never refuel or deliver, so every plan we output can be driven on the stated tank.
- *Budgets and paired outcomes:* a game counts as a win only within 1.25 x the same agent's no-rival cost; stranded or over-2x games are losses and reported, not averaged away.
- *Reproducibility:* everything is seeded from the CMS IDs; the LLM runs replay a committed cache, so the numbers in the report can be re-derived without a key.
- *Logging:* every Thought / Action / Observation, rejection and tool call is recorded (`src/llm/traces`), with no key material in any log (tested).
- *Human confirmation:* the dispatcher proposes a route; the UI shows the plan, cost and fuel profile and the operator starts the run. Nothing executes by itself.

**Limits of the safeguards**

The validator checks form and feasibility, not intent: a well-formed request that is the wrong request passes. Our rival is a simple blocker, so good behaviour against it says little about real traffic. Slips are modelled as a single probability, but real hazards (weather, breakdowns, people) are not. The LLM evidence is 20 requests on one model with every request answered (20/20), so rare failures are not measured, and the validator's gain on real LLM output was zero here (the model corrected itself); its benefit is shown only by controlled fault injection. Human confirmation helps only if the human looks. For real deployment we would add independent monitoring, a safe fallback (stop and report), and external review before the system could affect real people.

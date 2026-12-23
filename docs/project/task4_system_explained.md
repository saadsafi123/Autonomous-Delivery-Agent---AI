# Task 4 explained: one simulated day, and C0 / C1 / C2

Regenerate: `python -m src.project.fleet.compare` (about 10 min, 30 days) -> tables `T4_config_*`, `T4_risk_isolated`, `T4_by_district`, `T4_planned_routes`, `T4_day_log`.

## Files
- `fleet/day_sim.py`: the day. `fleet/baseline.py`: C0. `fleet/compare.py`: the experiment.

## How `DaySim` works
1. `_assign_morning`: C0 deals parcels round-robin; C1 and C2 call `_schedule`, which solves the CSP (backtracking, at most 2,000 assignments, then min-conflicts).
2. `run`: always take the van with the earliest clock. At the depot it loads (`_load`, queue for the bay); on the road it makes one move (`_step`).
3. `_step`: new slot or closed road -> new route; out of range -> roadside help; choose a move (Alpha-Beta if the rival is near); the move may slip; a delayed zone takes twice as long; then the rival answers (`_hunt`).
4. `_disrupt`: closure (slot 3), breakdown (slot 4), swarm (slot 8), each followed by `_reschedule`: every parcel that is not delivered and not on board is scheduled again; each van counts as free when it is expected back.
5. Parcels that cannot be on time go to a late list and are delivered by idle vans. Parcels that no van may carry are reported.

**Time.** A slot lasts 2.4 L because slips stretch drives by that factor (`T1_replanning`). Multiplying the slot and all planned times by one factor leaves the CSP exactly the same.

**What does the planner know?** Only the evidence (weather, clock, events, working sensors). The delays come from the hidden truth in `risk/world_sim.py`.

**Fair comparison.** The three configurations play the same days with the same parcels, delay luck, rival start and slip seeds, so we look at paired differences.

## Results (30 days; exact numbers in the tables)
- **C1 against C0**: about 15 percentage points more parcels on time on disrupted days (14 on normal days). It costs about 10 % more on disrupted days; on normal days the
  difference in cost is within the noise.
- **C2 against C1**: no measurable difference in on-time rate. The risk layer does work: without slips, rival and disruptions it reduces the time lost in delays by about 3 %
  (`T4_risk_isolated`), and on normal days with everything switched on it also saves some time. The 3-slot windows absorb such small savings, so no extra parcel is on time.
- **Interceptions**: C1 is intercepted about 4 times more per disrupted day than C0. No configuration avoids the rival when it plans.
- **Districts** (`T4_by_district`): we compare the on-time rate per district with and without the risk model (fairness check, used in the ethics section).
- **Breakdown of V0**: about three cold-chain parcels per day cannot be delivered by anyone. They count as not on time in all configurations.

## Tests worth showing
- `fleet/audit.py` rechecks each of the 180 days of the comparison from the raw trace: every move, tank level, load, delivery, the depot bay and the breakdown. 0 problems.
- A quiet day (no slips, rival, delays, disruptions) delivers 100 % on time, exactly as scheduled.
- The same day twice gives identical results; C2 with lambda = 0 equals C1.
- The route cost equals the sum over the trace; no van drives onto the closed road; V0 delivers nothing after its breakdown.

## Five likely viva questions
1. **Why does C1 cost more?** Not because of longer plans: the planned routes of C0 and C1 cost the same (`T4_planned_routes`). The extra appears only when slips are simulated,
   and its interval is wide. We first believed that C1 needs many more trips; checking showed that this is not the reason.
2. **Why does C2 not deliver more on time?** It saves only a little time (few alternative streets), and the 3-slot windows absorb it. See `T4_risk_isolated`.
3. **What happens to a van's load when it breaks down?** It is towed to the depot and scheduled again if another van may carry it.
4. **Why min-conflicts after backtracking?** After a disruption a full schedule may not exist. Min-conflicts then gives the best valid partial one.
5. **Why Student-t intervals?** 30 days is a small sample and the variance is unknown.

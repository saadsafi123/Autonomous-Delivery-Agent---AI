# Task 2 explained: scheduling the fleet as a CSP

The formal model (variables, domains, constraint table, bound) is in `task2_csp_model.md`. This file explains the code and the results.
Regenerate: `python -m src.project.csp.experiments` (~2.5 min; `--quick` ~1 min) -> tables and figures `T2_*`.

## The idea in one paragraph
Every parcel needs a vehicle and a slot. Consecutive slots of one vehicle form a **trip**: it leaves the depot full, delivers at most 4 parcels and
comes back. Before its next trip the van needs one empty slot to reload at the single depot bay. A schedule is good if every parcel is in its
window, on a van that can carry it, no trip is overloaded, every van arrives in time, only one van reloads per slot, and no van runs dry.

## Files
- `csp/model.py`: `CSPInstance` (parcels, vehicles, bays, slot length), `domain()` applies rules (a) and (b). `simulate_trip` tries every visiting order that
  respects the slots (at most 4! = 24) and keeps the one that is home first; each drive is `api.leg`, so station detours are included.
  `evaluate_vehicle` turns the slots of one van into trips and checks (c)-(f). `bay_uses` counts reloads for (e).
- `csp/backtracking.py`: `_select` = MRV, `_forward` = forward checking, `_search` = the recursion. `mrv`, `fc`, `lcv` can be switched off for the ablation.
- `csp/min_conflicts.py`: random complete start, then repeatedly repair one conflicted parcel. `DEFER` ("another day") exists only on the stress instance.
- `csp/checker.py`: `check` lists every violated rule; `replay` drives the schedule cell by cell as an independent audit.
- `csp/experiments.py`: all tables and figures.

## Sound pruning (the subtle part)
Forward checking may only delete a value if *no* complete schedule can use it. Capacity is easy: a trip only grows. Travel time is not:
refuelling is a greedy policy, so an extra stop can make a van come home *earlier* (720 of 23,570 random trips). So the time and fuel rules are used for
pruning only when a trip is final (it is full, or no other parcel can still join it). Our first version pruned earlier and was
not strictly sound; the tests now assign nine real schedules in random order and check that no needed value is ever deleted.

## Results (`T2_csp_methods`, `T2_backtracking_ablation`, `T2_min_conflicts_seeds`)
| Instance | Backtracking + MRV + FC | Min-conflicts |
|---|---|---|
| daily (31) | solved, 31 assignments tried, 0 backtracks | solved in 8 steps (60 values evaluated) |
| stress (149) | proves there is no complete schedule (221 assignments) | 51 parcels served without breaking a rule (at most 56 are possible) |

Over ten daily instances: plain backtracking solves 1 of 10 within 100,000 assignments, MRV solves all ten with 186 on average, and forward checking
cuts that to 34. LCV needs *more* (260): it must test every value of a parcel before choosing, and forward checking leaves few dead ends for it to avoid.

**The stress instance has no full solution**, whatever the solver: with one bay there are at most 3 + 11 = 14 trips of 4 parcels = 56 parcels a day. So
min-conflicts serves as many as it can and defers the rest. Over five seeds it serves 47 to 51 parcels. At the end, parcels that still break a rule are deferred
one by one, so the answer is always a valid schedule.
Postponed parcels continue on the next day: all 149 are delivered in 4 days without breaking a rule (`T2_stress_days`). Fewer than 3 days are impossible.

The dashboard shows a different schedule for day 0 than table `T2_daily_schedule`: it tries the nearest trip first (D-27, about 12 % shorter routes), as the day simulation does.
Both schedules keep every rule; a day usually has many valid schedules.

## When does each method work better?
- **Backtracking** when we need certainty: it finds a schedule if one exists and can prove that none exists. It needs MRV and forward checking;
  without them it repeats the same mistake deep in the tree.
- **Min-conflicts** when the instance is large or over-full, or when a good schedule must be repaired quickly. It cannot prove anything: if it finds no
  schedule we do not know whether one exists. It depends on the random start.
- On the daily instance both take well under a second, so the choice only matters under stress.

## Five likely viva questions
1. **What are variables, domains and constraints?** X_p = (vehicle, slot); window x capable vehicles (9 values, 3 for cold chain); rules (a)-(f).
2. **What does forward checking do after an assignment?** It tests every value of every unassigned parcel against the new partial schedule and removes
   those that already break a decided rule. An empty domain means go back immediately.
3. **Why does MRV help so much here?** Cold-chain parcels have 3 values (only V0) and are the hardest to place. MRV places them first, while V0 is still free.
4. **Why does the stress test fail?** Counting: 14 trips x 4 parcels = 56 < 149. Backtracking confirms it independently.
5. **How do you know a schedule is correct?** The checker lists violations by rule, and `replay` drives every trip on the raw map with its own clock, tank and load.

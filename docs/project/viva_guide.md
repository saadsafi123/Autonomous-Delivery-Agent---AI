# Viva guide: project

## Demo script (5-7 minutes)
Start once before the demo so everything is cached: `streamlit run app/control_tower.py`. Open each page once. A link such as `http://localhost:8501/?page=Risk&day=1&slot=7` opens one view directly.
How to read the maps: [dashboard_explained.md](dashboard_explained.md).

| Time | Page | Show and say |
|---|---|---|
| 0:30 | Live day | The sign: names, IDs, our instance. 3 vans, 31 parcels, one depot bay, a blocker, slip 0.20. |
| 1:30 | Live day, **Normal day** | Press Play (2x). Three vans leave with their parcels, slip, charge, wait for time windows; the red rival gets in the way. Click a van to follow it. Click the timeline to jump. |
| 1:30 | Live day, **Day with disruptions** | *Next event*: slot 3 a road closes, slot 4 V0 breaks down (its cold-chain parcels are reported, not given to V1), slot 8 rival swarm. After each one there is a new schedule in the log. |
| 0:45 | Schedule & routes | *Play the plan* (5x) for a few seconds: this is the plan without surprises. Then *Timetable*: at most 4 parcels per trip, one loading van per slot, cold chain only on V0. "Rules broken: 0". |
| 0:45 | Risk (`?page=Risk&day=1&slot=7`) | Parcel 12: the blue route drives through two red zones, the orange one goes around them (+11 travel time, 41 % -> 25 % chance of delay). Question 2 = explaining away. |
| 0:30 | Rival game | Press Play: the dashed square is what Alpha-Beta looks at. After 20 tries the rival gives up and parks (D-24). |
| 1:00 | Dispatcher | p09: cold chain to V2 is refused. Then x02 with the check on and off: a question back against an invented slot. |

## Walkthrough of the code (3-5 minutes)
`src/project/api.py` (plan, cost, leg) -> `csp/model.py` + `backtracking.py` -> `risk/network.py` + `rejection.py` -> `rival/drive.py` -> `fleet/day_sim.py` -> `dispatcher/validator.py`.

## A live change
```
python run_all.py --viva-project --slip 0.1            1-2 minutes, all tasks
python run_all.py --viva-project --bays 2
python run_all.py --viva-project --risk-lambda 3 --breakdown 1
python run_all.py --viva-project --depot 10,19         a blocked cell gives a clear message with free cells nearby
python run_all.py --viva-project --no-fuel --parcels 60
```
All options: `python run_all.py --viva-project --help`. Slip, lambda, bays, capacity and disruptions can also be changed with **What if?** on the pages of the dashboard. For the OEL: `python run_all.py --viva ...`.

## Numbers to know
| | |
|---|---|
| OEL optimum through `plan()` | 418 (4,355 expansions) |
| Cells a van can serve | 438 of 858 |
| Slot length L | 495 (median real round trip, rounded up) |
| Daily CSP | 31 assignments with MRV + forward checking; plain backtracking solves 1 of 10 days |
| Stress CSP | at most 56 of 149 parcels are possible (14 trips x 4) |
| Explaining away | P(event given jam) 0.35 -> 0.29 when it is also rush hour |
| Alpha-Beta, depth 5 | 84.5 % fewer nodes than Minimax |
| C1 against C0 (disrupted days) | about +15 points on time, about +10 % route cost |
| C2 against C1 | no measurable difference |
| Stress instance | all 149 parcels in 4 days (min-conflicts); at least 3 are needed |
| Dispatcher | 8/10 requests; probes 6/6 with the validator, 2/6 without |

## Questions about the whole system
1. **Which algorithms are yours?** Search, Minimax, Alpha-Beta, backtracking, MRV, forward checking, min-conflicts, rejection sampling. pgmpy only builds the network and gives exact answers.
2. **Where do the OEL twists appear?** One-way streets and fuel in every drive; fuel is also CSP rule (f); fragile cargo changes the route while such a parcel is on board.
3. **Which results are negative, and why do you show them?** Alpha-Beta does not beat the follower, and risk-aware costs do not improve punctuality. We measured both on paired runs and looked for the cause.
4. **What did you assume?** The probabilities of the risk simulator, slot length, reload slot, canister, roadside help, hunt budget. All are listed in `progress/DECISIONS.md`.
5. **What would you do next?** Let the CSP minimise route cost, and price roadside help in the game evaluation.

More questions per task: `foundation_explained.md`, `task1_rival_explained.md`, `task2_csp_explained.md`, `task3_risk_explained.md`, `task4_system_explained.md`, `task4_dispatcher_explained.md`.

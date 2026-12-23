# Viva guide: project

## Demo script (5-7 minutes)
Start once before the demo so everything is cached: `streamlit run app/control_tower.py`. A link such as `http://localhost:8501/?tab=5` opens a tab directly.

| Time | Tab | Show and say |
|---|---|---|
| 0:30 | Overview | Our instance: 3 vans, 31 parcels, 1 depot bay, blocker, slip 0.20. Names and IDs are on every screen. |
| 1:00 | Schedule | The CSP result: at most 4 parcels per trip, one reload per slot, cold chain only on V0. "Rules broken: 0", and the replay confirms it. |
| 1:00 | Risk | Slot 8: P(delay) per zone. Change the evidence under "Ask the network". Blue = plain route, red = risk-aware. |
| 1:30 | Day simulation, **normal day** | Remove all disruptions in the sidebar. Move the time slider: vans, open parcels, rival. |
| 1:30 | Day simulation, **disruptions** | Put them back. Slot 3: road closed. Slot 4: V0 breaks down; cold-chain parcels are reported, not given to V1. Slot 8: swarm. |
| 1:00 | Dispatcher | Request p09 (cold chain to V2: refused). Probe x02 with the validator on, then off: a question back against an invented slot. |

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
All options: `python run_all.py --viva-project --help`. Slip, lambda, bays, capacity and disruptions can also be changed in the sidebar. For the OEL: `python run_all.py --viva ...`.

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

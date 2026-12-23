# The dashboard, explained step by step

Start: `streamlit run app/control_tower.py`. The first page takes about 20 to 40 seconds (one whole day is simulated), later changes a few seconds.

## The idea
Python computes, the browser only plays it back. The simulator writes down everything that happens in a day (the "tape"). The map page gets this
recording as data and moves the vans between the recorded cells. So what you see is exactly the day that is counted in the result tables.

## The pages
| Page | Task | What to look at |
|---|---|---|
| Live day | 4 | One day as an animation: vans, rival, closed road, breakdown, deliveries, timeline |
| Schedule & routes | 2 | Which van delivers which parcel in which slot, the rules, and the trips on the map |
| Risk | 3 | Chance of a delay per zone, a normal and a risk-aware route, questions to the Bayesian network |
| Rival game | 1 | One drive against the rival, turn by turn; the dashed square is the 7x7 window of the game search |
| Dispatcher | 4 | Requests in plain language, the check of every value, the planned trip on the map |
| Results | all | Every table and figure of the report |
| About | - | Our instance and how a day works |

## Reading the live map
- Our vans are **blue (V0), orange (V1) and magenta (V2)**. The striped red car is the rival; when it is faded it rests until the next slot.
- A pin is an open parcel: dark = standard, red = fragile, light blue = cold chain, grey = no van can carry it any more. A ring in a van's colour means the parcel is on board of that van.
- A green tick is a parcel on time, an orange tick a late one. The dashed line is the plan of a van to its next customer.
- Timeline below the map: full colour = driving, pale colour = too early and waiting for the customer's time window, grey = loading, amber = waiting for fuel, red = out of service. Dots are deliveries. Click anywhere to jump there.
- *Next event* jumps to the next closure, breakdown, swarm or late parcel. *V0 / V1 / V2* follows one van. *Risk zones* shows the chance of a delay in the current slot. Space = play / pause, arrow keys = back and forward.

## The files
- `src/project/fleet/day_sim.py`, class `Tape`: the recording. `steps` (every move with start and end time), `phases` (driving, loading, waiting ...), `plans` (planned cells) and `rival`. It is written only with `trace=True` and never read by the simulation, so it cannot change a result.
- `src/project/ui_map.py`: turns results into the data of the maps. No Streamlit inside, so `tests/project/test_ui_map.py` can compare the data with the simulation.
- `app/fleet_map.html`: the map with several vans. `app/city_map.html`: the OEL map with one van. The drawing functions (houses, roads, cars) exist only once, in the OEL page; `ui_map.painters()` copies them into the other page.
- `app/control_tower.py`: the pages and settings. Only the open page is computed.
- `.streamlit/config.toml`: the light and the dark colours, and no Deploy button.

## Settings
The main choices are on the page itself. The sidebar (`>>` at the top left) holds the what-if changes and shows only what the open page uses. Every change is written into the link of the page, for example
`?page=Risk&day=1&slot=7`. So a link opens exactly one view, which helps in a demo, and nothing is lost when the light / dark button loads the page again.

## Likely questions
1. **Is the animation a second simulation?** No. The browser gets positions and times and draws them. A test checks that every van cell, delivery, cost and interception on the map equals the simulator's result.
2. **Did the recording change your results?** No. Nine days (3 days x C0, C1, C2) gave identical results before and after it was added.
3. **Why do vans wait so often?** A parcel may not be delivered before its time window. The schedule keeps the slots, so a van that is early waits at the door.
4. **Why does a service car bring fuel?** Every slip burns extra fuel. If a van can no longer reach a station, it waits 250 time units for help; that time counts as cost.
5. **What happens with 2 parcels per van?** With one depot bay at most 3 + 11 = 14 trips fit into a day, so 28 parcels. 31 are waiting: no valid schedule can exist, and the page says so. With two bays min-conflicts finds one.
6. **Why is there no win against the rival in many games?** Compare both drivers in the table under the game. Over 120 games Alpha-Beta is not better than the simple follower; the Results page shows it.

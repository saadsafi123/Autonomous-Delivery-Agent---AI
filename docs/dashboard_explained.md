# The dashboard, explained step by step

Start: `streamlit run app/control_tower.py`. The first page takes about 20 to 60 seconds (one whole day is simulated); a turning wheel says what it is working on. Later changes take a few seconds.

## The idea
Python computes, the browser only plays it back. The simulator writes down everything that happens in a day (the "tape"). The map page gets this
recording as data and moves the vans between the recorded cells. So what you see is exactly the day that is counted in the result tables.

## The pages
| Page | Task | What to look at |
|---|---|---|
| Live day | 4 | One day as an animation: vans, rival, closed road, breakdown, deliveries, timeline |
| Schedule & routes | 2 | The plan of the morning: played as an animation, as a timetable, or all trips on one map |
| Risk | 3 | Chance of a delay per zone, a normal and a risk-aware route, questions to the Bayesian network |
| Rival game | 1 | One drive against the rival, turn by turn; the dashed square is the 7x7 window of the game search |
| Dispatcher | 4 | Requests in plain language, the check of every value, the planned trip on the map |
| Results | all | Every table and figure of the report |
| About | - | Our instance and how a day works |

## Reading the live map
- Our vans are **blue (V0), orange (V1) and magenta (V2)**. The striped red car is the rival.
- The rival gives up after 20 tries near a van (rule D-24, otherwise it could hold a van forever). It then parks at the roadside, small and faded, with the word RESTS (GAVE UP in the rival game), and vans can pass it.
- A pin is an open parcel: dark = standard, red = fragile, light blue = cold chain, grey = no van can carry it any more. A ring in a van's colour means the parcel is on board of that van.
- A green tick is a parcel on time, an orange tick a late one. The dashed line is the plan of a van to its next customer.
- Timeline below the map: full colour = driving, pale colour = too early and waiting for the customer's time window, grey = loading, amber = waiting for fuel, red = out of service. Dots are deliveries. Click anywhere to jump there.
- *Next event* jumps to the next closure, breakdown, swarm or late parcel. *V0 / V1 / V2* follows one van. *Risk zones* shows the chance of a delay in the current slot. *Symbols* (only on small screens) explains the signs. Space = play / pause, arrow keys = back and forward.

## Schedule & routes: plan and reality
The schedule is made **before** the vans leave (Task 2). It answers three questions for each of the 31 parcels: which van, which trip, which slot. The page has three views of the same plan:
- **Play the plan**: the vans drive exactly as planned, without slips, rival or delays. Every delivery happens at the time the schedule checker calculated (a test compares them).
- **Timetable**: one row per van. A coloured bar is a trip, a number is a parcel handed over in that slot, grey means loading. The table below has one line per trip: when the van loads, in which slots it delivers, the parcels in driving order,
  when it is back and when it *must* be back. Times are in slots: 4.1 = shortly after slot 4 begins.
- **All trips on the map**: click a trip to see only that route.

The **Live day** then shows what really happens to this plan. Comparing the two pages shows why slips, the rival and disruptions matter.

Where there is an animation, and where not: Live day, the plan, the rival game and the dispatcher's trips are movements, so they are played. Risk compares two routes and Results compares numbers; there a still picture is easier to read.

## How the page is built for its users
| Principle | What we did |
|---|---|
| Show what the system is doing | A wheel with the current step while something is computed; the news line and the log on the map |
| Everything in view | Map left, numbers, buttons, vans, timeline and log beside it; the text size follows the window width, so 100 % zoom fits a laptop |
| Words instead of codes | "25 (cold chain)" instead of "25(c)@(14, 22)"; a help text on every table column |
| Undo | "Back to our instance" next to the note that tells which value was changed |
| Avoid mistakes | A what-if value is always announced, so nobody takes it for our instance; impossible settings are explained |
| Same look everywhere | One set of icons and colours: a van has the same colour on every page |

## The files
- `src/project/fleet/day_sim.py`, class `Tape`: the recording. `steps` (every move with start and end time), `phases` (driving, loading, waiting ...), `plans` (planned cells) and `rival`. It is written only with `trace=True` and never read by the simulation, so it cannot change a result.
- `src/project/ui_map.py`: turns results into the data of the maps. No Streamlit inside, so `tests/test_ui_map.py` can compare the data with the simulation.
- `app/fleet_map.html`: the map with several vans. `app/city_map.html`: the OEL map with one van. The drawing functions (houses, roads, cars) exist only once, in the OEL page; `ui_map.painters()` copies them into the other page.
- `app/control_tower.py`: the pages and settings. Only the open page is computed. The sign and a loading note are drawn before the slow imports, so the page is never empty.
- `report/take_screenshots.py`: takes all pictures of the dashboard again for the README and the report.
- `.streamlit/config.toml`: the light and the dark colours, and no Deploy button.

## Settings
The main choices are on the page itself. The button **What if?** at the right holds the changes to our instance and shows only what the open page uses. Every change is written into the link of the page, for example
`?page=Risk&day=1&slot=7`. So a link opens exactly one view, which helps in a demo, and nothing is lost when the light / dark button loads the page again.

## Likely questions
0. **Why does the rival suddenly stop?** Its hunt budget (20 replies near a van) is used up. While it hunts, the van and the rival can never be on the same cell; both rules of the game forbid it.
1. **Is the animation a second simulation?** No. The browser gets positions and times and draws them. A test checks that every van cell, delivery, cost and interception on the map equals the simulator's result.
2. **Did the recording change your results?** No. Nine days (3 days x C0, C1, C2) gave identical results before and after it was added.
3. **Why do vans wait so often?** A parcel may not be delivered before its time window. The schedule keeps the slots, so a van that is early waits at the door.
4. **Why does a service car bring fuel?** Every slip burns extra fuel. If a van can no longer reach a station, it waits 250 time units for help; that time counts as cost.
5. **What happens with 2 parcels per van?** With one depot bay at most 3 + 11 = 14 trips fit into a day, so 28 parcels. 31 are waiting: no valid schedule can exist, and the page says so. With two bays min-conflicts finds one.
6. **Why is there no win against the rival in many games?** Compare both drivers in the table under the game. Over 120 games Alpha-Beta is not better than the simple follower; the Results page shows it.

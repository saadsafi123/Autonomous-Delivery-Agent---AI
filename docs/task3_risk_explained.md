# Task 3 explained: delivery risk with a Bayesian network

Regenerate: `python -m src.project.risk.experiments` (~50 s) -> tables and figures `T3_*`.

## The chain of ideas
simulator (hidden truth) -> 5,000 runs -> count the tables -> network -> P(delay | what we know) -> road cost c(1 + 1.43 P(delay)) -> safer routes

## Files
- `risk/world_sim.py`: the simulator. Causes push the chance of a jam and of a delay up through a logistic curve. **The probabilities are our assumptions**, not
  data from a real city. The network never reads them; it only sees simulated runs.
- `risk/network.py`: the structure (`PARENTS`) and `count_cpt`: count how often each state occurs for each parent combination, add 1 (Laplace), divide.
- `risk/exact.py`: gives our tables to pgmpy and asks for exact answers (variable elimination).
- `risk/rejection.py`: our own rejection sampling: draw complete samples, drop those that contradict the evidence, count the rest.
- `risk/risk_costs.py`: what the tower knows on a day, P(delay) per 7x7 zone and slot, and the cost multiplier.

## The network
Six nodes: weather, rush_hour, public_event, driver_fatigue -> congestion, delay (figure `T3_network`). Rush hour, an event and bad weather each cause congestion;
congestion, bad weather and a tired driver each cause a delay. An event delays a van only through the jam it causes, so it has no arrow to delay.
With 5,000 runs the counted tables are on average within about 0.02 of the hidden truth (`T3_cpt_error`).

## Answers (exact)
- Rainy rush hour: P(delay) = 0.41. An event with the weather unknown: 0.31. Storm + tired driver + jam: 0.88.
- **Explaining away**: seeing a jam raises P(event) from 0.19 to 0.35. Learning that it is also rush hour lowers it to 0.29: rush hour already explains the jam.

## Sampling against exact
100,000 samples bring the mean error to about 0.002-0.01; with 1,000 it is about 0.02-0.07. A hundred times more samples gives roughly ten times less error (1/sqrt(n)).
What counts is the *accepted* samples: Q5 has rare evidence (1.1 % accepted), so 1,000 samples leave only 11 usable ones and the largest error.

## Risk-aware routes
Traffic is local: every 7x7 zone has its own events, jams and sensor. A sensor works 70 % of the time; otherwise the network infers the jam from weather, rush hour and
events. Our first version gave one risk per district (a quarter of the city). A van cannot avoid a quarter of the city, so almost no route changed; the task speaks of the cost of *a road*,
so we made risk local before running any comparison of configurations.
Over ten days, 4 to 21 of 31 depot-to-parcel drives change. Example (`T3_route_change`): day 1, parcel 5: the direct way (travel 94) crosses a zone with P(delay) = 0.77; the risk-aware
route travels 101 and its risk-weighted cost falls from 170 to 137.

## Five likely viva questions
1. **How did you get the tables?** By counting 5,000 simulated runs with +1 smoothing; without it a combination never seen would give 0/0.
2. **What is explaining away?** Two independent causes of one effect become dependent once the effect is seen: confirming one makes the other less likely (0.35 -> 0.29).
3. **Why is rejection sampling poor for rare evidence?** It throws away every sample that contradicts the evidence, so few remain and the error is large.
4. **What if a sensor is broken?** We leave congestion out of the evidence, and the network sums over both possibilities.
5. **Is A* still optimal with risk costs?** Yes. Multipliers are at least 1, so our heuristic, built on plain costs, never overestimates.

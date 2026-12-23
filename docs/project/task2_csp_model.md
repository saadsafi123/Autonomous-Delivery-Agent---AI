# Task 2: formal CSP model of the fleet schedule (frozen before any solving)

Decisions D-1 to D-6 in `progress/DECISIONS.md`. Instance values: fleet F = 3, capacity Q = 4, horizon H = 12 slots,
window width 3, B = 1 depot bay, slot length L = 495 cost units (D-1).

## Time, travel and fuel
- **Time** is measured in cost units. Driving into a cell takes its terrain cost (road 5, grass 7, mud 8, ford 9),
  which is also the fuel it burns (the OEL fuel model). Slot s covers the time interval [s·L, (s+1)·L].
- A **drive** from a to b is `api.leg(a, b, fuel, model)`: the cheapest path if the tank allows, otherwise through charging stations,
  arriving with at least the reserve needed to reach a station. Its duration is the terrain cost of every cell driven (`leg.burn`).
  While a fragile parcel is on board, the leg is planned with the fragile surcharge (OEL twist 3), so it avoids mud and ford where that pays off.
  This can make the drive longer in time.
- **Trips.** A vehicle's day is a sequence of trips. A trip leaves the depot with a full tank and at most Q parcels, delivers them,
  and returns to the depot.

## Variables and domains
For every parcel p: **X_p = (v, s)**, the vehicle that delivers it and the slot of delivery.
Initial domain: every vehicle × slot pair, cut down by the unary constraints (a) and (b):
`D_p = { (v, s) : s ∈ [first_p, last_p] and class_p ∈ capabilities(v) }`. Sizes: 9 for standard/fragile parcels, 3 for cold chain (only V0).

## Derived structure (from a complete or partial assignment)
- `S_v` = the slots in which vehicle v delivers something. A **run** of v is a maximal block of consecutive slots [a, b] ⊆ S_v,
  and each run is **one trip**.
- The first run of the day leaves at time 0, because the vans are loaded overnight. Every later run [a, b] needs a **bay slot a − 1**: the van is
  back at the depot during slot a − 1, reloads and recharges there (using the depot), and leaves at time a·L.
  Runs of one vehicle are therefore always separated by at least one empty slot.
- **Trip schedule**: parcels in slot order. Within a slot, the order with the earliest return (ties: lowest cost) among all permutations
  (≤ 4! because a trip holds ≤ 4 parcels). Delivery of p happens at max(arrival, s_p·L), because the van waits for its slot, and must be ≤ (s_p+1)·L.
  The return must be at the depot by a'·L, where a' is the start of v's next run, or by H·L if it is the day's last trip.

## Constraints

| | Rule | Formula | Type | Decidable on a partial assignment when |
|---|---|---|---|---|
| (a) | delivered inside its time window | first_p ≤ s_p ≤ last_p | unary | always (domain filter) |
| (b) | special parcels only on capable vehicles | class_p ∈ caps(v_p) (cold chain → V0 only; fragile → all) | unary | always (domain filter) |
| (c) | a vehicle never carries more than its capacity | every run of every vehicle holds ≤ Q parcels | global per vehicle | always: adding parcels can only grow a run (a merge makes it bigger), so a violation can never disappear |
| (d) | enough time to drive from one parcel to the next (OEL cost function) | the trip schedule above meets every slot deadline and the return deadline | global per run | the trip is **final**: it is full, or no unassigned parcel can still take one of its slots or the slot just before/after it. Later assignments can then only make it leave later or give it an earlier return deadline, so a violation stays |
| (e) | only B vehicles use the depot in the same slot | for every slot t: #{(v, run) : run is not v's first and starts at t+1} ≤ B | global | a bay use is **certain** once an earlier run of v exists and slot a−1 can no longer be filled (or the trip is full). The prune counts certain uses only |
| (f) | twist rule (**fuel**, assigned twist) | every leg of every trip is drivable on the tank (refuel only at charging stations, reserve kept); trips leave full | global per run | as (d) (same trip simulation) |

**Correction made during Stage 2.** The first version called a trip decided as soon as its two neighbouring slots were closed, assuming an extra
stop can only make a trip longer. Measured on 23,570 random trips, that is false in 720 cases: refuelling is a greedy policy, so an extra stop can
bring the van home *earlier*. The rule above waits until the parcels of the trip are fixed, which makes every prune sound.

Every solution goes through `csp/checker.py`: `check` lists every violation by rule letter (it shares the trip model with the solvers), and
`replay` is the independent audit that drives the schedule cell by cell on the raw map with its own clock, tank, load and bay count.

## Counting bound (why the stress instance cannot be fully scheduled)
With B = 1, bay slots are 0 … H−2 (a bay slot t serves a run starting at t+1 ≤ H−1), so a day has at most F + (H−1) = 3 + 11 = **14 trips**,
and at most 14 · Q = **56 parcels**. The daily instance (31) can fit. The stress instance (149) cannot: at least 149 − 56 = **93 parcels must
wait for another day** under any schedule. Even the loosest reading of capacity (4 per vehicle per slot, ignoring the bay) gives 3·12·4 = 144 < 149.

So the stress instance is solved as a **max-CSP**: min-conflicts may give a parcel the value ⊥ ("deferred to tomorrow"). The objective is
10 · (violated hard constraints) + (deferred parcels). A schedule with 0 hard violations is valid, and we report how many parcels it serves, next to the bound of 56.
Backtracking (which has no ⊥) is also run on the stress instance with the same caps. We expect it to hit the cap, and we report that as measured.

## Solvers (from scratch)
- **Backtracking** with **MRV** (smallest current domain; ties: degree = unassigned parcels whose domains share a (vehicle, slot ± 1);
  then parcel id), **forward checking** (after each assignment, every value of every unassigned parcel is tested against the partial
  assignment with the decidable checks above and removed if inconsistent; an empty domain means backtrack now). Optional **LCV** (try values that
  remove the fewest values from other domains first) is an ablation row only. Counters: assignments tried, backtracks, values pruned, time. Caps on assignments and seconds.
- Ablation: plain backtracking (static order, consistency check only) → + MRV (legal values computed on the fly) → + forward checking → + LCV.
- **Min-conflicts**: seeded random complete start inside the unary domains. Repeat: pick a random conflicted parcel, give it the value with the
  fewest conflicts (random tie-break; with probability 0.1 a random value, to leave plateaus). Stop at 0 conflicts (daily) or at the step
  cap (stress). Records the conflict curve.

# Our heuristic: design and admissibility proof

> From our OEL: our heuristic and its proof, reused in this project. Tables named `A_`, `B_`, `C_` and other documents of the OEL are on the branch `main` (folder `oel/`).

Group: Saad Safi (466810) | Muhammad Aitazaz Ahsan (457366) | Ehtisham Ahmed (486682) | Hina Mehboob (465967)

Code: `src/heuristics.py` (`OwnHeuristic`). Checks: `src/search/state_graph.py`, `tests/oel_core/test_heuristics.py`. Numbers: `report/tables/B_heuristic_comparison.md`.

## 1. What it is, in one picture
A search state is `(position, delivered set, fuel)`. Let U be the stops not yet delivered and D the depot (start cell).

**(a) Distance table.** `d(x -> t)` is the cheapest cost to get from any cell `x` to a target `t` (every stop, the depot, every charging station), measured with the **terrain cost of each entered cell** on the **one-way-aware** graph. We compute it with our own Dijkstra, run backwards from each target (so one run gives `d(x -> t)` for every `x`). It ignores fuel and the fragile surcharge. It is built once (about 0.11 s on our instance) and reused by every state and every replan.

**(b) Nearest leg** `N = min over u in U of d(pos -> u)`.

**(c) Tour term** `M = MST(U)`: the weight of a minimum spanning tree over the undelivered stops, where the edge between two stops is `min(d(u -> v), d(v -> u))` (the cheaper direction, because the tree has no direction).

**Main bound** `h = max( N + M ,  F )` where **F = max over u in U of d(pos -> u)** is the farthest leg.

**(d) Refuel term (optional, off in the main variant).** If the fuel left is less than `N` (no stop can be reached before refuelling), replace `N` by `N' = min over stations s of [ d(pos -> s) + min over u in U of d(s -> u) ]`.

**Return to depot (flag).** The depot joins the tree and the farthest leg: `M = MST(U + {D})`, `F` also includes `d(pos -> D)`. When U is empty, `h = d(pos -> D)` (exact). Without the flag, U empty gives `h = 0`.

Why it is not the textbook heuristic: the textbook choice is Manhattan or Euclidean distance. Ours uses true terrain-weighted, one-way-aware distances and a spanning-tree bound over the remaining stops, so it knows about mud, ford and one-way detours and about the order problem with several stops.

## 2. Why it is admissible (plain language)
*Admissible* = never larger than the true cheapest cost still to pay.

**Step 0: ignoring things only lowers the cost.** A real plan is a walk in the one-way graph. Its true cost is the sum of step costs, and each step costs at least the terrain cost of the cell entered (the fragile surcharge only adds). So the true cost of any walk is **at least** the terrain-cost length of that same walk, which is **at least** the shortest terrain-cost distance `d`.
- *Fuel* only forbids some walks. Removing a restriction can only make the cheapest walk cheaper or equal, so a bound computed without it is still a lower bound.
- *Fragile surcharge* only adds cost, so leaving it out lowers every step.
- *One-way streets* are **already inside** `d`, because `d` is computed on the directed graph. They are not relaxed.
- *Symmetrising* (taking `min(d(u -> v), d(v -> u))`) replaces a distance by a smaller or equal one.

**Step 1: nearest leg.** Whatever the agent does next, it must deliver some stop first, call it `u0`. Reaching `u0` costs at least `d(pos -> u0)`, which is at least `min over u of d(pos -> u) = N`.

**Step 2: tour term.** After `u0` the agent still has to deliver the other stops. The order in which it first reaches the stops is `u0, u1, ..., uk`. Going from one to the next costs at least `d(ui -> ui+1)`, which is at least the symmetrised weight of that pair. Those pairs form a path that touches every stop of U, and a path is a spanning tree, so its weight is at least the **minimum** spanning tree weight `M`. No triangle inequality is needed for this step.

**Step 3: add them.** The cost of the part before `u0` and the cost of the part after it are separate pieces of the same plan, so `true cost >= N + M`.

**Step 4: farthest leg.** Every stop must be reached, so the farthest one costs at least `d(pos -> u)` for that `u`. So `true cost >= F`.

**Step 5: the max of lower bounds is a lower bound.** If `X <= true` and `Y <= true` then `max(X, Y) <= true`. So `h = max(N + M, F)` is admissible.

**Return to depot.** The plan ends at D. The walk `pos -> u0 -> ... -> uk -> D` touches every stop and D, so Step 2 holds with D added to the tree (and `N` stays over U only). `F` may include D for the same reason. When U is empty the remaining job is exactly to get home, so `d(pos -> D)` is exact.

**Refuel term.** Fuel burned equals terrain cost. If `fuel < N`, then any walk from `pos` to any undelivered stop burns more than the tank holds, so the agent **must enter a charging station before delivering anything** (entering one is the only way to refuel; the depot counts as a station). That station is some `s`, and the part before `u0` costs at least `d(pos -> s) + d(s -> u0)` which is at least `d(pos -> s) + min_u d(s -> u)`. Taking the minimum over all stations gives `N'`, which is a valid lower bound on the part before `u0`. Step 3 then goes through with `N'` in place of `N`. (If the agent already stands on a station, the term `s = pos` is allowed and gives back `N`: still valid, only weaker.) `N' >= N` because of the triangle inequality of shortest distances, so the term never makes `h` smaller.

## 3. Consistency (the second property A* likes)
*Consistent* = `h(s) <= cost(s, s') + h(s')` for every move `s -> s'`. Consistent implies admissible and means A* never needs to re-open a state.

Sketch for the main bound (nearest + MST + farthest, with or without the refuel term):
- **A move that delivers nothing** changes `N` by at most the step cost (triangle inequality: `d(pos -> u) <= step + d(pos' -> u)`), keeps `M` the same, and does the same for `F`. The refuel term can only turn on when the fuel is short and can only turn off by entering a station, and in that case `d(pos -> s) <= step`, so it never breaks the inequality.
- **A move that delivers stop u** (so U shrinks): `M(U) <= M(U - u) + min_v d(u -> v)` (connect u to the tree by its cheapest edge, and the symmetrised weight is at most `d(u -> v)`). The new nearest leg from u is exactly that `min_v d(u -> v)`, and the step cost is at least `d(pos -> u)`. So `N + M` does not drop by more than the step cost. (If the refuel term were on at `pos`, the tank covered this step, so it was off: a move that delivers needs fuel at least the step.)
- The **max** of consistent functions is consistent.

**Important limit (found by testing, not assumed):** the nearest-leg term is what makes the delivering move work. **MST without the nearest leg is admissible but not consistent.** On our instance `MST + farthest` has 365 inconsistent edges (largest violation 39) and `MST` alone has 1,257 (largest 125). For A* this means a state can be reached first by a path that is not the cheapest, so A* may have to **re-open** it. Our A* does re-open (it keeps the best g per state), so it still returned the optimum 418 for these variants; they just expand more nodes and give up the guarantee that every state is expanded once. The main variant does not have this problem.

## 4. What we do not claim
- **Not tight.** At the start `h = 304` while the true optimum is `418` (73%); over all states the average `h / h*` is 0.77.
- `h*` is infinite for 8,259 reachable states (a state can be not pruned by the cheap stranded test and still be unable to finish). Admissibility is trivially true there.
- The bound is for the **deterministic** planning model. See `part_b_heuristic_explained.md` for what slips do to it.

## 5. Evidence
| Check | Result |
|---|---|
| Every reachable state (239,919), exact cost-to-go by backward Dijkstra | 0 admissibility violations (own main, own + refuel, both baselines) |
| Every edge (576,055) | 0 consistency violations (own main, own + refuel, both baselines) |
| 200+ sampled states over 6 or more delivered sets, 30+ fuel levels, near stations, low fuel, re-solved with a **forward UCS** | all agree with the table, `h <= exact` |
| Return to depot, with and without fuel stations | 0 violations |
| 10 random small instances with one-way, fragile cargo and fuel, 7 variants each, return flag on half | 0 admissibility violations; 0 consistency violations for every variant that contains the nearest leg |
| Start value vs optimum | 304 <= 418 |

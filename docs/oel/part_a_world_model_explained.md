# Part A explained: the world model, the benchmark, PEAS and the environment

Group: Saad Safi (466810) | Muhammad Aitazaz Ahsan (457366) | Ehtisham Ahmed (486682) | Hina Mehboob (465967)

## 1. What we built

| File | Purpose |
|---|---|
| `src/world.py` | Loads the grid, builds the cost map twice (vectorised and plain loops), benchmarks both |
| `docs/oel/part_a_peas.md` | PEAS description of our agent for instance b4af44b6 |
| `docs/oel/part_a_environment_and_agent_type.md` | Environment classification (each answer tied to a twist/slip/rival), agent type, reflex failure examples |
| `tests/test_world.py`, `tests/test_part_a_claims.py` | 22 new tests (44 in total, all passing) |
| `report/tables/A_world_benchmark.{csv,md}`, `report/figures/A_world_benchmark.png` | Benchmark table and plot, all with the group stamp (`python -m src.world` regenerates them) |

## 2. `src/world.py`, function by function

- `load_grid()`: calls `config.load_instance()`, which regenerates the grid from the CMS IDs. No numbers are copied by hand.
- `cost_table()`: a 4-element array `[5, 7, 8, 9]`; position = terrain code (0 road, 1 grass, 2 mud, 3 ford).
- `cost_map_vec(grid)`: the vectorised version. `table[grid]` looks up the cost of every cell in one step (NumPy "fancy indexing"), and `np.where(free, ..., inf)` marks blocked cells impassable. Subtle point: blocked cells have code -1, and `table[-1]` would silently return the LAST entry (ford = 9). So we first replace -1 by 0 just for the lookup and let `np.where` overwrite those cells with `inf`. A test checks this. No `for`, `while` or comprehension appears in the function (a test inspects the source with `ast`).
- `cost_map_loop(grid)`: same result with a double `for` loop over rows and columns. A test asserts both arrays are exactly equal (real grid, five synthetic sizes, a rectangle and an all-blocked grid).
- `synthetic_grid(n)`: an n x n grid with the same terrain mix and 25.6% blocking, seeded from the CMS IDs, used only for the benchmark.
- `_time_per_call`: runs a function many times per sample so tiny durations are measurable, takes 15 samples (5 for the slowest loops) and returns median, min, max and quartiles.
- `run_benchmark` / `save_benchmark`: checks both versions agree, times them, and writes the CSV, Markdown table and PNG, each with the stamp.

Why `inf` for blocked cells: it is a natural "cannot pass" value (any path through it costs infinity), it stays a float array so the vectorised and loop results compare exactly, and it can never be mistaken for a real cost.

## 3. Benchmark result (one run; the saved table is the reference)

| grid | cells | loop ms | vectorised ms | speed-up (median) |
|---|---|---|---|---|
| 34x34 (real) | 1,156 | 0.429 | 0.036 | **12x** (range 8 to 32) |
| 64x64 | 4,096 | 1.89 | 0.064 | 30x |
| 128x128 | 16,384 | 6.18 | 0.220 | 28x |
| 256x256 | 65,536 | 22.1 | 1.38 | 16x |
| 512x512 | 262,144 | 94.7 | 4.50 | 21x |
| 1024x1024 | 1,048,576 | 360 | 20.3 | 18x |

How to read it honestly: the speed-up is large (12x to 30x) but **not a steady upward trend**. On the real small grid, fixed per-call NumPy overhead is a big share of the 0.036 ms, so the gain is lowest (12x). It peaks around 4k to 16k cells, then settles at roughly 16x to 21x for big grids, where NumPy has to allocate and fill large temporary arrays (the `np.where` and the lookup each create one) and memory bandwidth starts to matter. Numbers move a little between runs, so we quote the median and the spread and never a single timing.

## 4. Decisions
- Cost = cost of **entering** a cell (matches `TwistStack.terrain_cost` from Part A; a test checks they agree).
- Environment answers are tied to specific twists (see `docs/oel/part_a_environment_and_agent_type.md`) and the concrete examples used there (the (32,13) to (32,14) edge: 5 vs 80 in plain terrain cost; the nearest-first fuel failure: 128 then 130 with 32 left) are asserted in `tests/test_part_a_claims.py`, so the documents cannot drift from the code.
- Agent type: utility-based, containing a goal-based planner.
- The third-twist sections in the PEAS and environment documents were placeholders here; they were filled in later (fragile cargo, see the addendum in `part_a_twists_explained.md`). The third twist is now on by default and the numbers were regenerated; examples about one-way streets and fuel burn (5 vs 80, 128 then 130) are in plain terrain cost, which is the fuel burn and does not depend on that twist.
- Rival behaviour (what exactly the blocker does and the win rule) is only sketched in the PEAS and is fixed in Part C.

## 5. Five likely viva questions

1. **Why does `table[-1]` break the vectorised cost map and how did you avoid it?**
   NumPy treats -1 as "last element", so a blocked cell (code -1) would silently get cost 9 (ford) instead of being impassable, with no error. We replace blocked codes by 0 only for the lookup and then use `np.where(free, cost, inf)` to overwrite them. A test checks every blocked cell is `inf`.

2. **Why is the speed-up only 12x on our grid, and why isn't it growing with size?**
   On 1,156 cells the vectorised call takes 0.036 ms and NumPy's per-call overhead is a large share of that. For big grids both versions scale roughly linearly in the number of cells, and the vectorised one starts to be limited by memory traffic from its temporary arrays, so the ratio flattens at about 16x to 21x. The big gain over loops comes from running the per-cell work in compiled C instead of the Python interpreter.

3. **How do you know the two versions give identical results?**
   `np.array_equal` on the full arrays in the tests, for the real grid, five synthetic sizes, a rectangular grid and an all-blocked grid; the benchmark also asserts equality before timing each size, so a faster-but-wrong version cannot be benchmarked.

4. **Why utility-based and not just goal-based? And why does a reflex agent fail?**
   Many plans reach the goal at very different costs (418 for the best full-twist plan vs 407 without fuel rules; 359 and 323 with fragile cargo off; different fuel slack, different exposure to the blocker), so we need a numeric measure to rank them: that is utility. A reflex agent keeps no state: at (32,13) it sees a cost-5 neighbour that is forbidden (the legal route costs 80), and "nearest stop first" burns 128 of 160 fuel and then faces a 130-cost leg with 32 left.

5. **Is your environment deterministic? Is it static?**
   It is stochastic: a move slips with probability 0.20, and a slipped move still burns fuel. The blocker adds strategic (not random) uncertainty. It is static *while the agent thinks* (turn-based), but the blocker and the slips change the world between turns, so we call it semi-dynamic and replan. It is fully observable because neither assigned twist hides information (fog was not assigned).

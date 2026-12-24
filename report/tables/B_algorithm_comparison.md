**Saad Safi (466810) | Muhammad Aitazaz Ahsan (457366) | Ehtisham Ahmed (486682) | Hina Mehboob (465967)**

Instance b4af44b6. One cap for every algorithm: 300,000 node expansions or 60 s. Simple heuristic for A*/Greedy: 5 x Manhattan distance to the farthest undelivered stop (= baseline 2; our own heuristic is in the table B_heuristic_comparison). Peak memory = tracemalloc peak of a second identical run.

### FULL: 3 stops, 3 twists + fuel

| algorithm | status | cost | gap vs UCS | moves | expanded | generated | time (s) | peak mem (KB) | peak stored | note |
|---|---|---|---|---|---|---|---|---|---|---|
| BFS | solved | 437 | +4.5% | 54 | 53,849 | 130,041 | 2.41 | 10,245 | 56,790 |  |
| DLS | did not finish (cap) | - | - | - | 300,000 | 585,637 | 18.50 | 15 | 133 | depth limit 54; did not finish within cap (300,000 nodes / 60 s) |
| IDS | did not finish (cap) | - | - | - | 300,000 | 809,465 | 16.69 | 4 | 40 | did not finish within cap (300,000 nodes / 60 s); stopped while searching depth 14 (a solution needs 54 moves) |
| UCS | solved | 418 | +0.0% | 54 | 49,335 | 119,940 | 2.44 | 11,560 | 52,688 |  |
| Greedy | solved | 456 | +9.1% | 56 | 9,919 | 23,762 | 0.50 | 2,857 | 12,326 |  |
| A* | solved | 418 | +0.0% | 54 | 25,010 | 59,943 | 1.54 | 5,672 | 27,140 |  |

### REDUCED: 1 stop, start 10 moves away, no fuel rule

| algorithm | status | cost | gap vs UCS | moves | expanded | generated | time (s) | peak mem (KB) | peak stored | note |
|---|---|---|---|---|---|---|---|---|---|---|
| BFS | solved | 95 | +15.9% | 10 | 44 | 103 | 0.00 | 7 | 58 |  |
| DLS | solved | 95 | +15.9% | 10 | 13 | 35 | 0.00 | 3 | 23 | depth limit 10 |
| IDS | solved | 95 | +15.9% | 10 | 243 | 607 | 0.01 | 3 | 23 | found at depth 10, 11 iterations |
| UCS | solved | 82 | +0.0% | 10 | 46 | 111 | 0.00 | 6 | 61 |  |
| Greedy | solved | 95 | +15.9% | 10 | 12 | 34 | 0.00 | 5 | 23 |  |
| A* | solved | 82 | +0.0% | 10 | 19 | 50 | 0.00 | 3 | 26 |  |

### Scaling on reduced problems (1 stop, fuel rule off)

| moves to stop | algorithm | status | cost | moves | expanded | time (s) | peak mem (KB) | peak stored |
|---|---|---|---|---|---|---|---|---|
| 4 | IDS | solved | 35 | 4 | 13 | 0.001 | 2 | 10 |
| 4 | BFS | solved | 35 | 4 | 6 | 0.000 | 3 | 11 |
| 4 | UCS | solved | 33 | 4 | 10 | 0.000 | 3 | 18 |
| 4 | A* | solved | 33 | 4 | 5 | 0.000 | 2 | 13 |
| 6 | IDS | solved | 47 | 6 | 96 | 0.003 | 2 | 14 |
| 6 | BFS | solved | 47 | 6 | 29 | 0.001 | 5 | 37 |
| 6 | UCS | solved | 47 | 6 | 35 | 0.001 | 4 | 42 |
| 6 | A* | solved | 47 | 6 | 12 | 0.000 | 3 | 22 |
| 8 | IDS | solved | 83 | 8 | 133 | 0.004 | 3 | 14 |
| 8 | BFS | solved | 83 | 8 | 24 | 0.001 | 5 | 29 |
| 8 | UCS | solved | 83 | 8 | 35 | 0.001 | 6 | 43 |
| 8 | A* | solved | 83 | 8 | 21 | 0.001 | 3 | 27 |
| 10 | IDS | solved | 95 | 10 | 243 | 0.008 | 3 | 23 |
| 10 | BFS | solved | 95 | 10 | 44 | 0.001 | 7 | 58 |
| 10 | UCS | solved | 82 | 10 | 46 | 0.001 | 6 | 61 |
| 10 | A* | solved | 82 | 10 | 19 | 0.001 | 3 | 26 |
| 12 | IDS | solved | 123 | 12 | 2,220 | 0.073 | 4 | 28 |
| 12 | BFS | solved | 123 | 12 | 52 | 0.001 | 6 | 63 |
| 12 | UCS | solved | 103 | 12 | 59 | 0.002 | 7 | 74 |
| 12 | A* | solved | 103 | 12 | 33 | 0.001 | 4 | 42 |
| 14 | IDS | solved | 150 | 14 | 2,368 | 0.075 | 4 | 30 |
| 14 | BFS | solved | 150 | 14 | 110 | 0.003 | 15 | 130 |
| 14 | UCS | solved | 126 | 14 | 147 | 0.005 | 22 | 182 |
| 14 | A* | solved | 126 | 14 | 34 | 0.001 | 6 | 47 |
| 16 | IDS | solved | 164 | 16 | 5,385 | 0.169 | 6 | 33 |
| 16 | BFS | solved | 164 | 16 | 151 | 0.004 | 17 | 173 |
| 16 | UCS | solved | 140 | 16 | 188 | 0.006 | 21 | 218 |
| 16 | A* | solved | 140 | 16 | 48 | 0.002 | 7 | 66 |
| 18 | IDS | solved | 196 | 18 | 70,708 | 2.432 | 6 | 41 |
| 18 | BFS | solved | 196 | 18 | 287 | 0.008 | 53 | 322 |
| 18 | UCS | solved | 172 | 18 | 340 | 0.011 | 38 | 365 |
| 18 | A* | solved | 172 | 18 | 109 | 0.004 | 11 | 132 |
| 20 | IDS | solved | 188 | 20 | 40,402 | 1.357 | 6 | 40 |
| 20 | BFS | solved | 188 | 20 | 203 | 0.006 | 20 | 228 |
| 20 | UCS | solved | 164 | 20 | 214 | 0.007 | 21 | 246 |
| 20 | A* | solved | 164 | 20 | 54 | 0.002 | 7 | 67 |

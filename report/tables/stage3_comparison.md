**Saad Safi (466810) | Muhammad Aitazaz Ahsan (457366) | Ehtisham Ahmed (486682) | Hina Mehboob (465967)**

Instance b4af44b6, all three twists on, fuel on, true optimum 418.

## 1. Exhaustive admissibility and consistency (every reachable state, every edge)

| heuristic | states | edges | admissibility_violations | consistency_violations | max_consistency_violation | h_start | hstar_start | mean_h_over_hstar |
|---|---|---|---|---|---|---|---|---|
| own (nearest+MST+farthest) | 239,919 | 576,055 | 0 | 0 | 0.00 | 304 | 418 | 0.769 |
| own + refuel term | 239,919 | 576,055 | 0 | 0 | 0.00 | 304 | 418 | 0.804 |
| baseline 1: 5 x Manhattan to nearest stop | 239,919 | 576,055 | 0 | 0 | 0.00 | 50 | 418 | 0.319 |
| baseline 2: 5 x Manhattan to farthest stop | 239,919 | 576,055 | 0 | 0 | 0.00 | 120 | 418 | 0.396 |


States from which no delivery can be completed (not pruned by the stranded test): 8,259; they have h* = infinity and are skipped in the admissibility count. Cross-check: 24 sampled states re-solved with a forward UCS, 0 disagreements with the backward table.

## 2. A* with each heuristic

| heuristic | precompute_s | h_at_start | status | cost | moves | expanded | generated | search_s | peak_mem_kb | peak_stored |
|---|---|---|---|---|---|---|---|---|---|---|
| UCS (h = 0) | 0.000 | 0 | solved | 418 | 54 | 49,335 | 119,940 | 5.25 | 11,559 | 52,688 |
| baseline 1: 5 x Manhattan, nearest stop | 0.000 | 50 | solved | 418 | 54 | 32,918 | 80,030 | 3.50 | 7,440 | 36,033 |
| baseline 2: 5 x Manhattan, farthest stop | 0.000 | 120 | solved | 418 | 54 | 25,010 | 59,943 | 2.03 | 5,672 | 27,140 |
| own: nearest + MST + farthest | 0.114 | 304 | solved | 418 | 54 | 4,355 | 11,098 | 0.51 | 1,289 | 5,962 |
| own + refuel term | 0.108 | 304 | solved | 418 | 54 | 3,064 | 7,785 | 0.28 | 823 | 4,475 |


Preview of the Stage 7 ablation (same A*, components switched off):

| variant | h_at_start | cost | expanded | search_s |
|---|---|---|---|---|
| nearest + MST + farthest (main) | 304 | 418 | 4,355 | 0.41 |
| without farthest | 304 | 418 | 4,355 | 0.33 |
| without MST | 223 | 418 | 14,074 | 1.15 |
| without nearest | 223 | 418 | 11,284 | 1.08 |
| nearest only | 128 | 418 | 26,659 | 2.44 |
| MST only | 176 | 418 | 17,062 | 1.16 |
| farthest only | 223 | 418 | 14,074 | 1.20 |
| main + refuel | 304 | 418 | 3,064 | 0.93 |


## 3. Weighted A* (f = g + w h) on real seeded scenarios

| scenario | weight | optimal_cost | cost | gap_pct | optimal_expanded | expanded | nodes_saved_pct |
|---|---|---|---|---|---|---|---|
| fragile stop (27, 23), x2 | 1.5 | 413 | 462 | +11.9 | 3,852 | 1,321 | 66 |
| fragile stop (27, 23), x2 | 2 | 413 | 462 | +11.9 | 3,852 | 1,146 | 70 |
| fragile stop (27, 23), x2 | 3 | 413 | 462 | +11.9 | 3,852 | 923 | 76 |
| fragile stop (27, 23), x2 | 5 | 413 | 462 | +11.9 | 3,852 | 600 | 84 |
| fragile stop (27, 23), x3 | 1.5 | 446 | 446 | +0.0 | 5,424 | 2,302 | 58 |
| fragile stop (27, 23), x3 | 2 | 446 | 565 | +26.7 | 5,424 | 1,316 | 76 |
| fragile stop (27, 23), x3 | 3 | 446 | 565 | +26.7 | 5,424 | 895 | 83 |
| fragile stop (27, 23), x3 | 5 | 446 | 565 | +26.7 | 5,424 | 744 | 86 |
| fragile stop (27, 23), x5 | 1.5 | 512 | 512 | +0.0 | 7,622 | 4,324 | 43 |
| fragile stop (27, 23), x5 | 2 | 512 | 512 | +0.0 | 7,622 | 2,327 | 69 |
| fragile stop (27, 23), x5 | 3 | 512 | 512 | +0.0 | 7,622 | 1,094 | 86 |
| fragile stop (27, 23), x5 | 5 | 512 | 771 | +50.6 | 7,622 | 867 | 89 |
| fragile stop (14, 24), x2 | 1.5 | 393 | 393 | +0.0 | 2,475 | 1,320 | 47 |
| fragile stop (14, 24), x2 | 2 | 393 | 393 | +0.0 | 2,475 | 1,146 | 54 |
| fragile stop (14, 24), x2 | 3 | 393 | 393 | +0.0 | 2,475 | 923 | 63 |
| fragile stop (14, 24), x2 | 5 | 393 | 393 | +0.0 | 2,475 | 600 | 76 |
| fragile stop (14, 24), x3 | 1.5 | 427 | 427 | +0.0 | 3,824 | 1,811 | 53 |
| fragile stop (14, 24), x3 | 2 | 427 | 427 | +0.0 | 3,824 | 1,312 | 66 |
| fragile stop (14, 24), x3 | 3 | 427 | 427 | +0.0 | 3,824 | 895 | 77 |
| fragile stop (14, 24), x3 | 5 | 427 | 427 | +0.0 | 3,824 | 744 | 81 |
| fragile stop (14, 24), x5 | 1.5 | 495 | 495 | +0.0 | 6,616 | 3,586 | 46 |
| fragile stop (14, 24), x5 | 2 | 495 | 495 | +0.0 | 6,616 | 2,084 | 69 |
| fragile stop (14, 24), x5 | 3 | 495 | 648 | +30.9 | 6,616 | 1,094 | 83 |
| fragile stop (14, 24), x5 | 5 | 495 | 495 | +0.0 | 6,616 | 867 | 87 |
| fragile stop (21, 24), x2 (default) | 1.5 | 418 | 418 | +0.0 | 4,355 | 1,321 | 70 |
| fragile stop (21, 24), x2 (default) | 2 | 418 | 418 | +0.0 | 4,355 | 1,146 | 74 |
| fragile stop (21, 24), x2 (default) | 3 | 418 | 418 | +0.0 | 4,355 | 923 | 79 |
| fragile stop (21, 24), x2 (default) | 5 | 418 | 418 | +0.0 | 4,355 | 600 | 86 |
| fragile stop (21, 24), x3 | 1.5 | 477 | 477 | +0.0 | 8,866 | 2,107 | 76 |
| fragile stop (21, 24), x3 | 2 | 477 | 477 | +0.0 | 8,866 | 1,313 | 85 |
| fragile stop (21, 24), x3 | 3 | 477 | 477 | +0.0 | 8,866 | 895 | 90 |
| fragile stop (21, 24), x3 | 5 | 477 | 477 | +0.0 | 8,866 | 744 | 92 |
| fragile stop (21, 24), x5 | 1.5 | 595 | 595 | +0.0 | 12,458 | 8,604 | 31 |
| fragile stop (21, 24), x5 | 2 | 595 | 595 | +0.0 | 12,458 | 2,820 | 77 |
| fragile stop (21, 24), x5 | 3 | 595 | 748 | +25.7 | 12,458 | 1,100 | 91 |
| fragile stop (21, 24), x5 | 5 | 595 | 595 | +0.0 | 12,458 | 867 | 93 |
| fuel capacity 120 | 1.5 | 460 | 460 | +0.0 | 5,318 | 1,043 | 80 |
| fuel capacity 120 | 2 | 460 | 460 | +0.0 | 5,318 | 324 | 94 |
| fuel capacity 120 | 3 | 460 | 460 | +0.0 | 5,318 | 174 | 97 |
| fuel capacity 120 | 5 | 460 | 460 | +0.0 | 5,318 | 142 | 97 |
| fuel capacity 200 | 1.5 | 407 | 407 | +0.0 | 5,276 | 162 | 97 |
| fuel capacity 200 | 2 | 407 | 407 | +0.0 | 5,276 | 124 | 98 |
| fuel capacity 200 | 3 | 407 | 407 | +0.0 | 5,276 | 108 | 98 |
| fuel capacity 200 | 5 | 407 | 407 | +0.0 | 5,276 | 165 | 97 |
| random stops seed 0: ((30, 27), (6, 7), (16, 20)) | 1.5 | 647 | 647 | +0.0 | 12,287 | 3,905 | 68 |
| random stops seed 0: ((30, 27), (6, 7), (16, 20)) | 2 | 647 | 647 | +0.0 | 12,287 | 4,614 | 62 |
| random stops seed 0: ((30, 27), (6, 7), (16, 20)) | 3 | 647 | 658 | +1.7 | 12,287 | 5,769 | 53 |
| random stops seed 0: ((30, 27), (6, 7), (16, 20)) | 5 | 647 | 661 | +2.2 | 12,287 | 7,805 | 36 |
| random stops seed 1: ((22, 12), (9, 23), (17, 23)) | 1.5 | 546 | 546 | +0.0 | 14,936 | 8,370 | 44 |
| random stops seed 1: ((22, 12), (9, 23), (17, 23)) | 2 | 546 | 546 | +0.0 | 14,936 | 1,064 | 93 |
| random stops seed 1: ((22, 12), (9, 23), (17, 23)) | 3 | 546 | 546 | +0.0 | 14,936 | 336 | 98 |
| random stops seed 1: ((22, 12), (9, 23), (17, 23)) | 5 | 546 | 546 | +0.0 | 14,936 | 248 | 98 |
| random stops seed 2: ((32, 20), (10, 0), (5, 24)) | 1.5 | 1010 | 1010 | +0.0 | 13,309 | 4,935 | 63 |
| random stops seed 2: ((32, 20), (10, 0), (5, 24)) | 2 | 1010 | 1010 | +0.0 | 13,309 | 1,196 | 91 |
| random stops seed 2: ((32, 20), (10, 0), (5, 24)) | 3 | 1010 | 1010 | +0.0 | 13,309 | 553 | 96 |
| random stops seed 2: ((32, 20), (10, 0), (5, 24)) | 5 | 1010 | 1010 | +0.0 | 13,309 | 268 | 98 |
| random stops seed 3: ((21, 12), (32, 23), (24, 22)) | 1.5 | 391 | 391 | +0.0 | 9,464 | 4,313 | 54 |
| random stops seed 3: ((21, 12), (32, 23), (24, 22)) | 2 | 391 | 391 | +0.0 | 9,464 | 2,688 | 72 |
| random stops seed 3: ((21, 12), (32, 23), (24, 22)) | 3 | 391 | 391 | +0.0 | 9,464 | 1,389 | 85 |
| random stops seed 3: ((21, 12), (32, 23), (24, 22)) | 5 | 391 | 391 | +0.0 | 9,464 | 335 | 96 |
| random stops seed 4: ((32, 20), (2, 31), (26, 10)) | 1.5 | 882 | 882 | +0.0 | 37,561 | 23,682 | 37 |
| random stops seed 4: ((32, 20), (2, 31), (26, 10)) | 2 | 882 | 887 | +0.6 | 37,561 | 19,208 | 49 |
| random stops seed 4: ((32, 20), (2, 31), (26, 10)) | 3 | 882 | 887 | +0.6 | 37,561 | 19,255 | 49 |
| random stops seed 4: ((32, 20), (2, 31), (26, 10)) | 5 | 882 | 887 | +0.6 | 37,561 | 20,356 | 46 |
| random stops seed 5: ((7, 29), (2, 10), (30, 23)) | 1.5 | 818 | 818 | +0.0 | 17,874 | 3,451 | 81 |
| random stops seed 5: ((7, 29), (2, 10), (30, 23)) | 2 | 818 | 859 | +5.0 | 17,874 | 2,646 | 85 |
| random stops seed 5: ((7, 29), (2, 10), (30, 23)) | 3 | 818 | 897 | +9.7 | 17,874 | 2,615 | 85 |
| random stops seed 5: ((7, 29), (2, 10), (30, 23)) | 5 | 818 | 860 | +5.1 | 17,874 | 2,487 | 86 |


## 4. IDS vs A* under a memory budget of 4 x (depth + 1) stored nodes

`stored_needed` = most nodes the algorithm holds at once when unrestricted; `status_with_budget` is the result when the budget is enforced (memory_limit = would not fit).

| stops | depth | budget | algorithm | status_with_budget | stored_needed | cost | moves | expanded | time_s |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 4 | 20 | IDS | solved | 10 | 35 | 4 | 13 | 0.002 |
| 1 | 4 | 20 | A* (own h) | solved | 11 | 33 | 4 | 4 | 0.000 |
| 1 | 4 | 20 | A* (baseline 2) | solved | 13 | 33 | 4 | 5 | 0.000 |
| 1 | 4 | 20 | UCS | solved | 18 | 33 | 4 | 10 | 0.000 |
| 1 | 4 | 20 | BFS | solved | 11 | 35 | 4 | 6 | 0.000 |
| 1 | 8 | 36 | IDS | solved | 14 | 83 | 8 | 133 | 0.003 |
| 1 | 8 | 36 | A* (own h) | solved | 19 | 83 | 8 | 11 | 0.001 |
| 1 | 8 | 36 | A* (baseline 2) | solved | 27 | 83 | 8 | 21 | 0.001 |
| 1 | 8 | 36 | UCS | memory_limit | 43 | 83 | 8 | 35 | 0.001 |
| 1 | 8 | 36 | BFS | solved | 29 | 83 | 8 | 24 | 0.001 |
| 1 | 12 | 52 | IDS | solved | 28 | 123 | 12 | 2,220 | 0.115 |
| 1 | 12 | 52 | A* (own h) | solved | 31 | 103 | 12 | 17 | 0.001 |
| 1 | 12 | 52 | A* (baseline 2) | solved | 42 | 103 | 12 | 33 | 0.002 |
| 1 | 12 | 52 | UCS | memory_limit | 74 | 103 | 12 | 59 | 0.002 |
| 1 | 12 | 52 | BFS | memory_limit | 63 | 123 | 12 | 52 | 0.001 |
| 1 | 16 | 68 | IDS | solved | 33 | 164 | 16 | 5,385 | 0.244 |
| 1 | 16 | 68 | A* (own h) | solved | 38 | 140 | 16 | 25 | 0.001 |
| 1 | 16 | 68 | A* (baseline 2) | solved | 66 | 140 | 16 | 48 | 0.002 |
| 1 | 16 | 68 | UCS | memory_limit | 218 | 140 | 16 | 188 | 0.005 |
| 1 | 16 | 68 | BFS | memory_limit | 173 | 164 | 16 | 151 | 0.004 |
| 1 | 20 | 84 | IDS | solved | 40 | 188 | 20 | 40,402 | 1.438 |
| 1 | 20 | 84 | A* (own h) | solved | 48 | 164 | 20 | 33 | 0.001 |
| 1 | 20 | 84 | A* (baseline 2) | solved | 67 | 164 | 20 | 54 | 0.002 |
| 1 | 20 | 84 | UCS | memory_limit | 246 | 164 | 20 | 214 | 0.008 |
| 1 | 20 | 84 | BFS | memory_limit | 228 | 188 | 20 | 203 | 0.009 |
| 2 | 7 | 32 | IDS | solved | 18 | 50 | 7 | 104 | 0.003 |
| 2 | 7 | 32 | A* (own h) | solved | 19 | 48 | 7 | 7 | 0.000 |
| 2 | 7 | 32 | A* (baseline 2) | solved | 26 | 48 | 7 | 10 | 0.000 |
| 2 | 7 | 32 | UCS | memory_limit | 48 | 48 | 7 | 33 | 0.001 |
| 2 | 7 | 32 | BFS | memory_limit | 43 | 50 | 7 | 29 | 0.001 |
| 2 | 11 | 48 | IDS | solved | 22 | 105 | 11 | 385 | 0.013 |
| 2 | 11 | 48 | A* (own h) | solved | 27 | 105 | 11 | 14 | 0.001 |
| 2 | 11 | 48 | A* (baseline 2) | solved | 38 | 105 | 11 | 29 | 0.001 |
| 2 | 11 | 48 | UCS | memory_limit | 80 | 105 | 11 | 65 | 0.003 |
| 2 | 11 | 48 | BFS | memory_limit | 66 | 105 | 11 | 47 | 0.002 |
| 2 | 12 | 52 | IDS | solved | 29 | 103 | 12 | 2,674 | 0.117 |
| 2 | 12 | 52 | A* (own h) | solved | 30 | 103 | 12 | 16 | 0.001 |
| 2 | 12 | 52 | A* (baseline 2) | solved | 42 | 103 | 12 | 32 | 0.002 |
| 2 | 12 | 52 | UCS | memory_limit | 75 | 103 | 12 | 59 | 0.002 |
| 2 | 12 | 52 | BFS | memory_limit | 75 | 103 | 12 | 59 | 0.001 |
| 2 | 16 | 68 | IDS | solved | 33 | 153 | 16 | 5,408 | 0.156 |
| 2 | 16 | 68 | A* (own h) | solved | 41 | 140 | 16 | 25 | 0.001 |
| 2 | 16 | 68 | A* (baseline 2) | memory_limit | 72 | 140 | 16 | 50 | 0.002 |
| 2 | 16 | 68 | UCS | memory_limit | 230 | 140 | 16 | 194 | 0.005 |
| 2 | 16 | 68 | BFS | memory_limit | 185 | 153 | 16 | 156 | 0.004 |
| 2 | 20 | 84 | IDS | solved | 42 | 188 | 20 | 40,412 | 1.300 |
| 2 | 20 | 84 | A* (own h) | solved | 62 | 175 | 20 | 42 | 0.002 |
| 2 | 20 | 84 | A* (baseline 2) | memory_limit | 88 | 175 | 20 | 68 | 0.006 |
| 2 | 20 | 84 | UCS | memory_limit | 324 | 175 | 20 | 272 | 0.010 |
| 2 | 20 | 84 | BFS | memory_limit | 239 | 188 | 20 | 208 | 0.005 |


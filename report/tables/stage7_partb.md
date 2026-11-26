Saad Safi (466810) | Muhammad Aitazaz Ahsan (457366) | Ehtisham Ahmed (486682) | Hina Mehboob (465967)

**Part B over scenarios: mean ± 95% CI**

| algorithm | scenarios | finished | DNF (cap) | expanded | runtime_s | peak_mem_kb | mem_n | gap_pct | worse_plans | max_gap_pct |
|---|---|---|---|---|---|---|---|---|---|---|
| UCS | 30 | 19 | 11 | 80181 ± 13977 | 4.95 ± 1.09 | 13590 ± 2809 | 12 | 0.00 ± 0.00 | 0 | 0.0 |
| A* own h | 30 | 30 | 0 | 43401 ± 11359 | 3.42 ± 0.89 | 7946 ± 2169 | 25 | 0.00 ± 0.00 | 0 | 0.0 |
| A* own h + refuel | 30 | 30 | 0 | 41230 ± 10893 | 3.58 ± 0.93 | 6987 ± 1781 | 24 | 0.00 ± 0.00 | 0 | 0.0 |
| A* baseline 1 | 30 | 20 | 10 | 68947 ± 14034 | 4.99 ± 1.17 | 11186 ± 1798 | 13 | 0.00 ± 0.00 | 0 | 0.0 |
| A* baseline 2 | 30 | 23 | 7 | 67992 ± 14273 | 5.16 ± 1.25 | 9491 ± 1755 | 14 | 0.00 ± 0.00 | 0 | 0.0 |
| Greedy (own h) | 30 | 30 | 0 | 10786 ± 3469 | 0.83 ± 0.26 | 2499 ± 833 | 30 | 21.59 ± 7.55 | 30 | 78.7 |
| Weighted A* w=1.5 (own h) | 30 | 30 | 0 | 25493 ± 7666 | 2.07 ± 0.61 | 6172 ± 1748 | 30 | 0.43 ± 0.45 | 6 | 5.7 |

30 scenarios, 24 infeasible candidates discarded. Mean ± 95% CI (normal, 1.96 s/sqrt(n)) over runs that finished within the caps (150000 expansions / 25 s); a run that hit a cap is 'did not finish within cap' and is counted in DNF, not averaged. Gap = (cost - optimum)/optimum, optimum = the cost all finished admissible algorithms (UCS and the four A* variants) agree on; a scenario where none finished has no gap.

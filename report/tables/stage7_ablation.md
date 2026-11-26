Saad Safi (466810) | Muhammad Aitazaz Ahsan (457366) | Ehtisham Ahmed (486682) | Hina Mehboob (465967)

**Ablation of the heuristic over 30 scenarios**

| variant | finished | expanded | expanded vs full (x) | runtime_s | runtime vs full (x) | worse plans | scenarios with on-path violation | violations (exhaustive, scen. 0) | consistency violations (scen. 0) | admissible? |
|---|---|---|---|---|---|---|---|---|---|---|
| full | 30/30 | 43401 ± 11359 | 1.00 ± 0.00 | 3.47 ± 1.00 | 1.00 ± 0.00 | 0 | 0 | 0 | 0 | yes |
| manhattan tables | 28/30 | 69494 ± 14689 | 2.76 ± 0.99 | 5.77 ± 1.56 | 2.40 ± 0.56 | 0 | 0 | 0 | 0 | yes |
| no nearest leg | 29/30 | 54720 ± 12690 | 1.71 ± 0.39 | 4.22 ± 1.11 | 1.53 ± 0.21 | 0 | 0 | 0 | 365 | yes |
| no MST | 29/30 | 66378 ± 15797 | 2.16 ± 0.51 | 5.70 ± 1.61 | 2.16 ± 0.44 | 0 | 0 | 0 | 0 | yes |
| no farthest leg | 30/30 | 43636 ± 11403 | 1.01 ± 0.02 | 3.27 ± 0.84 | 0.97 ± 0.06 | 0 | 0 | 0 | 0 | yes |
| full + refuel term | 30/30 | 41230 ± 10893 | 0.94 ± 0.02 | 3.58 ± 0.93 | 1.07 ± 0.08 | 0 | 0 | 0 | 0 | yes |

Mean ± 95% CI over scenarios where the variant finished within the caps; ratios are paired with full on the same scenario. 'worse plans' = A* with this variant returned a costlier plan than full (witness of inadmissibility). 'on-path violation' = h(s) > optimal cost-to-go on a state of the optimal path.

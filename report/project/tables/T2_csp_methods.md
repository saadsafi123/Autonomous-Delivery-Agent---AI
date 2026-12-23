Saad Safi (466810) | Muhammad Aitazaz Ahsan (457366) | Ehtisham Ahmed (486682) | Hina Mehboob (465967)

**Each method on both instances: assignments tried and run time**

| instance | method | result | assignments tried | consistency checks | backtracks / steps | run time s | parcels scheduled | deferred | counting bound | trips | checker |
|---|---|---|---|---|---|---|---|---|---|---|---|
| daily (31 parcels) | backtracking + MRV + FC | solved | 31 | 3928 | 0 | 0.55 | 31 | 0 | - | 9 | valid |
| daily (31 parcels) | min-conflicts (seed 0) | solved | 60 | 69 | 8 | 0.06 | 31 | 0 | - | 11 | valid |
| stress (149 parcels) | backtracking + MRV + FC (all parcels today) | no_solution | 221 | 173560 | 98 | 11.91 | 0 | - | 56 | - | - |
| stress (149 parcels) | min-conflicts, max-CSP (defer allowed, seed 0) | valid, 98 deferred | 81420 | 91422 | 10000 | 10.62 | 51 | 98 | 56 | 13 | valid |

Assignments tried = values tried for a variable (backtracking) or values evaluated (min-conflicts). The stress instance exceeds the counting bound, so backtracking can only prove it unsolvable and min-conflicts schedules as many parcels as it can with no rule broken (the rest is deferred).

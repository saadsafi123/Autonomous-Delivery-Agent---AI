Saad Safi (466810) | Muhammad Aitazaz Ahsan (457366) | Ehtisham Ahmed (486682) | Hina Mehboob (465967)

**Min-conflicts over seeds (daily: steps to a valid schedule; stress: parcels served)**

| instance | seed | result | steps | value evaluations | run time s | scheduled | deferred | valid |
|---|---|---|---|---|---|---|---|---|
| daily | 0 | solved | 8 | 60 | 0.01 | 31 | 0 | True |
| daily | 1 | solved | 28 | 156 | 0.08 | 31 | 0 | True |
| daily | 2 | solved | 29 | 189 | 0.04 | 31 | 0 | True |
| daily | 3 | solved | 35 | 246 | 0.04 | 31 | 0 | True |
| daily | 4 | solved | 16 | 93 | 0.02 | 31 | 0 | True |
| daily | 5 | solved | 21 | 141 | 0.04 | 31 | 0 | True |
| daily | 6 | solved | 18 | 90 | 0.02 | 31 | 0 | True |
| daily | 7 | solved | 12 | 72 | 0.02 | 31 | 0 | True |
| daily | 8 | solved | 51 | 336 | 0.04 | 31 | 0 | True |
| daily | 9 | solved | 16 | 126 | 0.02 | 31 | 0 | True |
| stress | 0 | valid, 97 deferred | 10000 | 80700 | 7.85 | 52 | 97 | True |
| stress | 1 | valid, 101 deferred | 10000 | 81134 | 14.66 | 48 | 101 | True |
| stress | 2 | valid, 104 deferred | 10000 | 81284 | 12.83 | 45 | 104 | True |
| stress | 3 | cap_steps | 10000 | 81030 | 12.76 | 49 | 100 | False |
| stress | 4 | valid, 97 deferred | 10000 | 81042 | 11.99 | 52 | 97 | True |

Stress counting bound: at most 56 of 149 parcels can be served in one day (14 trips x 4).

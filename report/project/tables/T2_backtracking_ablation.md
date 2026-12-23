Saad Safi (466810) | Muhammad Aitazaz Ahsan (457366) | Ehtisham Ahmed (486682) | Hina Mehboob (465967)

**Backtracking ablation over 10 seeded daily instances**

| variant | days solved | assignments tried (mean ± 95% CI) | run time s (mean ± 95% CI) | max assignments |
|---|---|---|---|---|
| BT | 1/10 | 90027 ± 19548 | 2.60 ± 0.70 | 100000 |
| BT+MRV | 10/10 | 186 ± 16 | 0.52 ± 0.09 | 230 |
| BT+MRV+FC | 10/10 | 34 ± 5 | 0.16 ± 0.02 | 57 |
| BT+MRV+FC+LCV | 10/10 | 260 ± 51 | 1.56 ± 0.23 | 492 |

Plain BT is capped at 100,000 assignments per day. FC = forward checking, LCV = least-constraining value.

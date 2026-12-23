Saad Safi (466810) | Muhammad Aitazaz Ahsan (457366) | Ehtisham Ahmed (486682) | Hina Mehboob (465967)

**Backtracking ablation over 10 seeded daily instances**

| variant | days solved | assignments tried (mean ± 95% CI) | run time s (mean ± 95% CI) | max assignments |
|---|---|---|---|---|
| BT | 1/10 | 90027 ± 19548 | 2.07 ± 0.48 | 100000 |
| BT+MRV | 10/10 | 186 ± 16 | 0.43 ± 0.07 | 230 |
| BT+MRV+FC | 10/10 | 34 ± 5 | 0.13 ± 0.01 | 57 |
| BT+MRV+FC+LCV | 10/10 | 260 ± 51 | 1.26 ± 0.13 | 492 |

Plain BT is capped at 100,000 assignments per day. FC = forward checking, LCV = least-constraining value.

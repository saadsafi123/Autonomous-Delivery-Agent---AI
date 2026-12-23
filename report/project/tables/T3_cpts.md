Saad Safi (466810) | Muhammad Aitazaz Ahsan (457366) | Ehtisham Ahmed (486682) | Hina Mehboob (465967)

**Probability tables counted from 5000 simulated runs (Laplace +1)**

| node | given | runs | probabilities |
|---|---|---|---|
| weather | - | 5000 | clear 0.599, rain 0.301, storm 0.100 |
| rush_hour | - | 5000 | no 0.658, yes 0.342 |
| public_event | - | 5000 | no 0.809, yes 0.191 |
| driver_fatigue | - | 5000 | no 0.752, yes 0.248 |
| congestion | weather=clear, rush_hour=no, public_event=no | 1568 | low 0.930, high 0.070 |
| congestion | weather=clear, rush_hour=no, public_event=yes | 383 | low 0.696, high 0.304 |
| congestion | weather=clear, rush_hour=yes, public_event=no | 839 | low 0.533, high 0.467 |
| congestion | weather=clear, rush_hour=yes, public_event=yes | 206 | low 0.115, high 0.885 |
| congestion | weather=rain, rush_hour=no, public_event=no | 843 | low 0.885, high 0.115 |
| congestion | weather=rain, rush_hour=no, public_event=yes | 171 | low 0.578, high 0.422 |
| congestion | weather=rain, rush_hour=yes, public_event=no | 396 | low 0.420, high 0.580 |
| congestion | weather=rain, rush_hour=yes, public_event=yes | 93 | low 0.074, high 0.926 |
| congestion | weather=storm, rush_hour=no, public_event=no | 261 | low 0.787, high 0.213 |
| congestion | weather=storm, rush_hour=no, public_event=yes | 62 | low 0.328, high 0.672 |
| congestion | weather=storm, rush_hour=yes, public_event=no | 141 | low 0.273, high 0.727 |
| congestion | weather=storm, rush_hour=yes, public_event=yes | 37 | low 0.051, high 0.949 |
| delay | congestion=low, weather=clear, driver_fatigue=no | 1659 | no 0.960, yes 0.040 |
| delay | congestion=low, weather=clear, driver_fatigue=yes | 537 | no 0.870, yes 0.130 |
| delay | congestion=low, weather=rain, driver_fatigue=no | 761 | no 0.910, yes 0.090 |
| delay | congestion=low, weather=rain, driver_fatigue=yes | 257 | no 0.834, yes 0.166 |
| delay | congestion=low, weather=storm, driver_fatigue=no | 200 | no 0.827, yes 0.173 |
| delay | congestion=low, weather=storm, driver_fatigue=yes | 65 | no 0.582, yes 0.418 |
| delay | congestion=high, weather=clear, driver_fatigue=no | 584 | no 0.688, yes 0.312 |
| delay | congestion=high, weather=clear, driver_fatigue=yes | 216 | no 0.450, yes 0.550 |
| delay | congestion=high, weather=rain, driver_fatigue=no | 365 | no 0.490, yes 0.510 |
| delay | congestion=high, weather=rain, driver_fatigue=yes | 120 | no 0.238, yes 0.762 |
| delay | congestion=high, weather=storm, driver_fatigue=no | 190 | no 0.266, yes 0.734 |
| delay | congestion=high, weather=storm, driver_fatigue=yes | 46 | no 0.125, yes 0.875 |

`runs` = simulated runs with that parent combination.

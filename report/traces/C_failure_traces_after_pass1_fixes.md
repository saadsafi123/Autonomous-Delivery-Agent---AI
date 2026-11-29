Saad Safi (466810) | Muhammad Aitazaz Ahsan (457366) | Ehtisham Ahmed (486682) | Hina Mehboob (465967)

Step-by-step traces of losing games (after the fixes). Columns: turn, cell after the move, intended cell, result (ok / slip / wait), cumulative cost, fuel, rival cell before its reply, replans so far, current waypoint.

* `trace_after_cap160_stay0_slip0.05_game11_fuel.csv`: tank 160, stay 0, slip 0.05, game 11, cause **fuel**, stranded, cost 145, 0 stops delivered
* `trace_after_cap160_stay0_slip0.1_game8_fuel.csv`: tank 160, stay 0, slip 0.1, game 8, cause **fuel**, stranded, cost 563, 2 stops delivered
* `trace_after_cap160_stay0_slip0.1_game16_budget.csv`: tank 160, stay 0, slip 0.1, game 16, cause **budget**, over_budget, cost 839, 0 stops delivered
* `trace_after_cap160_stay0_slip0.2_game0_budget.csv`: tank 160, stay 0, slip 0.2, game 0, cause **budget**, over_budget, cost 838, 1 stops delivered
* `trace_after_cap160_stay0_slip0.2_game3_fuel.csv`: tank 160, stay 0, slip 0.2, game 3, cause **fuel**, stranded, cost 415, 0 stops delivered
* `trace_after_cap160_stay0_slip0.2_game27_standoff.csv`: tank 160, stay 0, slip 0.2, game 27, cause **standoff**, over_budget, cost 843, 0 stops delivered
* `trace_after_cap160_stay2_slip0_game1_standoff.csv`: tank 160, stay 2, slip 0, game 1, cause **standoff**, over_budget, cost 839, 0 stops delivered
* `trace_after_cap160_stay2_slip0_game17_fuel.csv`: tank 160, stay 2, slip 0, game 17, cause **fuel**, stranded, cost 151, 0 stops delivered

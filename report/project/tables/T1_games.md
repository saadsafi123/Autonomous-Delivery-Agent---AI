Saad Safi (466810) | Muhammad Aitazaz Ahsan (457366) | Ehtisham Ahmed (486682) | Hina Mehboob (465967)

**blocker rival, slip 0.2: results with 95 % confidence intervals**

| agent | games | win | draw | loss | cost / no-rival cost | interceptions | waits | replans per game | games with a replan |
|---|---|---|---|---|---|---|---|---|---|
| follower (waits when blocked) | 120 | 90/120 = 75% [67, 82] | 30/120 = 25% [18, 33] | 0/120 = 0% [0, 3] | 1.17 ± 0.04 | 3.7 ± 0.4 | 7.7 ± 0.7 | 13.5 ± 1.6 | 120/120 = 100% [97, 100] |
| Alpha-Beta, OEL weights | 120 | 85/120 = 71% [62, 78] | 25/120 = 21% [15, 29] | 10/120 = 8% [5, 15] | 1.28 ± 0.13 | 2.9 ± 0.4 | 5.8 ± 0.8 | 14.3 ± 1.8 | 120/120 = 100% [97, 100] |
| Alpha-Beta, tuned weights | 120 | 84/120 = 70% [61, 77] | 26/120 = 22% [15, 30] | 10/120 = 8% [5, 15] | 1.28 ± 0.13 | 2.9 ± 0.4 | 5.8 ± 0.8 | 14.2 ± 1.8 | 120/120 = 100% [97, 100] |

Paired difference in cost ratio, tuned Alpha-Beta minus follower: 0.11 ± 0.12 (negative = the game search helps); better in 42, worse in 55 of 120 games.

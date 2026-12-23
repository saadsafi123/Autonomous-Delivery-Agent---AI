Saad Safi (466810) | Muhammad Aitazaz Ahsan (457366) | Ehtisham Ahmed (486682) | Hina Mehboob (465967)

**City facts used by every task (measured, seeded from the CMS IDs)**

| fact | value |
|---|---|
| city cells (depot's component) | 858 |
| cells inside the fuel network (serviceable) | 438 (51 %) |
| parcel destination pool (serviceable, not depot/station/segment) | 421 |
| charging stations (depot included) | (12, 19), (14, 29), (18, 24), (20, 20), (25, 8), (29, 15) |
| tank (fuel units) | 160 |
| plain round trip depot-parcel-depot, day 0: min / median / max | 28 / 302 / 493 |
| fuel-aware round trip (station detours), day 0: min / median / max | 28 / 492 / 709 |
| day-0 parcels whose plain round trip burns more than one tank | 22 of 31 |
| slot length L (D-1 rule: median fuel-aware round trip, up to x5) | 495.0 |
| daily instance (day 0): parcels by class | n 31, cold_chain 6, fragile 7, standard 18, distinct_cells 30 |
| stress instance: parcels by class | n 149, cold_chain 21, fragile 26, standard 102, distinct_cells 131 |
| road segment 0 (south), traffic 1772 | (23, 13) (23, 14) (23, 15) (24, 14) |
| road segment 1 (south), traffic 404 | (28, 8) (27, 8) (27, 7) (26, 7) |
| road segment 2 (south), traffic 247 | (31, 24) (31, 25) (30, 25) (29, 25) |
| road segment 3 (west), traffic 234 | (19, 1) (19, 2) (19, 3) (20, 3) |

Destinations are restricted to the fuel network (D-5b); L follows the D-1 rule fixed before any scheduling.

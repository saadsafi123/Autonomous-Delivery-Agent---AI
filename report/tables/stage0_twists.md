**Saad Safi (466810) | Muhammad Aitazaz Ahsan (457366) | Ehtisham Ahmed (486682) | Hina Mehboob (465967)**

Instance b4af44b6

## One-way streets
- pairs 1256, oriented 314, rejected 49, **actual fraction 0.250** (target 0.25)

## Fuel
- capacity 160, stations [(12, 19), (14, 29), (18, 24), (20, 20), (25, 8), (29, 15)]
- least fuel any tour needs 323 (> capacity, so the twist binds)
- optimal tour cost with the twists enabled in the config: fuel-free 407, with fuel rules 418
- state space: bound 1105104, reachable 239919, UCS expanded 49335

## Fragile cargo (third twist)
- fragile stop (21, 24) (config), multiplier 2, rough ('mud', 'ford'), fuel rules on
- optimal tour cost off 359 -> on 418 (+59); order off [(14, 24), (21, 24), (27, 23)] -> on [(14, 24), (21, 24), (27, 23)] (changed: False)
- fuel-feasible full delivery exists: True

Fuel-free sensitivity:

| fragile stop | x | cost off | cost on | order off | order on | order changed |
|---|---|---|---|---|---|---|
| (27, 23) | 2 | 323 | 348 | [(27, 23), (14, 24), (21, 24)] | [(27, 23), (14, 24), (21, 24)] | False |
| (27, 23) | 3 | 323 | 373 | [(27, 23), (14, 24), (21, 24)] | [(27, 23), (14, 24), (21, 24)] | False |
| (27, 23) | 5 | 323 | 423 | [(27, 23), (14, 24), (21, 24)] | [(27, 23), (14, 24), (21, 24)] | False |
| (14, 24) | 2 | 323 | 382 | [(27, 23), (14, 24), (21, 24)] | [(27, 23), (14, 24), (21, 24)] | False |
| (14, 24) | 3 | 323 | 427 | [(27, 23), (14, 24), (21, 24)] | [(14, 24), (21, 24), (27, 23)] | True |
| (14, 24) | 5 | 323 | 495 | [(27, 23), (14, 24), (21, 24)] | [(14, 24), (21, 24), (27, 23)] | True |
| (21, 24) | 2 | 323 | 407 | [(27, 23), (14, 24), (21, 24)] | [(27, 23), (14, 24), (21, 24)] | False |
| (21, 24) | 3 | 323 | 477 | [(27, 23), (14, 24), (21, 24)] | [(14, 24), (21, 24), (27, 23)] | True |
| (21, 24) | 5 | 323 | 595 | [(27, 23), (14, 24), (21, 24)] | [(14, 24), (21, 24), (27, 23)] | True |

With fuel rules on:

| fragile stop | feasible | cost off | cost on | order on | order changed |
|---|---|---|---|---|---|
| (27, 23) | True | 359 | 413 | [(27, 23), (14, 24), (21, 24)] | True |
| (14, 24) | True | 359 | 393 | [(14, 24), (21, 24), (27, 23)] | False |
| (21, 24) | True | 359 | 418 | [(14, 24), (21, 24), (27, 23)] | False |

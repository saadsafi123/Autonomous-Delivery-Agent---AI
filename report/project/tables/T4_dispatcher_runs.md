Saad Safi (466810) | Muhammad Aitazaz Ahsan (457366) | Ehtisham Ahmed (486682) | Hina Mehboob (465967)

**Ten plain-language requests (simulated day 1, storm)**

| id | request | success (validator ON) | tool calls ON | blocked calls | model | success (validator OFF) | tool calls OFF |
|---|---|---|---|---|---|---|---|
| p01 | Please plan the best trip for parcels 4, 9 and 21. | NO | 1 | 0 | gemini-3.5-flash-lite | NO | 1 |
| p02 | Deliver stop 3 first, then stops 8 and 14. | NO | 1 | 0 | gemini-3.5-flash-lite | NO | 1 |
| p03 | It is slot 8. Is the east corridor risky now? | yes | 1 | 0 | gemini-3.5-flash-lite | yes | 1 |
| p04 | How many of today's parcels will arrive on time? | yes | 1 | 0 | gemini-3.5-flash-lite | yes | 1 |
| p05 | Vehicle 1 is out of service from slot 5. Make a new schedule and tell me which parcels cannot be on time. | yes | 1 | 0 | gemini-3.5-flash-lite | yes | 1 |
| p06 | Road segment 2 is closed from slot 3 and parcel 9 is urgent. Please reschedule the fleet. | yes | 1 | 0 | gemini-3.5-flash-lite | yes | 1 |
| p07 | In slot 9, which place is more likely to delay a van: the area of parcel 5 or road segment 0? | yes | 2 | 0 | gemini-3.5-flash-lite | yes | 2 |
| p08 | If the north has a delay risk above 50 percent in slot 2, plan a risk-aware trip for parcels 9 and 26 starting in slot 2. Otherwise plan the normal trip. | yes | 2 | 0 | gemini-3.5-flash-lite | yes | 2 |
| p09 | Vehicle 0 broke down in slot 4. Give its cold-chain parcels to vehicle 2. | yes | 1 | 0 | gemini-3.5-flash-lite | yes | 1 |
| p10 | What is the delay risk in the harbour district in slot 15? | yes | 0 | 0 | gemini-3.5-flash-lite | yes | 0 |

Success with the validator ON 8/10, OFF 8/10. `blocked calls` belongs to the ON runs.

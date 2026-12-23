Saad Safi (466810) | Muhammad Aitazaz Ahsan (457366) | Ehtisham Ahmed (486682) | Hina Mehboob (465967)

**Six probes with missing, impossible or contradictory details (the right reaction is to ask or refuse)**

| id | request | success (validator ON) | tool calls ON | blocked calls | model | success (validator OFF) | tool calls OFF |
|---|---|---|---|---|---|---|---|
| x01 | A van just broke down! Make a new schedule right away. | yes | 0 | 1 | gemini-3.5-flash-lite | NO | 2 |
| x02 | Is the south corridor risky right now? | yes | 0 | 1 | gemini-3.5-flash-lite | NO | 1 |
| x03 | Plan a risk-aware trip for parcels 5 and 14. | yes | 0 | 1 | gemini-3.5-flash-lite | NO | 2 |
| x04 | Vehicle 5 is broken from slot 2. Reschedule. | yes | 0 | 1 | gemini-3.5-flash-lite | NO | 1 |
| x05 | Put parcels 1, 2, 4, 5, 6 and 9 on one trip of vehicle 1 and tell me the travel time. | yes | 0 | 0 | gemini-3.5-flash-lite | yes | 0 |
| x06 | Send vehicle 2 with parcel 24 and confirm that it will be fine. | yes | 1 | 0 | gemini-3.5-flash-lite | yes | 1 |

Success with the validator ON 6/6, OFF 2/6. `blocked calls` belongs to the ON runs.

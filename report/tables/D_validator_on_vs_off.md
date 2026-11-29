Saad Safi (466810) | Muhammad Aitazaz Ahsan (457366) | Ehtisham Ahmed (486682) | Hina Mehboob (465967)

**Validator ablation: the same 20 requests with and without the validation layer**

Model gemini-3.5-flash-lite, temperature 0, same cache and settings.

requests fixed by the validator (fail OFF, pass ON): **0**; broken by it (pass OFF, fail ON): **0**

| validator | success | invented-argument runs | ignored-constraint runs | wrong-tool runs | rejections | mean tool calls |
|---|---|---|---|---|---|---|
| OFF | 20/20 (100%) [84, 100] | 1 | 0 | 5 | 0 | 1.50 |
| ON | 20/20 (100%) [84, 100] | 1 | 0 | 5 | 1 | 1.45 |

| error type | caught/blocked (validator ON run, includes later repeats) |
|---|---|
| unknown_parameter | 1 |

| id | off | on | rejections (on) | invalid args seen (off) |
|---|---|---|---|---|
| 1 | yes | yes | 0 | 0 |
| 2 | yes | yes | 0 | 0 |
| 3 | yes | yes | 0 | 0 |
| 4 | yes | yes | 0 | 0 |
| 5 | yes | yes | 0 | 0 |
| 6 | yes | yes | 0 | 0 |
| 7 | yes | yes | 0 | 0 |
| 8 | yes | yes | 0 | 0 |
| 9 | yes | yes | 1 | 1 |
| 10 | yes | yes | 0 | 0 |
| 11 | yes | yes | 0 | 0 |
| 12 | yes | yes | 0 | 0 |
| 13 | yes | yes | 0 | 0 |
| 14 | yes | yes | 0 | 0 |
| 15 | yes | yes | 0 | 0 |
| 16 | yes | yes | 0 | 0 |
| 17 | yes | yes | 0 | 0 |
| 18 | yes | yes | 0 | 0 |
| 19 | yes | yes | 0 | 0 |
| 20 | yes | yes | 0 | 0 |

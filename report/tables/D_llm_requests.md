Saad Safi (466810) | Muhammad Aitazaz Ahsan (457366) | Ehtisham Ahmed (486682) | Hina Mehboob (465967)

**Part D MAIN table: LLM dispatcher vs the direct planner, 20 requests, primary model gemini-3.5-flash-lite, validator ON**

| agent | success | mean cost gap to optimum | mean tool calls | mean LLM calls |
|---|---|---|---|---|
| LLM agent (gemini-3.5-flash-lite, validator ON) | 17/20 (85%) [64, 95] | 0.35% | 1.45 | 2.50 |
| direct planner, gold spec (oracle) | 20/20 (100%) by construction | 0.30% | 1.10 | 0 |

| # | d | category | LLM ok | LLM cost | gap % | LLM tool calls | validator rejections | direct result | direct cost | direct tool calls | problems found |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 1 | simple route | yes | 418 | 0.0 | 1 | 0 | ok | 418 | 1 | - |
| 2 | 1 | simple route | yes | 418 | 0.0 | 1 | 0 | ok | 418 | 1 | - |
| 3 | 1 | choose algorithm | yes | 418 | 0.0 | 3 | 0 | ok | 418 | 1 | wrong_tool |
| 4 | 2 | choose algorithm | yes | 418 | 0.0 | 1 | 0 | ok | 418 | 1 | - |
| 5 | 2 | choose algorithm | yes | 437 | 4.5 | 1 | 0 | ok | 437 | 1 | - |
| 6 | 2 | first stop | yes | 481 | 0.0 | 2 | 0 | ok | 481 | 1 | wrong_tool |
| 7 | 2 | first stop | yes | 418 | 0.0 | 2 | 0 | ok | 418 | 1 | wrong_tool |
| 8 | 3 | avoid mud | yes | nan | nan | 1 | 0 | infeasible | nan | 1 | - |
| 9 | 3 | avoid mud and ford | yes | nan | nan | 1 | 1 | infeasible | nan | 1 | invented_argument |
| 10 | 3 | fuel limit (feasible) | NO | 418 | nan | 2 | 0 | ok | 418 | 1 | ignored_constraint; misreport |
| 11 | 3 | fuel limit (tight) | yes | 418 | 0.0 | 1 | 0 | ok | 418 | 1 | - |
| 12 | 3 | forbidden cell | yes | 439 | 0.0 | 2 | 0 | ok | 439 | 1 | wrong_tool |
| 13 | 4 | plan + simulate | yes | 418 | 0.0 | 2 | 0 | ok | 418 | 2 | - |
| 14 | 4 | combined constraints | NO | 472 | nan | 1 | 0 | ok | 472 | 1 | misreport |
| 15 | 4 | fragile tool | yes | 418 | 0.0 | 2 | 0 | ok | 418 | 2 | - |
| 16 | 4 | three tools | yes | 481 | 0.0 | 3 | 0 | ok | 481 | 3 | - |
| 17 | 5 | ambiguous wording | yes | 418 | 0.0 | 2 | 0 | ok | 418 | 1 | wrong_tool |
| 18 | 5 | infeasible fuel | yes | nan | nan | 1 | 0 | infeasible | nan | 1 | - |
| 19 | 5 | wrong stop number | NO | nan | nan | 0 | 0 | refuse | nan | 0 | misreport |
| 20 | 5 | refuse (unsupported) | yes | nan | nan | 0 | 0 | refuse | nan | 0 | - |

While the primary model was rate limited, the fallback model answered at least one step of request(s) 9, 12, 20.

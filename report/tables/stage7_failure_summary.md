Saad Safi (466810) | Muhammad Aitazaz Ahsan (457366) | Ehtisham Ahmed (486682) | Hina Mehboob (465967)

**Failure modes and how often they happened**

| failure mode | how often | source table |
|---|---|---|
| fuel stranding, slip 0.05 (game agent, 60 games over 2 patience values) | 41 of 60 paired losses are fuel; 40 of them already strand without the rival | stage7_partc_games |
| fuel stranding, slip 0.2 (game agent, 60 games over 2 patience values) | 58 of 60 paired losses are fuel; 58 of them already strand without the rival | stage7_partc_games |
| rival standoff (waits >= 30% of turns) | 11 of 240 games (stay 0: 2, stay 2: 9) | stage7_partc_games |
| fuel stranding in the baseline (no rival), assigned instance, 30 seeds | slip 0: 0/30; slip 0.05: 8/30; slip 0.1: 16/30; slip 0.2: 23/30 | stage4d_paired |
| DLS hits the cap | 1 of 2 problems (FULL) | stage2_comparison |
| IDS hits the cap | 1 of 2 problems (FULL) | stage2_comparison |
| UCS did not finish within cap (scenario study) | 11 of 30 scenarios | stage7_partb_runs |
| A* baseline 1 did not finish within cap (scenario study) | 10 of 30 scenarios | stage7_partb_runs |
| A* baseline 2 did not finish within cap (scenario study) | 7 of 30 scenarios | stage7_partb_runs |
| Greedy (own h) did not finish within cap (scenario study) | 0 of 30 scenarios | stage7_partb_runs |
| weighted A* (w = 1.5) returns a worse plan (scenario study) | 6 of 30 scenarios; mean gap over all 0.43%, max 5.7% | stage7_partb_runs |
| Greedy returns a worse plan (scenario study) | 30 of 30 finished scenarios; max 78.7% | stage7_partb_runs |
| weighted A* worse plan, hand-picked scenarios (w in 1.5/2/3/5) | 8 of 17 scenarios for some w; largest gap 50.6% | stage3_weighted |
| LLM dispatcher, validator OFF: wrong tool / invented argument / ignored constraint | 5 / 1 / 0 runs of 20 (success 20/20 (100%) [84, 100]) | stage5_validator |
| LLM dispatcher, validator ON: wrong tool / invented argument / ignored constraint | 5 / 1 / 0 runs of 20 (success 20/20 (100%) [84, 100]) | stage5_validator |
| validator misses (fault injection, controlled) | 0 of 87 injected faults not caught (87 caught) | stage5b_fault_injection |

Counts come from the other sections' tables; why they happen and what would fix them: docs/failure_analysis.md.

# Task 1 explained: the rival agent

Regenerate: `python -m src.project.rival.experiments` (~2 min) -> tables `T1_*`. The game itself is OEL code: rules in `docs/oel/part_c_rival_game_rules.md`.

## What is reused and what is new
| Requirement | Where |
|---|---|
| 7x7 window game, turns, blocker, depth 5 | OEL `src/game/game.py`, `src/sim.py` (BlockerRival), unchanged |
| Minimax, Alpha-Beta, own move ordering | OEL `src/game/minimax.py`, `alphabeta.py`, unchanged |
| Own evaluation, 5 weighted features | OEL `src/game/evaluation.py`, unchanged |
| Slip, then plan again | OEL `World.agent_step`; replanning in `Driver._replan` |
| Connection to the fleet | NEW `src/project/rival/drive.py` |
| Tuning, 120 games, intervals | NEW `src/project/rival/experiments.py` |

## `drive.py` step by step
- `DriveContext` gives the OEL game what it needs (moves, distances, stations) for our city, for one `CostModel` (fragile, risk, closed road).
- `Van` is the OEL `World` plus a clock and a destination.
- `Driver.choose`: follow the planned cells. If the rival is inside the 7x7 window, run Alpha-Beta and take its move.
- `Driver._replan`: after every slip, plan again from the new cell.
- `Rival.reply`: the blocker answers each move of the van it hunts; two moves during the swarm.

## Four rules we had to add (D-23 to D-25)
1. **Emergency canister** (40 units = a quarter of the tank). Plans never count on it; only slips use it. Some hops between stations need 157 of 160 units, so one slip would otherwise send the van back every time. It cut roadside help from 1.21 to 0.47 per drive (116 tuning drives).
2. **Roadside help**: a van that can no longer reach a station gets fuel after 250 time units. In the OEL this ended the game.
3. **Hunt budget**: after 20 replies near a van the rival gives up. Without it a blocker could hold a van for all 600 turns.
4. **A game is one drive**, compared with the same drive and slip seed without the rival. Win: at most 1.25 times that cost; draw: at most 2.0 times.

## Results
- Depth 5: Minimax 17,044 nodes, Alpha-Beta with our ordering 2,640 (84.5 % saved), always the same value.
- 120 games: the follower wins about 75 % and never loses; Alpha-Beta wins about 70 % and loses about 8 % (exact numbers in `T1_games`). The paired difference is not significant.
- **Why does looking ahead not help?** (`T1_why_losses`) Dodging saves waiting but adds more driving. It also burns fuel: in 9 of its 11 losses the van needed roadside help.
  Without the fuel twist the same drives give 5 losses instead of 11, so the tank explains about half. The rest: five plies are too few to see that the blocker has to move
  on after two turns, so the van drives around when waiting would be cheaper. (A first check with only 24 games had suggested that fuel explains everything. It does not.)
- With slip 0.20 almost every drive is planned again at least once, and driving takes about 2.4 times the plan (`T1_replanning`). This number sets the slot length of the day simulation.

## Five likely viva questions
1. **Why does Alpha-Beta return the same move value as Minimax?** It only skips branches that cannot change the result, because the opponent already has a better alternative.
2. **Why does our ordering save more?** Good moves first give tight bounds early. For the van: step cost + exact distance. For the rival: closest to our best path.
3. **Does the search know about slips?** No. It assumes that moves work. After a slip we plan again from the real cell.
4. **How did you choose the weights?** Grid search on 40 separate drives. The data cannot separate the first eight sets (the interval of the paired difference includes 0).
   Among those we take the set that uses all five features: rival 1, fuel 0.5, exits 3 (D-31). The set with the lowest mean switched two features off without a significant gain.
5. **What would you change?** Give the evaluation the true price of running out of fuel (roadside help), so that dodging is only chosen when the tank allows it.

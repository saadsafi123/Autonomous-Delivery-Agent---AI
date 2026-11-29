"""Part C over 30+ scenarios: game agent (Alpha-Beta search) vs naive follower against the blocker rival.
`python -m experiments.partc [--quick] [-n N]`

Configurations: rival_max_stay in {0, 2} x slip in {0.05, 0.20}.  Each scenario (experiments/scenarios.py: its own stops, depot, fragile stop,
stations, rival start and slip stream) is ONE game per agent per configuration, so n = number of scenarios.
Outcome definition = the PAIRED one of Part C (src/game/paired.py): win <= 1.25 x, draw <= 2.0 x the cost of the same agent in the same
scenario with the same slip stream WITHOUT the rival; otherwise loss.  A baseline that strands (fuel) is a loss, listed as `baseline failed`.
Wilson 95% intervals for the rates; the mean cost ratio (rival game / no-rival game) is a normal-approximation 95% CI over the games where both finished.
"""
from __future__ import annotations

import argparse
import time

import pandas as pd

from experiments.common import fmt_ci, fmt_rate, md_table, out_dir, plt, save_fig, save_table
from experiments.scenarios import make_scenarios
from src import config as C
from src.game import context as game_context
from src.game.paired import AGENTS, CAUSES, baselines, play_paired, summarise_pairs

SLIPS = (0.05, 0.20)
STAYS = (0, 2)


def run_scenario(s):
    """All (agent, slip, stay) games of one scenario. Returns a list of row dicts."""
    rows = []
    for agent_name, cls in AGENTS:
        for slip in SLIPS:
            base = baselines(s.cfg, cls, slip, 1, tag=s.tag)                      # no-rival game, shared by both stay values
            for stay in STAYS:
                cfg = s.cfg.with_(rival_max_stay=stay)
                r = play_paired(cfg, cls, slip, 1, base=base, tag=s.tag)[0]
                r.update({"scenario": s.index, "stops": s.n_stops, "agent": agent_name, "slip": slip, "stay": stay})
                rows.append(r)
    game_context._CACHE.clear()                                                    # contexts are big; scenarios do not share them
    return rows


def aggregate(df):
    rows = []
    for (stay, slip, agent), d in df.groupby(["stay", "slip", "agent"], sort=True):
        recs = d.to_dict("records")
        n = len(recs)
        sm = summarise_pairs(recs, "paired")
        ratio = [r["cost"] / r["base_cost"] for r in recs if r["base_ok"] and r["delivered"]]
        rows.append({"rival_max_stay": stay, "slip": slip, "agent": agent, "n": n,
                     "win": fmt_rate(sm["win"], n), "draw": fmt_rate(sm["draw"], n), "loss": fmt_rate(sm["loss"], n),
                     "baseline failed": int((~d.base_ok).sum()),
                     "loss causes (fuel/limit/standoff/budget/other)": "/".join(str(sm[f"cause_{c}"]) for c in CAUSES),
                     "cost ratio vs no rival": fmt_ci(ratio, ".2f"), "n_ratio": len(ratio),
                     "_win": sm["win"], "_draw": sm["draw"], "_loss": sm["loss"]})
    return pd.DataFrame(rows)


def head_to_head(df):
    """Per configuration: scenarios where the game agent's paired outcome beat / lost to the naive follower's."""
    order = {"loss": 0, "draw": 1, "win": 2}
    rows = []
    for (stay, slip), d in df.groupby(["stay", "slip"]):
        g = d[d.agent == "game agent"].set_index("scenario").paired.map(order)
        nv = d[d.agent == "naive follower"].set_index("scenario").paired.map(order)
        rows.append({"rival_max_stay": stay, "slip": slip, "scenarios": len(g), "game agent better": int((g > nv).sum()),
                     "same outcome": int((g == nv).sum()), "naive follower better": int((g < nv).sum())})
    return pd.DataFrame(rows)


def figure(agg, out, n):
    p = plt()
    fig, ax = p.subplots(figsize=(10, 4.2))
    labels = [f"stay {r.rival_max_stay}, slip {r.slip}\n{r.agent.split()[0]}" for r in agg.itertuples()]
    bottom = [0] * len(agg)
    for key, colour, lab in (("_win", "#59a14f", "win"), ("_draw", "#edc948", "draw"), ("_loss", "#e15759", "loss")):
        vals = [100 * v / m for v, m in zip(agg[key], agg.n)]
        ax.bar(range(len(agg)), vals, bottom=bottom, color=colour, label=lab)
        bottom = [b + v for b, v in zip(bottom, vals)]
    ax.set_xticks(range(len(agg)), labels, fontsize=7)
    ax.set_ylabel("share of games (%)")
    ax.legend(fontsize=8, ncol=3)
    ax.set_title(f"Part C: paired outcomes over {n} scenarios (blocker rival, depth {C.DEFAULT.rival_depth})", fontsize=9)
    save_fig(fig, out, "E_game_scenarios.png")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("-n", type=int, default=None)
    a = ap.parse_args(argv)
    n = a.n or (4 if a.quick else 30)
    out = out_dir(a.quick)
    print(C.stamp())
    print(f"Part C scenario study: {n} scenarios x 2 agents x {len(SLIPS)} slips x {len(STAYS)} rival patiences", flush=True)
    t0 = time.perf_counter()
    scs = make_scenarios(n)
    rows = []
    for s in scs:
        rows += run_scenario(s)
        print(f"  scenario {s.index:2d} ({s.n_stops} stops) done, {time.perf_counter() - t0:.0f} s", flush=True)
    df = pd.DataFrame(rows)
    save_table(out, "E_game_scenarios_games", "Part C: every game (scenario x agent x slip x rival patience)", df)
    agg = aggregate(df)
    h2h = head_to_head(df)
    note = (f"{n} scenarios, one game each. Paired outcome: win <= 1.25 x, draw <= 2 x the same agent's no-rival cost on the same scenario and "
            "slip stream. Rates are k/n = share [Wilson 95% CI, %]. 'baseline failed' = the no-rival run already stranded (fuel loss).")
    show = agg.drop(columns=["_win", "_draw", "_loss"])
    save_table(out, "E_game_scenarios", f"Part C over {n} scenarios: paired win / draw / loss with Wilson 95% CIs", show, note)
    save_table(out, "E_game_scenarios_head_to_head", "Part C: game agent vs naive follower, scenario by scenario", h2h)
    figure(agg, out, n)
    print(md_table(show))
    print(md_table(h2h))
    print(f"done in {time.perf_counter() - t0:.0f} s; tables/figures in {out}")
    print(C.stamp())


if __name__ == "__main__":
    main()

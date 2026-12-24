"""Part C: PAIRED outcome definition (primary) and the original absolute definition (secondary).

Why (Part C finding): at slip 0.20 only 3 % of games fit B1 = 1.25 x 418 and 80 % fit B2 = 2 x 418 even with NO fuel limit and
NO rival, so absolute budgets mostly measure the slip, not the rival. The paired definition compares every game with ITS OWN
baseline: the same seed, the same agent, the same slip stream, WITHOUT the rival.

  win  = delivered all stops and cost <= b1_factor (1.25) x paired no-rival cost
  draw = delivered all stops and cost <= b2_factor (2.0)  x paired no-rival cost
  loss = anything else (not delivered, stranded, over 2.0 x)

If the paired baseline itself does not deliver (stranded without the rival) the game is a loss caused by fuel in BOTH definitions
and is counted separately (`baseline_failed`). The absolute definition (win <= 1.25 x 418, draw <= 2 x 418) is computed from the same
games. Loss causes use the Part C categories: fuel, limit, standoff (waits >= 30 % of turns), budget, other.

  python -m src.game.paired [--quick]      (also run by python -m src.game.game_experiments)
"""
from __future__ import annotations

import argparse
import time
from pathlib import Path

import pandas as pd

from src import config as C
from src.game.context import get_context
from src.game.game_experiments import _write, mean_ci, to_md, wilson
from src.sim import STANDOFF_SHARE, GameAgent, NaiveAgent, loss_cause, rival_start_for, run_episode

ROOT = Path(__file__).resolve().parents[2]
SLIPS, STAYS, N_GAMES = (0.0, 0.05, 0.10, 0.20), (0, 2), 30
AGENTS = (("game agent", GameAgent), ("naive follower", NaiveAgent))
CAUSES = ("fuel", "limit", "standoff", "budget", "other")


def paired_outcome(cfg, cost, delivered, base_cost, base_ok):
    """win / draw / loss against the paired no-rival cost (b1_factor and b2_factor are the same config fields as before)."""
    if not base_ok or not delivered:
        return "loss"
    if cost <= cfg.b1_factor * base_cost:
        return "win"
    return "draw" if cost <= cfg.b2_factor * base_cost else "loss"


def paired_cause(r, outcome, base_ok):
    """Loss cause for a paired loss. A failed baseline counts as a fuel loss (specified); otherwise the Part C rules."""
    if outcome != "loss":
        return None
    if not base_ok or r.reason == "stranded":
        return "fuel"
    if r.reason == "timeout":
        return "limit"
    if r.turns and r.waits >= STANDOFF_SHARE * r.turns:
        return "standoff"
    return "budget" if r.reason in ("over_budget", "delivered") else "other"


def baselines(cfg, agent_cls, slip, n, tag="eval"):
    """Same seeds, same slip stream, same agent, no rival. No cost cap (only the turn limit)."""
    return [run_episode(cfg, agent_cls, None, slip, f"{tag}:{g}", False, cost_cap=1e12) for g in range(n)]


def play_paired(cfg, agent_cls, slip, n, base=None, tag="eval"):
    """One record per game: the rival game (run once, cap = max of both definitions' budgets) plus both outcomes."""
    ctx = get_context(cfg)
    base = base if base is not None else baselines(cfg, agent_cls, slip, n, tag)
    rows = []
    for g in range(n):
        b = base[g]
        base_ok = b.reason == "delivered"
        if base_ok:
            cap = max(cfg.b2_factor * b.cost, cfg.b2_factor * ctx.optimal_cost)
            r = run_episode(cfg, agent_cls, rival_start_for(cfg, f"{tag}:{g}"), slip, f"{tag}:{g}", True, cost_cap=cap)
            delivered = r.reason == "delivered"
            po = paired_outcome(cfg, r.cost, delivered, b.cost, True)
            ao = r.outcome
            rows.append({"game": g, "base_ok": True, "base_cost": b.cost, "cost": r.cost, "delivered": delivered, "reason": r.reason,
                         "paired": po, "absolute": ao, "paired_cause": paired_cause(r, po, True), "absolute_cause": loss_cause(r),
                         "waits": r.waits, "turns": r.turns})
        else:       # baseline failed: a fuel loss in both definitions, no rival game needed
            rows.append({"game": g, "base_ok": False, "base_cost": b.cost, "cost": float("nan"), "delivered": False,
                         "reason": "baseline_" + b.reason, "paired": "loss", "absolute": "loss", "paired_cause": "fuel",
                         "absolute_cause": "fuel", "waits": 0, "turns": 0})
    return rows


def summarise_pairs(rows, which):
    """Counts and Wilson 95 % CIs for 'paired' or 'absolute' outcomes plus the loss-cause breakdown."""
    n = len(rows)
    out = {}
    for k in ("win", "draw", "loss"):
        c = sum(r[which] == k for r in rows)
        lo, hi = wilson(c, n)
        out.update({k: c, f"{k}_rate": c / n, f"{k}_lo": lo, f"{k}_hi": hi})
    causes = [r[f"{which}_cause"] for r in rows]
    for k in CAUSES:
        out[f"cause_{k}"] = causes.count(k)
    return out


def paired_experiment(cfg, n=N_GAMES, slips=SLIPS, stays=STAYS):
    """Tank 160 (the instance). Both agents, every (slip, rival_max_stay), the same n seeds."""
    rows, per_game = [], {}
    for name, cls in AGENTS:
        for slip in slips:
            base = baselines(cfg, cls, slip, n)
            for stay in stays:
                t0 = time.perf_counter()
                recs = play_paired(cfg.with_(rival_max_stay=stay), cls, slip, n, base)
                per_game[(name, slip, stay)] = recs
                ok = [r for r in recs if r["base_ok"] and r["delivered"]]
                ratio = mean_ci([r["cost"] / r["base_cost"] for r in ok])[0] if ok else float("nan")
                rows.append({"agent": name, "slip": slip, "rival_max_stay": stay, "n": n,
                             "baseline_failed": sum(not r["base_ok"] for r in recs),
                             "mean_cost_ratio": ratio,
                             **{f"p_{k}": v for k, v in summarise_pairs(recs, "paired").items()},
                             **{f"a_{k}": v for k, v in summarise_pairs(recs, "absolute").items()},
                             "seconds": time.perf_counter() - t0})
                r0 = rows[-1]
                print(f"  paired {name} slip {slip} stay {stay}: paired W{r0['p_win']} D{r0['p_draw']} L{r0['p_loss']} | "
                      f"absolute W{r0['a_win']} D{r0['a_draw']} L{r0['a_loss']} | baseline failed {r0['baseline_failed']}", flush=True)
    df = pd.DataFrame(rows)
    # head-to-head by seed (paired comparison of the two agents on identical seeds)
    h2h = []
    rank = {"win": 2, "draw": 1, "loss": 0}
    for slip in slips:
        for stay in stays:
            g, nv = per_game[("game agent", slip, stay)], per_game[("naive follower", slip, stay)]
            better = sum(rank[a["paired"]] > rank[b["paired"]] for a, b in zip(g, nv))
            worse = sum(rank[a["paired"]] < rank[b["paired"]] for a, b in zip(g, nv))
            h2h.append({"slip": slip, "rival_max_stay": stay, "game_better": better, "game_worse": worse, "same": n - better - worse})
    return df, pd.DataFrame(h2h)


def fuel_per_slip(cfg, n=N_GAMES, slips=(0.05, 0.10, 0.20, 0.50)):
    """VERIFIED measurement of what a slip does to fuel and cost. Fuel rule OFF and no rival, so every game delivers and nothing
    strands (no survivorship bias). Fuel burned = terrain cost of every cell entered (the physics of the simulator); the extra
    over the slip-free route is divided by the number of slips."""
    c = cfg.with_(fuel_limit=False, fuel_reserve=0.0, b2_factor=1e6, max_turns=4000)
    ctx = get_context(c)

    def burn(trace):
        return sum(ctx.stack0.terrain_cost(t[0]) for t in trace if t[2] != "wait")

    base = run_episode(c, GameAgent, None, 0.0, "eval:0", False, trace=True)
    burn0, cost0 = burn(base.trace), base.cost
    rows = []
    for p in slips:
        res = [run_episode(c, GameAgent, None, p, f"eval:{g}", False, trace=True, cost_cap=1e12) for g in range(n)]
        slips_n = sum(r.slips for r in res)
        done = [r for r in res if r.reason == "delivered"]
        extra_fuel = sum(burn(r.trace) - burn0 for r in done) / max(1, sum(r.slips for r in done))
        extra_cost = sum(r.cost - cost0 for r in done) / max(1, sum(r.slips for r in done))
        rows.append({"slip": p, "runs": n, "delivered": len(done) / n, "slips_per_run": slips_n / n,
                     "slip_free_fuel": burn0, "mean_fuel_burned": sum(burn(r.trace) for r in done) / max(1, len(done)),
                     "extra_fuel_per_slip": extra_fuel, "extra_cost_per_slip": extra_cost})
    return pd.DataFrame(rows)


# ------------------------------------------------------------------ output
def _txt(df, prefix, k):
    return [f"{r[f'{prefix}_{k}']} ({r[f'{prefix}_{k}_rate']*100:.0f}%) [{r[f'{prefix}_{k}_lo']*100:.0f}, {r[f'{prefix}_{k}_hi']*100:.0f}]"
            for _, r in df.iterrows()]


def _causes(df, prefix):
    out = []
    for _, r in df.iterrows():
        tot = sum(r[f"{prefix}_cause_{k}"] for k in CAUSES)
        out.append("-" if tot == 0 else " / ".join(f"{r[f'{prefix}_cause_{k}']}" for k in CAUSES))
    return out


def save_tables(df, h2h, fuel, out):
    d = df.copy()
    for pre in ("p", "a"):
        for k in ("win", "draw", "loss"):
            d[f"{pre}_{k}_txt"] = _txt(df, pre, k)
        d[f"{pre}_causes"] = _causes(df, pre)
    base = [("agent", "agent"), ("slip", "slip"), ("rival_max_stay", "rival stay"), ("n", "n"), ("baseline_failed", "baseline failed (fuel loss)")]
    cause_h = "losses: fuel / limit / standoff / budget / other (games)"
    _write(out, "C_paired_outcomes", "PRIMARY outcome: PAIRED budgets (win <= 1.25 x, draw <= 2.0 x the same seed's no-rival cost), tank 160, "
           "same 30 seeds for both agents; counts with 95% Wilson CI", d,
           to_md(d, base + [("p_win_txt", "win"), ("p_draw_txt", "draw"), ("p_loss_txt", "loss"), ("p_causes", cause_h),
                            ("mean_cost_ratio", "mean cost / baseline")], {"slip": "{:.2f}", "mean_cost_ratio": "{:.2f}"}))
    _write(out, "C_absolute_outcomes", "SECONDARY outcome: ABSOLUTE budgets (win <= 1.25 x 418, draw <= 2.0 x 418), the Part C definition, same games", d,
           to_md(d, base + [("a_win_txt", "win"), ("a_draw_txt", "draw"), ("a_loss_txt", "loss"), ("a_causes", cause_h)], {"slip": "{:.2f}"}))
    _write(out, "C_game_vs_naive", "Game agent vs naive follower, paired by seed (PAIRED outcome ranks win > draw > loss)", h2h,
           to_md(h2h, [(c, c) for c in h2h.columns], {"slip": "{:.2f}"}))
    _write(out, "C_slip_fuel_cost", "What a slip does (no fuel limit, no rival, all games deliver): extra fuel and cost per slip", fuel,
           to_md(fuel, [(c, c) for c in fuel.columns], {c: "{:.1f}" for c in fuel.columns if c not in ("slip", "runs")} | {"delivered": "{:.2f}"}))


def save_figure(df, out):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from src.game.game_experiments import _outcome_bars
    (out / "figures").mkdir(parents=True, exist_ok=True)
    fig, axes = plt.subplots(2, 1, figsize=(12, 8))
    for ax, (name, _) in zip(axes, AGENTS):
        d = df[df.agent == name].reset_index(drop=True)
        t = pd.DataFrame({k: d[f"p_{k}_rate"] for k in ("win", "draw", "loss")} | {f"{k}_lo": d[f"p_{k}_lo"] for k in ("win", "draw", "loss")}
                         | {f"{k}_hi": d[f"p_{k}_hi"] for k in ("win", "draw", "loss")})
        _outcome_bars(ax, t, [f"stay {r.rival_max_stay}\nslip {r.slip:g}" for _, r in d.iterrows()])
        ax.legend(loc="upper left", bbox_to_anchor=(1.0, 1.0))                  # next to the bars, so no bar is hidden
        ax.set_title(f"{name}: PAIRED outcome (vs the same seed without the rival), n = {int(d.n[0])}")
    fig.text(0.5, 0.005, C.stamp(), ha="center", fontsize=6)
    fig.tight_layout(rect=(0, 0.02, 1, 1))
    fig.savefig(out / "figures" / "C_paired_outcomes.png", dpi=150)
    plt.close(fig)


def run(cfg, out, n=N_GAMES, slips=SLIPS, stays=STAYS):
    df, h2h = paired_experiment(cfg, n, slips, stays)
    fuel = fuel_per_slip(cfg, n)
    save_tables(df, h2h, fuel, out)
    save_figure(df, out)
    print(fuel.round(1).to_string(index=False))
    return df, h2h, fuel


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    a = ap.parse_args(argv)
    out = ROOT / "report" / ("quick" if a.quick else "")
    print(C.stamp())
    run(C.DEFAULT, out, 3 if a.quick else N_GAMES, (0.0, 0.2) if a.quick else SLIPS)
    print(C.stamp())


if __name__ == "__main__":
    main()

"""Stage 4 experiments (Part C):  python -m src.game.stage4 [--quick] [--only nodes,tuning,games,slip]

  nodes   Minimax vs Alpha-Beta (default / our / worst ordering), depths 2..rival depth, same values
  tuning  grid search over the evaluation weights on TUNING seeds ("tune:g")
  games   >= 30 full episodes per configuration on EVALUATION seeds ("eval:g"), win/draw/loss + Wilson 95% CI
  slip    slip probability sweep: replan counts, extra cost, stranding, what the deterministic assumption misses

--quick uses a handful of positions/games and writes to report/quick/ (development only).
The numbers quoted in docs and the report come from the full run (report/tables, report/figures).
Every table, figure and console line carries the group stamp.
"""
from __future__ import annotations

import argparse
import itertools
import json
import math
import time
from pathlib import Path

import pandas as pd

from src import config as C
from src.game.alphabeta import alphabeta
from src.game.context import get_context
from src.game.game import WindowGame, manhattan
from src.game.minimax import SearchStats, minimax
from src.sim import GameAgent, NaiveAgent, rival_start_for, run_episode

ROOT = Path(__file__).resolve().parents[2]
N_GAMES = 30
TUNING_GRID = {"w_rival": (0.0, 1.0, 3.0, 6.0), "w_fuel": (0.0, 0.5, 1.0), "w_fragile": (0.0, 1.0), "w_mobility": (0.0, 3.0)}
TUNING_GAMES = 12
UNDELIVERED_PENALTY = 200      # tuning objective: extra score per stop not delivered
SLIP_SWEEP = (0.0, 0.05, 0.1, 0.2, 0.35, 0.5)


# ------------------------------------------------------------------ statistics
def wilson(k, n, z=1.96):
    """Wilson score 95% interval for a proportion k/n (better than the normal one for small n or rates near 0/1)."""
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    d = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / d
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, centre - half), min(1.0, centre + half))


def mean_ci(xs):
    """(mean, half-width of the 95% normal interval); (nan, nan) for an empty list."""
    n = len(xs)
    if n == 0:
        return (float("nan"), float("nan"))
    m = sum(xs) / n
    if n == 1:
        return (m, float("nan"))
    sd = math.sqrt(sum((x - m) ** 2 for x in xs) / (n - 1))
    return (m, 1.96 * sd / math.sqrt(n))


# ------------------------------------------------------------------ 1. node counts
def sample_positions(cfg, n, tag="nodecount"):
    """n seeded game positions: the agent on the optimal route, the rival 2 to 4 cells away inside the window."""
    ctx = get_context(cfg)
    rng = C.derived_rng(tag)
    path = ctx.optimal_path
    picks = sorted(int(i) for i in rng.choice(range(2, len(path) - 3), size=n, replace=False))
    out = []
    for i in picks:
        _, state = ctx.problem.replay(path[:i + 1])
        wp = ctx.waypoints(path[i:], state[1])[0]
        probe = WindowGame(ctx, cfg, state[0], state[1], state[2], wp, None)
        cands = sorted(c for c in probe.cells if 2 <= manhattan(c, state[0]) <= 4 and c != wp)
        out.append((state, wp, cands[int(rng.integers(len(cands)))]))
    return out


def node_counts(cfg, n_positions=24, depths=None):
    """Total nodes visited over the same positions: Minimax, Alpha-Beta with default / own / reverse ordering."""
    ctx = get_context(cfg)
    depths = depths or list(range(2, cfg.rival_depth + 1))
    positions = sample_positions(cfg, n_positions)
    rows = []
    for d in depths:
        tot = {"minimax": 0, "ab_default": 0, "ab_own": 0, "ab_reverse": 0}
        agree, cut = True, 0
        for (pos, mask, fuel), wp, rival in positions:
            vals = {}
            for name, order in (("minimax", "default"), ("ab_default", "default"), ("ab_own", "own"),
                                ("ab_reverse", "reverse")):
                game = WindowGame(ctx, cfg, pos, mask, fuel, wp, rival, ordering=order)
                root = game.root(pos, rival, 0, fuel, mask)
                st = SearchStats()
                v, _ = (minimax if name == "minimax" else alphabeta)(game, root, d, stats=st)
                tot[name] += st.nodes
                vals[name] = v
                if name == "ab_own":
                    cut += st.cutoffs
            agree &= len(set(vals.values())) == 1
        rows.append({"depth": d, "positions": len(positions), **tot,
                     "saved_default_pct": 100 * (1 - tot["ab_default"] / tot["minimax"]),
                     "saved_own_pct": 100 * (1 - tot["ab_own"] / tot["minimax"]),
                     "saved_reverse_pct": 100 * (1 - tot["ab_reverse"] / tot["minimax"]),
                     "same_value": agree})
    return pd.DataFrame(rows)


# ------------------------------------------------------------------ games
def play(cfg, n, agent_cls=GameAgent, with_rival=True, slip=None, tag="eval", **agent_kw):
    """n seeded episodes. Game g uses rival start 'rival_start:<tag>:g' and slip stream 'slip:<tag>:g'."""
    return [run_episode(cfg, agent_cls, rival_start_for(cfg, f"{tag}:{g}") if with_rival else None, slip,
                        f"{tag}:{g}", with_rival, **agent_kw) for g in range(n)]


def summarise(results):
    n = len(results)
    out = {"n": n}
    for k in ("win", "draw", "loss"):
        c = sum(r.outcome == k for r in results)
        lo, hi = wilson(c, n)
        out.update({k: c / n, f"{k}_lo": lo, f"{k}_hi": hi})
    done = [r for r in results if r.reason == "delivered"]
    out["stranded"] = sum(r.reason == "stranded" for r in results) / n
    out["delivered"] = len(done) / n
    out["cost_mean"], out["cost_ci"] = mean_ci([r.cost for r in done])
    out["slips"] = sum(r.slips for r in results) / n
    out["replans"] = sum(r.replans for r in results) / n
    out["waits"] = sum(r.waits for r in results) / n
    return out


def tuning(cfg, n_games, grid=None, slip=None):
    """Grid search of the evaluation weights on the TUNING seeds ("tune:g"), with the instance's slip probability
    and the blocker. Objective (lower is better) = mean game score, where a game that delivers everything scores its
    cost (capped at B2 x optimum) and a game that does not scores B2 x optimum + UNDELIVERED_PENALTY per stop left,
    so stranding after 0 deliveries is worse than stranding after 2. The same games are used for every weight
    set (common random numbers), which removes most of the noise from the comparison."""
    ctx = get_context(cfg)
    cap = cfg.b2_factor * ctx.optimal_cost
    grid = grid or TUNING_GRID
    keys = list(grid)
    n_stops = len(cfg.stops)
    rows = []
    for vals in itertools.product(*(grid[k] for k in keys)):
        c = cfg.with_(**dict(zip(keys, vals)))
        res = play(c, n_games, slip=slip, tag="tune")
        s = summarise(res)
        score = [min(r.cost, cap) if r.reason == "delivered" else cap + UNDELIVERED_PENALTY * (n_stops - r.delivered)
                 for r in res]
        rows.append({**dict(zip(keys, vals)), "objective": sum(score) / len(score), "win": s["win"],
                     "draw": s["draw"], "loss": s["loss"], "delivered": s["delivered"], "stranded": s["stranded"]})
        print(f"  tuning {dict(zip(keys, vals))} -> {rows[-1]['objective']:.1f}", flush=True)
    df = pd.DataFrame(rows)
    # Ties are common (a weight that never changes a decision gives identical games). Tie-break fixed in advance:
    # lower objective, fewer losses, then MORE active features (a tie means the data cannot separate them, so we
    # keep every feature that does no harm), then grid order.
    df["objective"] = df["objective"].round(6)
    df["active"] = (df[keys] > 0).sum(axis=1)
    df["order"] = range(len(df))
    df = df.sort_values(["objective", "loss", "active", "order"], ascending=[True, True, False, True])
    return df.drop(columns=["active", "order"]).reset_index(drop=True)


GAME_CONFIGS = [
    # (label, agent class, with_rival, slip, config overrides)
    ("alpha-beta vs blocker, slip 0.20 (instance)", GameAgent, True, None, {}),
    ("alpha-beta vs blocker, slip 0", GameAgent, True, 0.0, {}),
    ("naive plan-follower vs blocker, slip 0", NaiveAgent, True, 0.0, {}),
    ("naive plan-follower vs blocker, slip 0.20", NaiveAgent, True, None, {}),
    ("alpha-beta, no rival, slip 0.20", GameAgent, False, None, {}),
    ("alpha-beta vs blocker, slip 0.20, fuel reserve 20", GameAgent, True, None, {"fuel_reserve": 20.0}),
    ("alpha-beta vs blocker, slip 0.05", GameAgent, True, 0.05, {}),
    ("naive plan-follower vs blocker, slip 0.05", NaiveAgent, True, 0.05, {}),
    ("alpha-beta vs blocker that may stand still, slip 0", GameAgent, True, 0.0, {"rival_may_stay": True}),
    ("naive plan-follower vs blocker that may stand still, slip 0", NaiveAgent, True, 0.0, {"rival_may_stay": True}),
]


def games(cfg, n_games=N_GAMES, configs=None):
    rows = []
    for label, cls, with_rival, slip, over in configs or GAME_CONFIGS:
        t0 = time.perf_counter()
        res = play(cfg.with_(**over), n_games, cls, with_rival, slip)
        rows.append({"configuration": label, **summarise(res), "seconds": time.perf_counter() - t0})
        print(f"  games {label}: win {rows[-1]['win']:.2f} draw {rows[-1]['draw']:.2f} loss {rows[-1]['loss']:.2f} "
              f"({rows[-1]['seconds']:.0f} s)", flush=True)
    return pd.DataFrame(rows)


def slip_study(cfg, n_runs=N_GAMES, sweep=SLIP_SWEEP, reserve_rows=((0.1, 20.0), (0.2, 20.0))):
    """No rival, so only the slips matter. Slip-free cost is the planner's own prediction (the optimum)."""
    ctx = get_context(cfg)
    opt = ctx.optimal_cost
    rows = []
    specs = [(p, 0.0) for p in sweep] + list(reserve_rows)
    for p, reserve in specs:
        c = cfg.with_(fuel_reserve=reserve, b2_factor=1e6, max_turns=2000)       # no budget cut-off: measure the true cost
        res = play(c, n_runs, with_rival=False, slip=p, tag="slip")
        done = [r for r in res if r.reason == "delivered"]
        slips = sum(r.slips for r in res)
        moves = sum(r.turns for r in res)
        extra = [r.cost - opt for r in done]
        extra_m, extra_ci = mean_ci(extra)
        rows.append({
            "slip": p, "fuel_reserve": reserve, "runs": len(res),
            "slips_per_run": slips / len(res), "slip_rate_observed": slips / max(1, moves),
            "runs_with_replan": sum(r.replans > 0 for r in res) / len(res),
            "plan_changed_after_slip": sum(r.plan_changes for r in res) / max(1, sum(r.replans for r in res)),
            "delivered": len(done) / len(res), "stranded": sum(r.reason == "stranded" for r in res) / len(res),
            "predicted_cost": opt, "cost_if_delivered": opt + extra_m, "extra_cost": extra_m, "extra_ci": extra_ci,
            "extra_pct": 100 * extra_m / opt if extra else float("nan"),
            "extra_per_slip": (sum(extra) / max(1, sum(r.slips for r in done))) if done else float("nan"),
            "min_fuel_mean": (sum(r.min_fuel for r in res) / len(res)) if res[0].min_fuel is not None else float("nan")})
        print(f"  slip {p} reserve {reserve}: delivered {rows[-1]['delivered']:.2f} stranded {rows[-1]['stranded']:.2f}",
              flush=True)
    return pd.DataFrame(rows)


# ------------------------------------------------------------------ output
def to_md(frame, cols, fmt=None):
    """Markdown table; `cols` = [(column, header)], `fmt` = {column: format string}."""
    fmt = fmt or {}
    head = "| " + " | ".join(h for _, h in cols) + " |\n|" + "---|" * len(cols) + "\n"
    body = ""
    for _, r in frame.iterrows():
        cells = []
        for c, _ in cols:
            v = r[c]
            cells.append(fmt[c].format(v) if c in fmt and not (isinstance(v, float) and math.isnan(v)) else str(v))
        body += "| " + " | ".join(cells) + " |\n"
    return head + body


def _write(out, name, title, frame, md):
    (out / "tables").mkdir(parents=True, exist_ok=True)
    frame.to_csv(out / "tables" / f"{name}.csv", index=False, float_format="%.4f")
    (out / "tables" / f"{name}.md").write_text(f"{C.stamp()}\n\n**{title}**\n\n{md}", encoding="utf-8")


def save_nodes(df, out):
    cols = [("depth", "depth"), ("minimax", "Minimax"), ("ab_default", "AB default order"), ("ab_own", "AB our order"),
            ("ab_reverse", "AB worst order"), ("saved_default_pct", "saved default %"),
            ("saved_own_pct", "saved ours %"), ("saved_reverse_pct", "saved worst %"), ("same_value", "same value")]
    fmt = {k: "{:.1f}" for k in ("saved_default_pct", "saved_own_pct", "saved_reverse_pct")}
    _write(out, "stage4_nodes", f"Nodes visited, summed over {int(df.positions[0])} positions (plies = depth)",
           df, to_md(df, cols, fmt))


def save_tuning(df, out):
    cols = [(c, c) for c in df.columns]
    _write(out, "stage4_tuning", "Weight tuning on tuning seeds (objective = mean game score, lower is better; undelivered stops add a penalty)",
           df, to_md(df, cols, {c: "{:.2f}" for c in df.columns if c.startswith(("objective", "win", "draw", "loss", "deliv", "strand"))}))
    best = df.iloc[0]
    (out / "tables" / "stage4_tuning_best.json").write_text(
        json.dumps({k: float(best[k]) for k in TUNING_GRID}, indent=1), encoding="utf-8")


def save_games(df, out):
    d = df.copy()
    for k in ("win", "draw", "loss"):
        d[k + "_txt"] = [f"{r[k]*100:.0f}% [{r[k+'_lo']*100:.0f}, {r[k+'_hi']*100:.0f}]" for _, r in df.iterrows()]
    cols = [("configuration", "configuration"), ("n", "n"), ("win_txt", "win (95% CI)"), ("draw_txt", "draw (95% CI)"),
            ("loss_txt", "loss (95% CI)"), ("stranded", "stranded"), ("cost_mean", "mean cost if delivered"),
            ("slips", "slips/game"), ("replans", "replans/game"), ("waits", "waits/game")]
    fmt = {"stranded": "{:.2f}", "cost_mean": "{:.0f}", "slips": "{:.1f}", "replans": "{:.1f}", "waits": "{:.1f}"}
    _write(out, "stage4_games", "Win / draw / loss over seeded games (Wilson 95% CI); win = within B1, draw = within B2",
           d, to_md(d, cols, fmt))


def save_slip(df, out):
    cols = [("slip", "slip"), ("fuel_reserve", "reserve"), ("slips_per_run", "slips/run"),
            ("runs_with_replan", "runs with replan"), ("plan_changed_after_slip", "replans changing the plan"),
            ("delivered", "delivered"), ("stranded", "stranded"), ("predicted_cost", "predicted cost"),
            ("cost_if_delivered", "real cost if delivered"), ("extra_pct", "extra %"), ("extra_per_slip", "extra per slip")]
    fmt = {k: "{:.2f}" for k in ("slips_per_run", "runs_with_replan", "plan_changed_after_slip", "delivered", "stranded")}
    fmt.update({"cost_if_delivered": "{:.0f}", "extra_pct": "{:.0f}", "extra_per_slip": "{:.1f}"})
    _write(out, "stage4_slip", "Slip sweep without a rival: what the deterministic plan gets wrong", df, to_md(df, cols, fmt))


def save_figures(nodes, tune, gm, slip, out):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    (out / "figures").mkdir(parents=True, exist_ok=True)
    s = C.stamp()
    colors = {"win": "#2a9d8f", "draw": "#e9c46a", "loss": "#e76f51"}

    if nodes is not None:
        fig, ax = plt.subplots(figsize=(7, 4.2))
        w = 0.2
        for i, (c, lab) in enumerate((("minimax", "Minimax"), ("ab_default", "AB default order"),
                                      ("ab_own", "AB our order"), ("ab_reverse", "AB worst order"))):
            ax.bar([x + (i - 1.5) * w for x in range(len(nodes))], nodes[c], w, label=lab)
        ax.set_xticks(range(len(nodes)), [f"depth {d}" for d in nodes.depth])
        ax.set_ylabel("nodes visited (sum over positions)")
        ax.set_yscale("log")
        ax.set_title("Alpha-Beta pruning: nodes visited")
        ax.legend()
        fig.text(0.5, 0.005, s, ha="center", fontsize=6)
        fig.tight_layout(rect=(0, 0.03, 1, 1))
        fig.savefig(out / "figures" / "stage4_nodes.png", dpi=150)
        plt.close(fig)

    if tune is not None:
        fig, ax = plt.subplots(figsize=(7, 4.2))
        ax.plot(range(len(tune)), tune.objective, "o-", color="#264653")
        ax.set_xlabel("weight set (sorted, best first)")
        ax.set_ylabel("objective: mean capped game cost")
        ax.set_title(f"Weight tuning, {len(tune)} sets, tuning seeds")
        fig.text(0.5, 0.005, s, ha="center", fontsize=6)
        fig.tight_layout(rect=(0, 0.03, 1, 1))
        fig.savefig(out / "figures" / "stage4_tuning.png", dpi=150)
        plt.close(fig)

    if gm is not None:
        fig, ax = plt.subplots(figsize=(10, 5.6))
        w = 0.26
        for i, k in enumerate(("win", "draw", "loss")):
            xs = [x + (i - 1) * w for x in range(len(gm))]
            err = [[gm[k] - gm[k + "_lo"]], [gm[k + "_hi"] - gm[k]]]
            ax.bar(xs, gm[k], w, yerr=[gm[k] - gm[k + "_lo"], gm[k + "_hi"] - gm[k]], color=colors[k], label=k, capsize=2)
        ax.set_xticks(range(len(gm)), [f"({i+1})" for i in range(len(gm))])
        ax.set_ylim(0, 1.05)
        ax.set_ylabel("rate (95% Wilson CI)")
        ax.set_title(f"Games against the blocker, n = {int(gm.n[0])} per configuration")
        ax.legend(loc="upper right")
        note = "\n".join(f"({i+1}) {c}" for i, c in enumerate(gm.configuration))
        fig.text(0.01, 0.01, note, fontsize=6.5, va="bottom")
        fig.text(0.5, 0.995, s, ha="center", va="top", fontsize=6)
        fig.tight_layout(rect=(0, 0.26, 1, 0.97))
        fig.savefig(out / "figures" / "stage4_games.png", dpi=150)
        plt.close(fig)

    if slip is not None:
        base = slip[slip.fuel_reserve == 0]
        fig, ax = plt.subplots(1, 2, figsize=(9, 4))
        ax[0].plot(base.slip, base.delivered, "o-", label="delivered", color="#2a9d8f")
        ax[0].plot(base.slip, base.stranded, "s-", label="stranded", color="#e76f51")
        ax[0].set_xlabel("slip probability")
        ax[0].set_ylabel("share of runs")
        ax[0].legend()
        ax[1].errorbar(base.slip, base.extra_pct, fmt="o-", color="#264653")
        ax[1].set_xlabel("slip probability")
        ax[1].set_ylabel("extra cost over the plan (%), delivered runs")
        fig.suptitle("What the slip-free plan gets wrong (no rival)")
        fig.text(0.5, 0.005, s, ha="center", fontsize=6)
        fig.tight_layout(rect=(0, 0.03, 1, 0.95))
        fig.savefig(out / "figures" / "stage4_slip.png", dpi=150)
        plt.close(fig)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true", help="small run for development; writes to report/quick/")
    ap.add_argument("--only", default="nodes,tuning,games,slip")
    a = ap.parse_args(argv)
    only = set(a.only.split(","))
    out = ROOT / "report" / ("quick" if a.quick else "")
    cfg = C.DEFAULT
    print(C.stamp())
    print(f"Stage 4 experiments ({'QUICK' if a.quick else 'FULL'}), instance {C.INSTANCE.instance_id}", flush=True)
    t0 = time.perf_counter()
    nodes = tune = gm = slip = None
    if "nodes" in only:
        print("node counts", flush=True)
        nodes = node_counts(cfg, 6 if a.quick else 24)
        save_nodes(nodes, out)
        print(nodes.to_string(index=False))
    if "tuning" in only:
        print("tuning", flush=True)
        grid = {"w_rival": (0.0, 3.0), "w_fuel": (0.5,), "w_fragile": (1.0,), "w_mobility": (0.0, 3.0)} if a.quick else None
        tune = tuning(cfg, 2 if a.quick else TUNING_GAMES, grid)
        save_tuning(tune, out)
        print(tune.head().to_string(index=False))
    if "games" in only:
        print("games", flush=True)
        gm = games(cfg, 4 if a.quick else N_GAMES, GAME_CONFIGS[:3] if a.quick else None)
        save_games(gm, out)
    if "slip" in only:
        print("slip study", flush=True)
        slip = slip_study(cfg, 4 if a.quick else N_GAMES, (0.0, 0.2) if a.quick else SLIP_SWEEP,
                          () if a.quick else ((0.1, 20.0), (0.2, 20.0)))
        save_slip(slip, out)
        print(slip.round(2).to_string(index=False))
    save_figures(nodes, tune, gm, slip, out)
    print(f"done in {time.perf_counter() - t0:.0f} s; tables/figures in {out}")
    print(C.stamp())


if __name__ == "__main__":
    main()

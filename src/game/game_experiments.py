"""Part C experiments (Part C):  python -m src.game.game_experiments [--quick] [--only nodes,tuning,games,slip]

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
from src.sim import GameAgent, NaiveAgent, classify, loss_cause, rival_start_for, run_episode

ROOT = Path(__file__).resolve().parents[2]
N_GAMES = 30
TUNING_GRID = {"w_rival": (0.0, 1.0, 3.0, 6.0), "w_fuel": (0.0, 0.5, 1.0), "w_fragile": (0.0, 1.0), "w_mobility": (0.0, 3.0)}
TUNING_GAMES = 12
UNDELIVERED_PENALTY = 200      # tuning objective: extra score per stop not delivered
SLIP_SWEEP = (0.0, 0.05, 0.1, 0.2, 0.35, 0.5)
LOSS_KEYS = ("fuel", "limit", "standoff", "budget", "other")
RESERVE_GRID = (0.0, 20.0, 40.0, 60.0)      # fixed in advance (Part C; Part C used 0..30); chosen on tuning seeds only
PATIENCE = (0, 2, C.UNLIMITED_STAY)          # rival_max_stay values compared
ROBUST_SLIPS = (0.0, 0.05, 0.10, 0.20)
CAPACITIES = (160, 200, 240)
B1_GRID, B2_GRID = (1.25, 1.5, 2.0), (2.0, 3.0)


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
    causes = [loss_cause(r) for r in results]
    for k in ("fuel", "limit", "standoff", "budget", "other"):
        out[f"loss_{k}"] = causes.count(k)                 # number of games lost for this reason
    out["max_stay_seen"] = max(r.max_stay_seen for r in results)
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
    _write(out, "C_minimax_node_counts", f"Nodes visited, summed over {int(df.positions[0])} positions (plies = depth)",
           df, to_md(df, cols, fmt))


def save_tuning(df, out):
    cols = [(c, c) for c in df.columns]
    _write(out, "C_weight_tuning", "Weight tuning on tuning seeds (objective = mean game score, lower is better; undelivered stops add a penalty)",
           df, to_md(df, cols, {c: "{:.2f}" for c in df.columns if c.startswith(("objective", "win", "draw", "loss", "deliv", "strand"))}))
    best = df.iloc[0]
    (out / "tables" / "C_weight_tuning_best.json").write_text(
        json.dumps({k: float(best[k]) for k in TUNING_GRID}, indent=1), encoding="utf-8")


def save_slip(df, out):
    cols = [("slip", "slip"), ("fuel_reserve", "reserve"), ("slips_per_run", "slips/run"),
            ("runs_with_replan", "runs with replan"), ("plan_changed_after_slip", "replans changing the plan"),
            ("delivered", "delivered"), ("stranded", "stranded"), ("predicted_cost", "predicted cost"),
            ("cost_if_delivered", "real cost if delivered"), ("extra_pct", "extra %"), ("extra_per_slip", "extra per slip")]
    fmt = {k: "{:.2f}" for k in ("slips_per_run", "runs_with_replan", "plan_changed_after_slip", "delivered", "stranded")}
    fmt.update({"cost_if_delivered": "{:.0f}", "extra_pct": "{:.0f}", "extra_per_slip": "{:.1f}"})
    _write(out, "C_slip_replanning", "Slip sweep without a rival: what the deterministic plan gets wrong", df, to_md(df, cols, fmt))




def _stay_name(k):
    return "unlimited" if k >= C.UNLIMITED_STAY else str(k)


def _rank(o):
    return {"win": 2, "draw": 1, "loss": 0}[o]


def reserve_tuning(cfg, n_games, grid=RESERVE_GRID):
    """Choose the fuel reserve on the TUNING seeds only (slip = instance slip, blocker, tuned weights).
    Same graded objective as the weight tuning. Ties go to the SMALLER reserve (fixed in advance)."""
    ctx = get_context(cfg)
    cap = cfg.b2_factor * ctx.optimal_cost
    rows = []
    for r in grid:
        res = play(cfg.with_(fuel_reserve=r), n_games, tag="tune")
        s = summarise(res)
        score = [min(x.cost, cap) if x.reason == "delivered" else cap + UNDELIVERED_PENALTY * (len(cfg.stops) - x.delivered)
                 for x in res]
        rows.append({"fuel_reserve": r, "objective": round(sum(score) / len(score), 6), "win": s["win"], "draw": s["draw"],
                     "loss": s["loss"], "delivered": s["delivered"], "stranded": s["stranded"]})
        print(f"  reserve {r}: objective {rows[-1]['objective']:.1f} delivered {s['delivered']:.2f}", flush=True)
    return pd.DataFrame(rows).sort_values(["objective", "fuel_reserve"]).reset_index(drop=True)


def patience_comparison(cfg, n_games=N_GAMES, reserves=None, slips=(0.05, 0.20)):
    """Does game search help? Same seeds, same slip (the instance's), naive plan-follower vs Alpha-Beta agent,
    for rival_max_stay in PATIENCE, with reserve 0 and with the chosen reserve (same planner for both agents)."""
    reserves = reserves or sorted({0.0, cfg.fuel_reserve})
    rows = []
    for slip, reserve, stay in [(s_, r_, k_) for s_ in slips for r_ in reserves for k_ in PATIENCE]:
        if True:
            c = cfg.with_(rival_max_stay=stay, fuel_reserve=reserve)
            res = {}
            for label, cls in (("naive plan-follower", NaiveAgent), ("alpha-beta game agent", GameAgent)):
                t0 = time.perf_counter()
                res[label] = play(c, n_games, cls, slip=slip)
                rows.append({"slip": slip, "fuel_reserve": reserve, "rival_max_stay": _stay_name(stay), "agent": label,
                             **summarise(res[label]), "seconds": time.perf_counter() - t0})
            a, b = res["naive plan-follower"], res["alpha-beta game agent"]
            better = sum(_rank(y.outcome) > _rank(x.outcome) for x, y in zip(a, b))
            worse = sum(_rank(y.outcome) < _rank(x.outcome) for x, y in zip(a, b))
            for row in rows[-2:]:
                row["ab_better_games"], row["ab_worse_games"] = better, worse
            print(f"  patience slip {slip} reserve {reserve} stay {_stay_name(stay)}: naive win {rows[-2]['win']:.2f} "
                  f"ab win {rows[-1]['win']:.2f} (ab better in {better}, worse in {worse} games)", flush=True)
    return pd.DataFrame(rows)


def robust_evaluation(cfg, n_games=N_GAMES, slips=ROBUST_SLIPS):
    """The chosen reserve (tuning seeds) evaluated once on the evaluation seeds, against reserve 0."""
    rows = []
    for slip in slips:
        for reserve in sorted({0.0, cfg.fuel_reserve}):
            res = play(cfg.with_(fuel_reserve=reserve), n_games, slip=slip)
            rows.append({"slip": slip, "fuel_reserve": reserve, **summarise(res)})
            print(f"  robust slip {slip} reserve {reserve}: win {rows[-1]['win']:.2f} delivered {rows[-1]['delivered']:.2f}",
                  flush=True)
    return pd.DataFrame(rows)


def budget_sensitivity(cfg, n_games=N_GAMES, slips=(0.05, 0.20)):
    """Same episodes re-classified under other budgets. Episodes are played with B2 = max(B2_GRID) so that none is cut
    off early; the agent never looks at the budget, so its behaviour does not depend on it."""
    ctx = get_context(cfg)
    rows = []
    for slip in slips:
        res = play(cfg.with_(b2_factor=max(B2_GRID)), n_games, slip=slip)
        for b1 in B1_GRID:
            for b2 in B2_GRID:
                if b1 > b2:
                    continue
                c = cfg.with_(b1_factor=b1, b2_factor=b2)
                outs = [classify(ctx, c, r.cost, r.reason == "delivered") for r in res]
                row = {"slip": slip, "B1": b1, "B2": b2, "n": len(outs), "primary": (b1, b2) == (1.25, 2.0)}
                for k in ("win", "draw", "loss"):
                    cnt = outs.count(k)
                    row[k] = cnt / len(outs)
                    row[k + "_lo"], row[k + "_hi"] = wilson(cnt, len(outs))
                rows.append(row)
    return pd.DataFrame(rows)


def capacity_sensitivity(cfg, n_games=N_GAMES, caps=CAPACITIES):
    """Tank size 160 (the instance), 200, 240 at the instance slip. Budgets use each tank's own slip-free optimum."""
    from src.game.context import timed_context
    from src.search.state_graph import explore
    rows = []
    for cap in caps:
        c = cfg.with_(fuel_capacity=cap)
        ctx, build_s, cached = timed_context(c)
        t0 = time.perf_counter()
        n_states = len(explore(ctx.problem).states)
        explore_s = time.perf_counter() - t0
        for reserve in sorted({0.0, cfg.fuel_reserve}):
            res = play(c.with_(fuel_reserve=reserve), n_games)
            rows.append({"capacity": cap, "fuel_reserve": reserve, "optimal_cost": ctx.optimal_cost,
                         "plan_expansions": ctx.optimal[2], "build_seconds": build_s, "reachable_states": n_states,
                         "explore_seconds": explore_s, "stations": len(ctx.stations), **summarise(res)})
            print(f"  capacity {cap} reserve {reserve}: optimum {ctx.optimal_cost}, states {n_states}, "
                  f"win {rows[-1]['win']:.2f} delivered {rows[-1]['delivered']:.2f}", flush=True)
    return pd.DataFrame(rows)


# ------------------------------------------------------------------ output (Part C tables)
def _ci_txt(df, k):
    return [f"{r[k]*100:.0f}% [{r[k+'_lo']*100:.0f}, {r[k+'_hi']*100:.0f}]" for _, r in df.iterrows()]


def _loss_txt(df):
    out = []
    for _, r in df.iterrows():
        n = r.loss_fuel + r.loss_limit + r.loss_standoff + r.loss_budget + r.loss_other
        out.append("-" if n == 0 else " / ".join(f"{r['loss_' + k]/n*100:.0f}" for k in LOSS_KEYS) + f" (of {int(n)})")
    return out


def _outcome_cols(df):
    d = df.copy()
    for k in ("win", "draw", "loss"):
        d[k + "_txt"] = _ci_txt(df, k)
    d["causes_txt"] = _loss_txt(df)
    return d, [("win_txt", "win (95% CI)"), ("draw_txt", "draw (95% CI)"), ("loss_txt", "loss (95% CI)"),
               ("causes_txt", "losses %: fuel / limit / standoff / budget / other"), ("cost_mean", "mean cost if delivered")]


def save_reserve_tuning(df, out):
    _write(out, "C_reserve_tuning", "Fuel-reserve choice on TUNING seeds (objective: lower is better; ties -> smaller reserve)",
           df, to_md(df, [(c, c) for c in df.columns], {c: "{:.2f}" for c in df.columns if c != "fuel_reserve"}))
    (out / "tables" / "C_reserve_best.json").write_text(
        json.dumps({"fuel_reserve": float(df.iloc[0].fuel_reserve)}, indent=1), encoding="utf-8")


def save_patience(df, out):
    d, oc = _outcome_cols(df)
    cols = [("slip", "slip"), ("fuel_reserve", "reserve"), ("rival_max_stay", "rival max stay"), ("agent", "agent"), ("n", "n")] + oc + [
        ("ab_better_games", "AB better in games"), ("ab_worse_games", "AB worse in games")]
    _write(out, "C_rival_patience", "Does game search help? Same 30 seeds for both agents, paired by seed (win within B1 = 1.25x, draw within B2 = 2x)",
           d, to_md(d, cols, {"cost_mean": "{:.0f}", "slip": "{:.2f}"}))


def save_robust(df, out):
    d, oc = _outcome_cols(df)
    cols = [("slip", "slip"), ("fuel_reserve", "reserve"), ("n", "n")] + oc + [("stranded", "stranded share")]
    _write(out, "C_robustness_by_slip", "Fuel-aware robustness: chosen reserve vs none, evaluation seeds, rival patience 2",
           d, to_md(d, cols, {"cost_mean": "{:.0f}", "stranded": "{:.2f}", "slip": "{:.2f}"}))


def save_budgets(df, out):
    d = df.copy()
    for k in ("win", "draw", "loss"):
        d[k + "_txt"] = _ci_txt(df, k)
    d["role"] = ["primary" if p else "sensitivity" for p in df.primary]
    cols = [("slip", "slip"), ("B1", "B1"), ("B2", "B2"), ("role", "role"), ("win_txt", "win"), ("draw_txt", "draw"), ("loss_txt", "loss")]
    _write(out, "C_budget_sensitivity", "SENSITIVITY (not the main result): budget definitions. Primary = B1 1.25, B2 2.0",
           d, to_md(d, cols, {"slip": "{:.2f}"}))


def save_capacity(df, out):
    d, oc = _outcome_cols(df)
    cols = [("capacity", "tank"), ("fuel_reserve", "reserve"), ("optimal_cost", "slip-free optimum"), ("plan_expansions", "A* expansions"),
            ("build_seconds", "setup s (0.0 = already cached)"), ("reachable_states", "reachable states"), ("stations", "refuel points")] + oc
    _write(out, "C_fuel_capacity_sensitivity", "SENSITIVITY (not the main result): fuel capacity at slip 0.20 (the instance keeps 160)",
           d, to_md(d, cols, {"cost_mean": "{:.0f}", "build_seconds": "{:.1f}", "reachable_states": "{:,}"}))


def _outcome_bars(ax, df, labels):
    colors = {"win": "#2a9d8f", "draw": "#e9c46a", "loss": "#e76f51"}
    w = 0.26
    for i, k in enumerate(("win", "draw", "loss")):
        xs = [x + (i - 1) * w for x in range(len(df))]
        ax.bar(xs, df[k], w, yerr=[df[k] - df[k + "_lo"], df[k + "_hi"] - df[k]], color=colors[k], label=k, capsize=2)
    ax.set_xticks(range(len(df)), labels, fontsize=7)
    ax.set_ylim(0, 1.05)
    ax.set_ylabel("rate (95% Wilson CI)")
    ax.legend(loc="upper right")


def save_figures(nodes, tune, patience, robust, slip, out):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    (out / "figures").mkdir(parents=True, exist_ok=True)
    s = C.stamp()

    def finish(fig, name, rect=(0, 0.03, 1, 1)):
        fig.text(0.5, 0.005, s, ha="center", fontsize=6)
        fig.tight_layout(rect=rect)
        fig.savefig(out / "figures" / name, dpi=150)
        plt.close(fig)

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
        finish(fig, "C_minimax_node_counts.png")
    if tune is not None:
        fig, ax = plt.subplots(figsize=(7, 4.2))
        ax.plot(range(len(tune)), tune.objective, "o-", color="#264653")
        ax.set_xlabel("weight set (sorted, best first)")
        ax.set_ylabel("objective (lower is better)")
        ax.set_title(f"Weight tuning, {len(tune)} sets, tuning seeds")
        finish(fig, "C_weight_tuning.png")
    if patience is not None:
        fig, ax = plt.subplots(figsize=(15, 6))
        _outcome_bars(ax, patience, [f"{'game agent' if 'alpha' in r.agent else 'naive follower'}\nrival stay {r.rival_max_stay}\nslip {r.slip:g}" for _, r in patience.iterrows()])
        ax.set_title(f"Naive vs game agent, n = {int(patience.n[0])} per group (same seeds)")
        ax.legend(loc="upper left", bbox_to_anchor=(1.0, 1.0))                  # next to the bars, so no bar is hidden
        finish(fig, "C_rival_patience.png")
    if robust is not None:
        fig, ax = plt.subplots(1, 2, figsize=(11, 4.6))
        labels = [f"slip {r.slip:g}\nres {r.fuel_reserve:g}" for _, r in robust.iterrows()]
        _outcome_bars(ax[0], robust, labels)
        ax[0].legend(loc="upper left", fontsize=8)
        ax[0].set_ylim(0, 1.3)                                                   # room for the legend above the bars
        ax[0].set_title("win / draw / loss")
        bottom = [0] * len(robust)
        for k, col in (("loss_fuel", "#e76f51"), ("loss_limit", "#444444"), ("loss_standoff", "#6a4c93"), ("loss_budget", "#8d99ae"), ("loss_other", "#cccccc")):
            share = robust[k] / robust.n
            ax[1].bar(range(len(robust)), share, bottom=bottom, color=col, label=k.replace("loss_", ""))
            bottom = [b + v for b, v in zip(bottom, share)]
        ax[1].set_xticks(range(len(robust)), labels, fontsize=7)
        ax[1].set_ylabel("share of games lost, by cause")
        ax[1].legend()
        ax[1].set_title("why games are lost")
        fig.suptitle("Fuel-aware robustness (evaluation seeds)")
        finish(fig, "C_robustness_by_slip.png", (0, 0.03, 1, 0.94))
    if slip is not None:
        base = slip[slip.fuel_reserve == 0]
        fig, ax = plt.subplots(1, 2, figsize=(9, 4))
        ax[0].plot(base.slip, base.delivered, "o-", label="delivered", color="#2a9d8f")
        ax[0].plot(base.slip, base.stranded, "s-", label="stranded", color="#e76f51")
        ax[0].set_xlabel("slip probability")
        ax[0].set_ylabel("share of runs")
        ax[0].legend()
        ax[1].plot(base.slip, base.extra_pct, "o-", color="#264653")
        ax[1].set_xlabel("slip probability")
        ax[1].set_ylabel("extra cost over the plan (%), delivered runs")
        fig.suptitle("What the slip-free plan gets wrong (no rival)")
        finish(fig, "C_slip_replanning.png", (0, 0.03, 1, 0.95))


SECTIONS = ("nodes", "tuning", "reserve", "paired", "patience", "robust", "budgets", "capacity", "slip")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true", help="small run for development; writes to report/quick/")
    ap.add_argument("--only", default=",".join(SECTIONS))
    a = ap.parse_args(argv)
    only = set(a.only.split(","))
    out = ROOT / "report" / ("quick" if a.quick else "")
    q = a.quick
    n = 4 if q else N_GAMES
    cfg = C.DEFAULT
    print(C.stamp())
    print(f"Part C experiments ({'QUICK' if q else 'FULL'}), instance {C.INSTANCE.instance_id}", flush=True)
    t0 = time.perf_counter()
    nodes = tune = patience = robust = slip = None
    if "nodes" in only:
        print("node counts", flush=True)
        nodes = node_counts(cfg, 6 if q else 24)
        save_nodes(nodes, out)
        print(nodes.to_string(index=False))
    if "tuning" in only:
        print("weight tuning (tuning seeds)", flush=True)
        grid = {"w_rival": (0.0, 3.0), "w_fuel": (0.5,), "w_fragile": (1.0,), "w_mobility": (0.0, 3.0)} if q else None
        tune = tuning(cfg, 2 if q else TUNING_GAMES, grid)
        save_tuning(tune, out)
        cfg = cfg.with_(**{k: float(tune.iloc[0][k]) for k in TUNING_GRID})      # later sections use the tuned weights
        print(tune.head().to_string(index=False))
    if "reserve" in only:
        print("fuel-reserve choice (tuning seeds)", flush=True)
        rt = reserve_tuning(cfg, 2 if q else TUNING_GAMES, (0.0, 20.0) if q else RESERVE_GRID)
        save_reserve_tuning(rt, out)
        cfg = cfg.with_(fuel_reserve=float(rt.iloc[0].fuel_reserve))
        print(rt.to_string(index=False))
    print(f"using weights {[getattr(cfg, k) for k in TUNING_GRID]} and fuel_reserve {cfg.fuel_reserve}", flush=True)
    if "paired" in only:
        print("PAIRED outcome definition (primary) and absolute (secondary), evaluation seeds", flush=True)
        from src.game import paired
        paired.run(cfg, out, n, (0.0, 0.2) if q else paired.SLIPS)
    if "patience" in only:
        print("patience comparison (evaluation seeds)", flush=True)
        patience = patience_comparison(cfg, n)
        save_patience(patience, out)
    if "robust" in only:
        print("robustness (evaluation seeds)", flush=True)
        robust = robust_evaluation(cfg, n, (0.0, 0.2) if q else ROBUST_SLIPS)
        save_robust(robust, out)
    if "budgets" in only:
        print("budget sensitivity", flush=True)
        save_budgets(budget_sensitivity(cfg, n), out)
    if "capacity" in only:
        print("capacity sensitivity", flush=True)
        save_capacity(capacity_sensitivity(cfg, n, (160, 200) if q else CAPACITIES), out)
    if "slip" in only:
        print("slip study", flush=True)
        # extra rows with the chosen reserve; with reserve 0 they would only repeat rows of the sweep
        extra = () if q or cfg.fuel_reserve == 0 else ((0.1, cfg.fuel_reserve), (0.2, cfg.fuel_reserve))
        slip = slip_study(cfg, n, (0.0, 0.2) if q else SLIP_SWEEP, extra)
        save_slip(slip, out)
        print(slip.round(2).to_string(index=False))
    save_figures(nodes, tune, patience, robust, slip, out)
    print(f"done in {time.perf_counter() - t0:.0f} s; tables/figures in {out}")
    print(C.stamp())


if __name__ == "__main__":
    main()

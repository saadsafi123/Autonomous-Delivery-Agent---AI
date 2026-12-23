"""Part E: the Streamlit UI.   Run:  streamlit run app/streamlit_app.py

Thin on purpose: all computation lives in src/ui_backend.py (no streamlit there), the search code in src/search, the
simulator in src/sim.py, the dispatcher in src/llm. This file only draws widgets and calls those functions.
The group stamp (all four full names and CMS IDs, from config.stamp()) is shown ONCE, in the banner above the tabs (so it is on every screen); figures keep it inside the image.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pandas as pd                                    # noqa: E402
import streamlit as st                                 # noqa: E402

from src import config as C                            # noqa: E402
from src import ui_backend as U                        # noqa: E402
from src import results_index as RI                    # noqa: E402

st.set_page_config(page_title="CS-370 OEL: Autonomous Delivery Agent", layout="wide")

TAB_PLAN, TAB_PLAY, TAB_COMPARE, TAB_LLM, TAB_RESULTS = (
    "Route planning", "Play vs rival", "Algorithm comparison", "LLM dispatcher", "Saved results")
TAB_ABOUT = "About"
TAB_NAMES = [TAB_PLAN, TAB_PLAY, TAB_COMPARE, TAB_LLM, TAB_RESULTS, TAB_ABOUT]
AGENTS = {"game agent (Alpha-Beta)": "game", "naive plan follower": "naive"}


# ------------------------------------------------------------------ cached heavy work
@st.cache_resource(show_spinner="Building the world (twists, fuel stations, heuristic tables); only the first time per structure ...")
def build_world(cfg):
    """(context, error message). Cached per structural setting; slip / rival settings reuse it."""
    return U.get_context_safe(cfg)


@st.cache_data(show_spinner=False)
def plan_cached(cfg, algorithm, heuristic, weight, dls_limit, max_nodes, max_seconds, memory):
    ctx, err = U.get_context_safe(cfg)
    res = U.run_algorithm(ctx.problem, algorithm, heuristic, weight, dls_limit, max_nodes, max_seconds, memory)
    return res, U.metrics_row(ctx.problem, res, algorithm, heuristic)


@st.cache_data(show_spinner=False)
def compare_cached(cfg, algorithms, heuristics, weight, dls_limit, max_nodes, max_seconds):
    ctx, err = U.get_context_safe(cfg)
    rows = []
    for a in algorithms:
        for h in (heuristics if a in U.USES_HEURISTIC else heuristics[:1]):
            res = U.run_algorithm(ctx.problem, a, h, weight, dls_limit, max_nodes, max_seconds, True)
            row = U.metrics_row(ctx.problem, res, a, h, with_route=res.solved)
            if a in U.USES_HEURISTIC and len(heuristics) > 1:
                row["algorithm"] = f"{a} [{h.split(' (')[0]}]"
            rows.append(row)
    return rows


@st.cache_data(show_spinner="Playing the episode (the rival and the agent run Alpha-Beta every turn) ...")
def episode_cached(cfg, agent, seed, with_rival):
    from src.sim import GameAgent, NaiveAgent, rival_start_for, run_episode
    tag = f"ui:{seed}"
    rs = rival_start_for(cfg, tag) if with_rival else None
    t0 = time.perf_counter()
    r = run_episode(cfg, GameAgent if agent == "game" else NaiveAgent, rs, None, tag, with_rival, trace=True)
    return r, rs, time.perf_counter() - t0


@st.cache_data(show_spinner=False, max_entries=300)
def grid_png(cfg, route, agent, rival, trail, waypoint, title):
    """The map as PNG bytes, cached on everything that changes the picture."""
    ctx, _ = U.get_context_safe(U.structural(cfg))
    return U.fig_png(U.draw_grid(cfg, ctx.problem, route=list(route) if route else None, agent=agent, rival=rival,
                                 trail=list(trail) if trail else None, waypoint=waypoint, title=title))


@st.cache_data(show_spinner=False, max_entries=50)
def fuel_png(cfg, route, capacity):
    ctx, _ = U.get_context_safe(U.structural(cfg))
    return U.fig_png(U.draw_fuel(ctx.problem, list(route), capacity))


@st.cache_data(show_spinner=False, max_entries=20)
def bars_png(rows_json):
    return U.fig_png(U.draw_bars(json.loads(rows_json)))


# ------------------------------------------------------------------ small helpers
def banner():
    """The group stamp: every full name and CMS ID, wrapped (never truncated)."""
    st.info(C.stamp())


def stamped_table(df, caption=None):
    """A table; the group stamp is on the page banner above the tabs, so it is not repeated here."""
    if caption:
        st.caption(caption)
    st.dataframe(df, width="stretch", hide_index=True)


def show_png(data):
    st.image(data, width="stretch")


def reset_to_instance():
    for k, v in U.default_params().items():
        st.session_state[k] = v


def sidebar_params():
    """All controls. Defaults = the instance. Returns the parameter dict (same keys as U.default_params())."""
    d = U.default_params()
    for k, v in d.items():
        st.session_state.setdefault(k, v)
    sb = st.sidebar
    sb.header("Parameters")
    sb.button("Reset to instance", on_click=reset_to_instance, key="reset", help="Back to the assigned instance and the default twist settings")
    sb.subheader("Algorithm")
    sb.selectbox("Algorithm", U.ALGORITHMS, key="algorithm")
    sb.selectbox("Heuristic (Greedy, A*, weighted A*)", U.HEURISTICS, key="heuristic")
    if st.session_state["algorithm"] == "Weighted A*":
        sb.slider("Weight w (f = g + w h)", 1.0, 5.0, step=0.5, key="weight")
    if st.session_state["algorithm"] == "DLS":
        sb.number_input("DLS depth limit", 1, 200, key="dls_limit")
    sb.number_input("Node cap (expansions)", 1_000, 5_000_000, step=10_000, key="max_nodes")
    sb.number_input("Time cap (seconds)", 1, 300, key="max_seconds")
    sb.subheader("World")
    sb.slider("Slip probability", 0.0, 1.0, step=0.05, key="slip")
    sb.checkbox("One-way streets", key="one_way")
    sb.checkbox("Fuel limit with charging stations", key="fuel")
    sb.number_input("Fuel capacity", 1, 2000, key="capacity", disabled=not st.session_state["fuel"])
    sb.checkbox("Fragile cargo (rough-terrain damage)", key="fragile")
    sb.checkbox("Return to depot after the last stop", key="return_to_depot")
    sb.multiselect("Delivery stops (free cells)", U.free_cells(), key="stops", format_func=lambda c: f"({c[0]}, {c[1]})")
    stops = st.session_state["stops"]
    if stops:
        if st.session_state["fragile_stop"] not in stops:
            st.session_state["fragile_stop"] = stops[0]
        sb.selectbox("Fragile stop", stops, key="fragile_stop", format_func=lambda c: f"({c[0]}, {c[1]})", disabled=not st.session_state["fragile"])
    sb.subheader("Rival and episode")
    sb.selectbox("Rival type", ["blocker"], key="rival_type")
    sb.number_input("Rival search depth (plies)", 1, 8, key="rival_depth")
    sb.number_input("Rival max stay (turns it may stand still)", 0, 20, key="rival_max_stay")
    sb.number_input("Seed / game number", 0, 10_000, key="seed")
    return {k: st.session_state[k] for k in d}


# ------------------------------------------------------------------ tabs
def tab_plan(cfg, ctx, p):
    c1, c2 = st.columns([3, 2])
    t0 = time.perf_counter()
    with st.spinner(f"Running {p['algorithm']} ..."):
        res, row = plan_cached(U.structural(cfg), p["algorithm"], p["heuristic"], p["weight"], p["dls_limit"], p["max_nodes"], p["max_seconds"], p["memory"])
    wall = time.perf_counter() - t0
    with c2:
        st.subheader(f"{p['algorithm']}" + (f" with {p['heuristic'].split(' (')[0]} heuristic" if p["algorithm"] in U.USES_HEURISTIC else ""))
        if res.solved:
            st.success(f"Solved: cost {row['cost']:g}, {row['moves']} moves")
        elif res.hit_cap:
            st.warning(f"{U.NOT_FINISHED}: {res.expanded:,} nodes expanded in {res.runtime:.1f} s. Raise the caps in the sidebar or pick another algorithm.")
        else:
            st.error(U.status_text(res))
        stamped_table(pd.DataFrame({"metric": [k for k in row], "value": [("-" if v is None else str(v)) for v in row.values()]}),
                      f"Instance {C.INSTANCE.instance_id}; search time measured without the memory pass")
        st.caption(f"Runtime of this rerun: {wall:.2f} s (a repeat of the same settings is served from the cache; the search itself took {res.runtime:.2f} s).")
        if res.solved and cfg.fuel_limit:
            show_png(fuel_png(U.structural(cfg), tuple(res.path), cfg.fuel_capacity))
    with c1:
        route = res.path if res.solved else None
        show_png(grid_png(U.structural(cfg), tuple(route) if route else None, None, None, None, None,
                          f"Planned route ({p['algorithm']})" if route else "No route to draw"))


def tab_play(cfg, ctx, p):
    c0, c1, c2 = st.columns([2, 2, 3])
    agent_name = c0.selectbox("Agent", list(AGENTS), key="agent")
    with_rival = c1.checkbox("Rival present", key="with_rival")
    c2.caption("The whole episode is simulated once (slips and the rival are seeded by the game number: change it in the sidebar for a different game); "
               "the buttons step through it.")
    key = (cfg, agent_name, p["seed"], with_rival)
    if st.session_state.get("play_key") != key:
        st.session_state["play_key"], st.session_state["play_idx"] = key, 0
    res, rival0, secs = episode_cached(cfg, AGENTS[agent_name], p["seed"], with_rival)
    log = res.trace
    n = len(log)
    b1, b2, b3, b4, b5 = st.columns([1, 1, 1, 1, 3])
    if b1.button("Next step", key="next", help="Advance one turn"):
        st.session_state["play_idx"] = min(n, st.session_state["play_idx"] + 1)
    if b3.button("Last turn", key="last", help="Jump to the end and show the outcome"):
        st.session_state["play_idx"] = n
    if b4.button("Reset", key="rewind", help="Back to turn 0"):
        st.session_state["play_idx"] = 0
    speed = b5.slider("Autoplay speed (turns per second)", 1, 10, 4, key="speed",
                      help="Only used by the Play button: the pause between two turns is 1/speed seconds. Next step ignores it.")
    left, right = st.columns([3, 2])
    # empty() holds ONE element and replaces it on every frame; a plain container() would keep appending
    fig_slot, info_slot = left.empty(), right.empty()

    def frame(i):
        pos = cfg.start if i == 0 else log[i - 1][0]
        rival = (log[min(i, n - 1)][1] if n else rival0) if with_rival else None
        trail = [cfg.start] + [e[0] for e in log[:i]]
        slips = sum(1 for e in log[:i] if e[2] == "slip")
        waits = sum(1 for e in log[:i] if e[2] == "wait")
        replans = log[i - 1][6] if i else 0
        fuel = log[i - 1][4] if i else (cfg.fuel_capacity if cfg.fuel_limit else None)
        cost = log[i - 1][3] if i else 0
        delivered = sum(1 for s in cfg.stops if tuple(s) in set(trail))
        wp = log[i - 1][7] if i else None
        with fig_slot.container():
            show_png(grid_png(U.structural(cfg), None, pos, rival, tuple(trail), wp, f"Turn {i} of {n}"))
        with info_slot.container():
            m = st.columns(3)
            m[0].metric("Turn", i)
            m[1].metric("Cost so far", f"{cost:g}")
            m[2].metric("Delivered", f"{delivered} / {len(cfg.stops)}")
            m = st.columns(3)
            m[0].metric("Replans", replans)
            m[1].metric("Slips so far", slips)
            m[2].metric("Waits", waits)
            if fuel is not None:
                st.progress(max(0.0, min(1.0, fuel / cfg.fuel_capacity)), text=f"Fuel {fuel:g} / {cfg.fuel_capacity}")
            if i == n:
                label = {"win": "WIN", "draw": "DRAW", "loss": "LOSS"}[res.outcome]
                (st.success if res.outcome == "win" else st.warning if res.outcome == "draw" else st.error)(
                    f"Outcome: {label} ({res.reason}); cost {res.cost:g}, {res.turns} turns, {res.slips} slips, {res.replans} replans, "
                    f"best slip-free cost {ctx.optimal_cost:g}")
                b1_cap, b2_cap = cfg.b1_factor * ctx.optimal_cost, cfg.b2_factor * ctx.optimal_cost
                st.caption(f"How the result is decided: WIN = all stops delivered at cost <= {cfg.b1_factor:g} x {ctx.optimal_cost:g} = {b1_cap:g}; "
                           f"DRAW = delivered at cost <= {cfg.b2_factor:g} x = {b2_cap:g}; otherwise LOSS (stranded without fuel, over budget, or out of turns). "
                           f"This game: cost {res.cost:g}, {res.slips} slips. Every slip adds extra moves, so at slip 0.20 a win is rare "
                           "(try slip 0.0 or 0.05 in the sidebar; untick Rival present to see the effect of the rival alone).")
            else:
                st.info("Episode running ... outcome appears after the last turn.")
            st.caption(f"Episode computed in {secs:.1f} s. Slip probability {cfg.slip_probability:g}; rival {cfg.rival_type} depth {cfg.rival_depth}, max stay {cfg.rival_max_stay}.")

    if b2.button("Play", key="play"):
        for i in range(st.session_state["play_idx"], n + 1):
            st.session_state["play_idx"] = i
            frame(i)
            time.sleep(1.0 / speed)
    else:
        frame(st.session_state["play_idx"])


def tab_compare(cfg, ctx, p):
    c1, c2 = st.columns([3, 2])
    algos = c1.multiselect("Algorithms to run", U.ALGORITHMS, default=["UCS", "Greedy", "A*", "Weighted A*"], key="cmp_algos")
    all_h = c2.checkbox("Greedy / A* with all three heuristics", value=True, key="cmp_heur")
    st.caption("DLS and IDS hit the caps on the full problem (that is the finding: the solution is 54 moves deep); each capped run takes up to the time cap. BFS finishes, but it finds the fewest moves, not the cheapest route.")
    if st.button("Run comparison", key="cmp_run") or st.session_state.get("cmp_done"):
        st.session_state["cmp_done"] = True
        if not algos:
            st.warning("Pick at least one algorithm.")
            return
        t0 = time.perf_counter()
        with st.spinner("Running the algorithms ..."):
            rows = compare_cached(U.structural(cfg), tuple(algos), tuple(U.HEURISTICS) if all_h else (p["heuristic"],), p["weight"], p["dls_limit"], p["max_nodes"], p["max_seconds"])
        df = pd.DataFrame(rows)
        best = df.loc[df["status"] == "solved", "cost"].min()
        df["gap to best (%)"] = [None if pd.isna(c) or pd.isna(best) else round(100 * (c - best) / best, 2) for c in df["cost"]]
        stamped_table(df, f"Instance {C.INSTANCE.instance_id}, node cap {p['max_nodes']:,}, time cap {p['max_seconds']} s per run, identical for every algorithm")
        show_png(bars_png(json.dumps(rows, default=str)))
        st.caption(f"Comparison runtime: {time.perf_counter() - t0:.1f} s")
        if any(r["status"] != "solved" for r in rows):
            st.warning(f"Some runs {U.NOT_FINISHED}: the cap is part of the result, it is not tuned per algorithm.")


def _llm_pool(live):
    from src.llm.keypool import KeyPool, ModelPool
    from src.llm.run import models_from_env
    models = models_from_env()
    if live:
        return ModelPool(models, KeyPool.from_env(min_interval=2.5), mode="live")
    return ModelPool(models, None, mode="replay")


def tab_llm(cfg, ctx, p):
    from src.llm.agent import run_request
    from src.llm.evaluate import evaluate_run
    from src.llm.keypool import KeyPool, redact
    from src.llm.make_requests import load
    reqs = load()
    n_keys = len(KeyPool.from_env())
    live = False
    if n_keys:                                               # the live option exists only when keys are present (count only, never shown)
        live = st.checkbox(f"Use live Gemini instead of the recorded cache ({n_keys} key(s) found; uses quota)", value=False, key="llm_live")
    else:
        st.caption("Replay mode: answers come from the recorded cache (src/llm/cache); no key needed. No API key found, so live mode is not offered.")
    pick = st.selectbox("Recorded request (the 20 requests of the Part D evaluation)", ["(write my own)"] + [f"{r['id']}. {r['text']}" for r in reqs], key="llm_pick")
    default_text = "" if pick == "(write my own)" else pick.split(". ", 1)[1]
    text = st.text_area("Natural-language request", value=default_text, key=f"llm_text_{pick}", height=80)
    run_cfg = cfg if live else C.DEFAULT
    if not live and run_cfg != cfg:
        st.caption("Replay uses the instance's default settings (the cache was recorded with them); the sidebar settings apply to live mode.")
    validator_on = st.checkbox("Validator ON", value=True, key="llm_validator")
    if not st.button("Run dispatcher", key="llm_run"):
        st.caption("Press the button to run the request.")
        return
    if not text.strip():
        st.warning("Write a request or pick one.")
        return
    gold = next((r for r in reqs if r["text"] == text.strip()), None)
    request = gold or {"id": "ui:" + str(abs(hash(text)) % 10 ** 8), "text": text.strip()}
    with st.spinner("Running the Thought / Action / Observation loop ..."):
        rec = run_request(request, _llm_pool(live), validator_on, cfg=run_cfg)
    if rec.error:
        if "CacheMiss" in rec.error and not live:
            st.warning("This request was never recorded, so replay cannot answer it. Pick one of the 20 recorded requests"
                       + (", or tick the live option." if n_keys else "; live mode needs a Gemini key in .env."))
        else:
            st.error(redact(rec.error, KeyPool.from_env().values))
    for t in rec.trace:
        if t.get("action") is None:
            st.markdown(f"**Final answer:** {t['thought']}")
            continue
        with st.expander(f"Step {t['step']}: {t['action']['name']}", expanded=True):
            st.markdown(f"**Thought:** {t['thought'] or '(none)'}")
            st.markdown(f"**Action:** `{t['action']['name']}({json.dumps(t['action']['args'])})`")
            if t["validator"]["issues"]:
                st.markdown("**Validator:** " + ("BLOCKED" if t["validator"]["blocked"] else "would have blocked") + " - "
                            + "; ".join(f"{i['type']}: {i['message']}" for i in t["validator"]["issues"]))
            st.markdown("**Observation:**")
            st.json(t["observation"], expanded=False)
    if gold and not rec.error:                               # a recorded request has a known correct answer: say whether the model got it right
        ev = evaluate_run(gold, rec)
        found = "; ".join(f"{kind.replace('_', ' ')}: {detail}" for kind, detail in ev["events"])
        if ev["success"]:
            st.success("Checked against the correct answer: success." + (f" Noted: {found}" if found else ""))
        else:
            st.error(f"Checked against the correct answer: the model FAILED this request. {found}")
    plans = [t for t in rec.trace if t.get("action") and t["action"]["name"] == "plan_route" and not t["validator"]["blocked"]
             and isinstance(t.get("observation"), dict) and t["observation"].get("status") == "ok"]
    if plans:
        obs = plans[-1]["observation"]
        route = rec.session.routes[obs["route_id"]]
        c1, c2 = st.columns([3, 2])
        with c2:
            stamped_table(pd.DataFrame({"result": ["route", "algorithm", "cost", "fuel burned", "moves", "delivery order", "constraints applied"],
                                        "value": [obs["route_id"], obs["algorithm"], obs["cost"], obs["fuel_burn"], obs["moves"],
                                                  str(obs["delivery_order"]), json.dumps(obs["applied_constraints"])]}))
        with c1:
            show_png(grid_png(U.structural(run_cfg), tuple(route), None, None, None, None, f"Route {obs['route_id']} chosen by the dispatcher"))


def tab_report():
    """Saved tables and figures grouped by Part A to E with readable titles (files: report/tables, report/figures)."""
    tdir, fdir = ROOT / "report" / "tables", ROOT / "report" / "figures"
    part = st.radio("Part", list(RI.PARTS), format_func=lambda k: RI.PARTS[k], horizontal=True, key="rep_part")
    st.subheader("Tables")
    tabs_ = [e for e in RI.entries("tables", part) if (tdir / f"{e[1]}.md").exists()]
    if tabs_:
        _, stem = st.selectbox("Table", tabs_, format_func=lambda e: e[0], key=f"rep_table_{part}")
        text = (tdir / f"{stem}.md").read_text(encoding="utf-8")
        st.markdown(text.replace(f"**{C.stamp()}**", "", 1))     # the page banner already shows the stamp; the saved file keeps it
        csv = tdir / f"{stem}.csv"
        if csv.exists():
            with st.expander("Same table as data (CSV)"):
                st.dataframe(pd.read_csv(csv, comment="#"), width="stretch", hide_index=True)
    else:
        st.info("No saved tables for this Part yet: run `python run_all.py` (see the README) to create report/tables.")
    st.subheader("Figures")
    figs = [e for e in RI.entries("figures", part) if (fdir / f"{e[1]}.png").exists()]
    if figs:
        _, stem = st.selectbox("Figure", figs, format_func=lambda e: e[0], key=f"rep_fig_{part}")
        st.image(str(fdir / f"{stem}.png"), width="stretch")
    else:
        st.info("No saved figures for this Part yet (report/figures is regenerated by run_all.py).")


def overview():
    """First screen: the four names and CMS IDs, the instance facts, and one line per tab (text only, no new logic)."""
    banner()
    st.caption(f"Instance {C.INSTANCE.instance_id}: {C.INSTANCE.adversary} rival, slip {C.INSTANCE.slip_probability}. "
               "Change any setting in the sidebar and every tab reruns. The About tab explains the instance and each tab.")


def about():
    """The longer intro (instance facts and one line per tab), moved off the first screen into its own tab."""
    inst, cfg0 = C.INSTANCE, C.DEFAULT
    stops = ", ".join(f"({r}, {c})" for r, c in inst.stops)
    costs = ", ".join(f"{k} {v}" for k, v in inst.terrain_cost.items())
    st.markdown(
        f"**Assigned instance `{inst.instance_id}`** (regenerated from the four CMS IDs by `oel_instance.py`): "
        f"{inst.n}x{inst.n} grid, terrain cost {costs}, obstacle density {inst.obstacle_density}. "
        f"Depot (start) ({inst.start[0]}, {inst.start[1]}); {len(inst.stops)} delivery stops {stops}. "
        f"Rival: **{inst.adversary}**, search depth {inst.adversary_depth}. Slip probability **{inst.slip_probability}**. "
        f"Twists: **one-way streets** and **fuel limit with charging stations** (assigned), and "
        f"**fragile cargo with rough-terrain damage** (our own: fragile stop ({cfg0.fragile_stop[0]}, {cfg0.fragile_stop[1]}), "
        f"mud and ford cost x{cfg0.fragile_multiplier:g} until it is delivered). "
        "The sidebar changes any of these live and every tab reruns with the new values.")
    st.markdown(
        f"- **{TAB_PLAN}** (Parts A and B): the city, the planned route and its cost for the algorithm and heuristic chosen in the sidebar.\n"
        f"- **{TAB_PLAY}** (Part C): one stochastic episode with slips, replanning and the rival, played turn by turn.\n"
        f"- **{TAB_COMPARE}** (Part B): BFS, DLS, IDS, UCS, Greedy, A* and weighted A* side by side on nodes, time, memory and cost.\n"
        f"- **{TAB_LLM}** (Part D): the 20 natural-language requests answered by the LLM agent (replayed from the saved cache), with its Thought/Action/Observation trace.\n"
        f"- **{TAB_RESULTS}**: every saved table and figure of the report, grouped by Part A to E.\n"
        f"- **{TAB_ABOUT}**: this page.")


# ------------------------------------------------------------------ main
def main():
    st.title("Autonomous Delivery Agent under Uncertainty and Competition")
    p = sidebar_params()
    cfg = U.make_config(p)
    problems = U.param_problems(p)
    ctx, err = (None, None)
    if not problems:
        ctx, err = build_world(U.structural(cfg))
    overview()
    tabs = st.tabs(TAB_NAMES)
    for name, tab in zip(TAB_NAMES, tabs):
        with tab:
            if name == TAB_RESULTS:
                tab_report()
                continue
            if name == TAB_ABOUT:
                about()
                continue
            if problems:
                st.error("Cannot run with these settings: " + " ".join(problems))
                continue
            if err:
                st.error(f"Infeasible setting: {err}")
                continue
            {TAB_PLAN: tab_plan, TAB_PLAY: tab_play, TAB_COMPARE: tab_compare, TAB_LLM: tab_llm}[name](cfg, ctx, p)


main()

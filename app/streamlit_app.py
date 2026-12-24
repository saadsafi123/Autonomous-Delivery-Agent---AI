"""Part E: the Streamlit UI.   Run:  streamlit run app/streamlit_app.py

Thin on purpose: all computation lives in src/ui_backend.py (no streamlit there), the search code in src/search, the
simulator in src/sim.py, the dispatcher in src/llm. This file only draws widgets and calls those functions.
The city map is app/city_map.html: Python sends it a route or a recorded game, the page draws and plays it.
The group stamp (all four full names and CMS IDs, from config.stamp()) is shown in the sign above the tabs (so it is on every screen), under the map and inside every figure.
"""
from __future__ import annotations

import hashlib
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
TAB_HOW, TAB_ABOUT = "How it works", "About"
TAB_NAMES = [TAB_PLAN, TAB_PLAY, TAB_COMPARE, TAB_LLM, TAB_RESULTS, TAB_HOW, TAB_ABOUT]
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


@st.cache_data(show_spinner=False, max_entries=50)
def route_city(cfg, route, title):
    """The city map with a planned route (route None = map only)."""
    ctx, _ = U.get_context_safe(cfg)
    frames = U.route_frames(ctx.problem, list(route) if route else [cfg.start])
    return U.city_html(U.city_payload(cfg, ctx.problem, frames, title, route=route))


@st.cache_data(show_spinner=False, max_entries=50)
def fuel_png(cfg, route, capacity):
    ctx, _ = U.get_context_safe(U.structural(cfg))
    return U.fig_png(U.draw_fuel(ctx.problem, list(route), capacity))


@st.cache_data(show_spinner=False, max_entries=20)
def bars_png(rows_json):
    return U.fig_png(U.draw_bars(json.loads(rows_json)))


# ------------------------------------------------------------------ small helpers
CSS = """<style>
.block-container {padding-top: 1.6rem; max-width: 1500px;}
.sign {background: #00664b; color: #fff; border-radius: 14px; padding: 7px; margin-bottom: 0.4rem;}
.sign > div {border: 2px solid rgba(255,255,255,.9); border-radius: 9px; padding: 16px 24px;}
.sign .name {font-size: clamp(1.35rem, 2.5vw, 2.1rem); font-weight: 600; line-height: 1.15;}
.sign .team {margin-top: 8px; font-size: 1rem;}
.sign .facts {margin-top: 4px; font-size: .92rem; color: #d3ebe2;}
[data-testid="stMetric"] {background: #fff; border: 1px solid #d5dee0; border-radius: 10px; padding: 10px 14px;}
button[data-baseweb="tab"] p {font-size: 1.02rem;}
</style>"""


def banner():
    """The green road sign on top: the title, the group stamp (every full name and CMS ID, never truncated) and the instance."""
    inst = C.INSTANCE
    st.markdown(CSS + f"""<div class="sign"><div>
<div class="name">Autonomous Delivery Agent under Uncertainty and Competition</div>
<div class="team">{C.stamp()}</div>
<div class="facts">Instance {inst.instance_id}: {inst.n} x {inst.n} city, {len(inst.stops)} parcels, {inst.adversary} rival, slip {inst.slip_probability}</div>
</div></div>""", unsafe_allow_html=True)


def show_city(html, height=815):
    st.iframe(html, height=height)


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
    side = st.sidebar
    side.header("Settings")
    side.button("Reset to instance", on_click=reset_to_instance, key="reset", width="stretch", help="Back to the assigned instance and the default twist settings")
    sb = side.expander("Route search", expanded=True)
    sb.selectbox("Algorithm", U.ALGORITHMS, key="algorithm")
    sb.selectbox("Heuristic (Greedy, A*, weighted A*)", U.HEURISTICS, key="heuristic", disabled=st.session_state["algorithm"] not in U.USES_HEURISTIC)
    if st.session_state["algorithm"] == "Weighted A*":
        sb.slider("Weight w (f = g + w h)", 1.0, 5.0, step=0.5, key="weight")
    if st.session_state["algorithm"] == "DLS":
        sb.number_input("DLS depth limit", 1, 200, key="dls_limit")
    sb.number_input("Node cap (expansions)", 1_000, 5_000_000, step=10_000, key="max_nodes")
    sb.number_input("Time cap (seconds)", 1, 300, key="max_seconds")
    sb = side.expander("City and van", expanded=True)
    sb.slider("Slip probability", 0.0, 1.0, step=0.05, key="slip", help="How often the van slides to a wrong neighbouring cell")
    sb.toggle("One-way streets", key="one_way")
    sb.toggle("Fuel limit with charging stations", key="fuel")
    sb.number_input("Fuel capacity", 1, 2000, key="capacity", disabled=not st.session_state["fuel"])
    sb.toggle("Fragile cargo (rough-terrain damage)", key="fragile")
    sb.toggle("Return to depot after the last stop", key="return_to_depot")
    sb.multiselect("Delivery stops (free cells)", U.free_cells(), key="stops", format_func=lambda c: f"({c[0]}, {c[1]})")
    stops = st.session_state["stops"]
    if stops:
        if st.session_state["fragile_stop"] not in stops:
            st.session_state["fragile_stop"] = stops[0]
        sb.selectbox("Fragile stop", stops, key="fragile_stop", format_func=lambda c: f"({c[0]}, {c[1]})", disabled=not st.session_state["fragile"])
    sb = side.expander("Rival and game", expanded=True)
    sb.selectbox("Rival type", ["blocker"], key="rival_type")
    sb.number_input("Rival search depth (plies)", 1, 8, key="rival_depth")
    sb.number_input("Rival max stay (turns it may stand still)", 0, 20, key="rival_max_stay")
    sb.number_input("Seed / game number", 0, 10_000, key="seed", help="Another number gives another game")
    return {k: st.session_state[k] for k in d}


# ------------------------------------------------------------------ tabs
def tab_plan(cfg, ctx, p):
    t0 = time.perf_counter()
    with st.spinner(f"Running {p['algorithm']} ..."):
        res, row = plan_cached(U.structural(cfg), p["algorithm"], p["heuristic"], p["weight"], p["dls_limit"], p["max_nodes"], p["max_seconds"], p["memory"])
    wall = time.perf_counter() - t0
    name = p["algorithm"] + (f" with {p['heuristic'].split(' (')[0]} heuristic" if p["algorithm"] in U.USES_HEURISTIC else "")
    if res.solved:
        st.success(f"Solved: cost {row['cost']:g}, {row['moves']} moves with {name}")
    elif res.hit_cap:
        st.warning(f"{U.NOT_FINISHED}: {res.expanded:,} nodes expanded in {res.runtime:.1f} s. Raise the caps in the sidebar or pick another algorithm.")
    else:
        st.error(U.status_text(res))
    show_city(route_city(U.structural(cfg), tuple(res.path) if res.solved else None, f"Route by {p['algorithm']}" if res.solved else "No route found"))
    dash = lambda v: "-" if v is None else f"{v:,g}"
    for col, (label, value) in zip(st.columns(5), [("Nodes expanded", f"{res.expanded:,}"), ("Search time", f"{res.runtime:.2f} s"), ("Fuel burned", dash(row["fuel burned"])),
                                                  ("Lowest fuel", dash(row["lowest fuel on route"])), ("Delivery order", row["delivery order"])]):
        col.metric(label, value)
    c1, c2 = st.columns([3, 2])
    if res.solved and cfg.fuel_limit:
        with c1:
            show_png(fuel_png(U.structural(cfg), tuple(res.path), cfg.fuel_capacity))
    with c2.expander("All numbers of this search", expanded=True):
        stamped_table(pd.DataFrame({"metric": [k for k in row], "value": [("-" if v is None else str(v)) for v in row.values()]}),
                      "Search time is measured without the memory pass")
        st.caption(f"Runtime of this rerun: {wall:.2f} s (a repeat of the same settings is served from the cache; the search itself took {res.runtime:.2f} s).")


REASONS = {"delivered": "all parcels delivered", "over_budget": "the cost went over the budget", "stranded": "out of fuel, no station in reach", "timeout": "out of turns"}


AGENT_NOTES = pd.DataFrame([
    ("Which way it wants to go", "follows the A* route cell by cell", "aims at the next target of the A* route"),
    ("How it picks a move", "the next cell of the route", "Alpha-Beta search in a 7 x 7 window around the van"),
    ("Thinks about the rival's next move?", "no", "yes"),
    ("When the rival blocks the next cell", "waits until it is free", "compares waiting with going another way"),
    ("After a slip", "A* makes a new plan", "A* makes a new plan"),
], columns=["", "naive plan follower (simple)", "game agent (ours)"])


def agents_explained(cfg):
    """Closed section: the two agents side by side, and the saved 30-game result (read from the table, not typed)."""
    with st.expander("The two agents: what is the difference?"):
        st.markdown("**Naive plan follower:** \"The rival is on my next cell, so I wait.\"  \n"
                    "**Game agent:** \"If I go here, the rival may go there. Which move is best for me?\"")
        stamped_table(AGENT_NOTES.replace("7 x 7", f"{cfg.window_size} x {cfg.window_size}", regex=True))
        saved = ROOT / "report" / "tables" / "C_paired_outcomes.csv"
        if saved.exists():
            df = pd.read_csv(saved, comment="#")
            df = df[df["rival_max_stay"] == C.DEFAULT.rival_max_stay]
            df["result"] = df["p_win"].astype(str) + " / " + df["p_draw"].astype(str) + " / " + df["p_loss"].astype(str)
            table = df.pivot(index="slip", columns="agent", values="result")[["naive follower", "game agent"]].reset_index()
            st.markdown(f"**Which one is better?** Win / draw / loss in {int(df['n'].iloc[0])} games for each slip probability")
            stamped_table(table, "Saved result for the assigned instance (it does not follow the sidebar). Here each game is compared with the same game without the rival, "
                                 "so bad luck with slips is not blamed on the rival.")
            st.caption("Looking ahead did not help on this map: our game agent wins about as often as the simple one, but it loses more games. In narrow one-way streets there is often no way around the rival. At high slip most losses are an empty tank, for both agents.")


def tab_play(cfg, ctx, p):
    """One recorded game. Python plays the whole episode once; the map page steps through the recorded turns."""
    c0, c1, c2 = st.columns([2, 1, 3], vertical_alignment="bottom")
    agent_name = c0.selectbox("Agent", list(AGENTS), key="agent")
    with_rival = c1.toggle("Rival present", key="with_rival")
    c2.caption("Press Play on the map. Slips and the rival depend on the game number: change it in the sidebar for a different game.")
    res, rival0, secs = episode_cached(cfg, AGENTS[agent_name], p["seed"], with_rival)
    kind = res.outcome
    outcome = (kind, f"{kind.upper()}: {REASONS[res.reason]}. Cost {res.cost:g} (best possible without slips: {ctx.optimal_cost:g}).")
    show_city(U.city_html(U.city_payload(cfg, ctx.problem, U.episode_frames(cfg, res.trace, rival0), f"Game {p['seed']}: {agent_name}", game=True, outcome=outcome)))
    agents_explained(cfg)
    with st.expander("Final result and how it is decided"):
        for col, (label, value) in zip(st.columns(6), [("Result", kind.upper()), ("Cost", f"{res.cost:g}"), ("Turns", res.turns), ("Slips", res.slips),
                                                      ("Replans", res.replans), ("Waits", res.waits)]):
            col.metric(label, value)
        st.caption(f"How the result is decided: WIN = all stops delivered at cost <= {cfg.b1_factor:g} x {ctx.optimal_cost:g} = {cfg.b1_factor * ctx.optimal_cost:g}; "
                   f"DRAW = delivered at cost <= {cfg.b2_factor:g} x = {cfg.b2_factor * ctx.optimal_cost:g}; otherwise LOSS (out of fuel, over budget, or out of turns). "
                   "Every slip adds extra moves, so at slip 0.20 a win is rare (try slip 0.0 or 0.05 in the sidebar; turn off Rival present to see the effect of the rival alone).")
        st.caption(f"Game computed in {secs:.1f} s. Slip probability {cfg.slip_probability:g}; rival {cfg.rival_type} depth {cfg.rival_depth}, max stay {cfg.rival_max_stay}.")


def tab_compare(cfg, ctx, p):
    c1, c2 = st.columns([3, 2])
    algos = c1.multiselect("Algorithms to run", U.ALGORITHMS, default=["UCS", "Greedy", "A*", "Weighted A*"], key="cmp_algos")
    all_h = c2.checkbox("Greedy / A* with all three heuristics", value=True, key="cmp_heur")
    st.caption("DLS and IDS hit the caps on the full problem (that is the finding: the solution is 54 moves deep); each capped run takes up to the time cap. BFS finishes, but it finds the fewest moves, not the cheapest route.")
    with st.expander("How to read this comparison"):
        st.markdown("Every algorithm solves the same problem under the same limits, so the rows can be compared directly.\n"
                    "- **status:** solved, or not finished within the limit.\n"
                    "- **cost:** total cost of the route. Lower is better.\n"
                    "- **gap to best (%):** how much more expensive the route is than the cheapest one in this table. 0 = cheapest.\n"
                    "- **nodes expanded:** how many states the algorithm examined. Fewer = less work.\n"
                    "- **time and memory:** what the search needed on this computer. Time changes a little on every run.\n\n"
                    "Compare the cost first, then the nodes expanded. A good algorithm finds the cheapest route with few nodes.")
    if st.button("Run comparison", key="cmp_run", type="primary") or st.session_state.get("cmp_done"):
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


def llm_explained():
    """Closed section: the working steps of the dispatcher, its tools, and how to read the result."""
    from src.llm.agent import MAX_STEPS
    with st.expander("How the LLM dispatcher works"):
        st.markdown("The dispatcher is a tool-calling LLM agent. The LLM (Gemini) interprets the request; every route, cost and fuel value is computed by our own planner from Part B.")
        st.markdown(
            "1. **Request:** the user enters a delivery request in natural language, for example \"Deliver stop 3 first\".\n"
            "2. **Thought:** Gemini receives the request with the instance facts (stops, terrain costs, available tools) and decides what is needed.\n"
            "3. **Action:** Gemini selects a tool and generates its arguments, for example `plan_route(stop_order=[3])`.\n"
            "4. **Validation:** the validator checks the tool name and arguments against the instance. Invalid arguments are rejected before execution, and the reason is returned to Gemini for correction.\n"
            "5. **Execution:** our tool runs. `plan_route` searches with A* (or the requested algorithm) under the one-way, fuel and fragile-cargo rules and the constraints of the request.\n"
            "6. **Observation:** the result (route, cost, fuel, delivery order, or the reason why no route exists) is returned to Gemini.\n"
            f"7. **Repeat or finish:** Gemini calls another tool or gives the final answer. The loop is limited to {MAX_STEPS} steps.")
        st.markdown("**Mapping to the Sense-Reason-Act cycle (Lab 3):** Sense = request and Observation, Reason = Thought, Act = Action.")
        stamped_table(pd.DataFrame([
            ("plan_route", "plans a route with a Part B algorithm", "algorithm, stop_order, avoid_terrains, max_fuel, forbidden_cells"),
            ("simulate", "executes a route in the stochastic simulator with slips", "route_id, slip_probability, seed"),
            ("check_fragile_exposure", "custom tool for our third twist: rough cells crossed and damage cost", "route_id"),
        ], columns=["tool", "purpose", "arguments"]))
        st.markdown("**Evaluation:** each of the 20 test requests is compared with its known correct result. "
                    ":green[Green] = correct, :blue[blue] = correct with a remark (such as an unnecessary tool call), :orange[yellow] = argument rejected by the validator, :red[red] = LLM error.")
        st.markdown("**Execution modes:** in replay mode the recorded Gemini responses are reused, while the validator and all tools run again. In live mode Gemini is called through its API.")


def tab_llm(cfg, ctx, p):
    from src.llm.agent import run_request
    from src.llm.evaluate import evaluate_run
    from src.llm.keypool import KeyPool, redact
    from src.llm.make_requests import load
    st.markdown("Enter a delivery request in natural language. The LLM (**Gemini**) interprets it and calls our tools; **our own planner** computes the route.")
    llm_explained()
    reqs = load()
    n_keys = len(KeyPool.from_env())
    live = False
    if n_keys:                                               # the live option exists only when keys are present (count only, never shown)
        live = st.checkbox(f"Use live Gemini (needs internet and uses the free quota; {n_keys} key(s) found)", value=False, key="llm_live")
    else:
        st.caption("Saved answers only: no API key was found, so live Gemini is not offered.")
    own = "(write my own sentence)"
    pick = st.selectbox("Choose one of the 20 recorded requests", [f"{r['id']}. {r['text']}" for r in reqs] + [own], key="llm_pick")
    text = st.text_area("Request", value="" if pick == own else pick.split(". ", 1)[1], key=f"llm_text_{pick}", height=80)
    if pick == own and not live:
        st.caption("Your own sentence has no saved answer: tick \"Use live Gemini\" above.")
    run_cfg = cfg if live else C.DEFAULT
    if not live and run_cfg != cfg:
        st.caption("Saved answers belong to the assigned map and settings, so changes in the sidebar are not used here. Live mode uses them.")
    validator_on = st.checkbox("Validator ON (check Gemini's inputs before a tool runs)", value=True, key="llm_validator")
    if not st.button("Run dispatcher", key="llm_run", type="primary"):
        st.caption("Press the button to run the request.")
        return
    if not text.strip():
        st.warning("Write a request or pick one.")
        return
    gold = next((r for r in reqs if r["text"] == text.strip()), None)
    request = gold or {"id": "ui:" + hashlib.sha256(text.strip().encode("utf-8")).hexdigest()[:8], "text": text.strip()}      # stable id: a live answer can be replayed later
    with st.spinner("Gemini and our tools are working on the request ..."):
        rec = run_request(request, _llm_pool(live), validator_on, cfg=run_cfg)
    if rec.error:
        if "CacheMiss" in rec.error and not live:
            st.warning("There is no saved Gemini answer for this. Pick one of the 20 recorded requests"
                       + (", or tick \"Use live Gemini\"." if n_keys else "; live mode needs a Gemini key in .env."))
        else:
            st.error("Gemini could not be reached, so there is no answer. This is a connection or quota problem, not a planning mistake. Details: " + redact(rec.error, KeyPool.from_env().values))
    st.chat_message("user", avatar=":material/person:").markdown(text.strip())
    reply = st.chat_message("assistant", avatar=":material/local_shipping:")
    for t in rec.trace:
        if t.get("action") is None:
            reply.markdown(f"**Final answer from Gemini:** {t['thought']}")
            continue
        with reply.expander(f"Step {t['step']}: {t['action']['name']}", expanded=True):
            st.markdown(f"**Thought (Gemini):** {t['thought'].removeprefix('Thought:').strip() or 'no written thought in this step'}")
            st.markdown(f"**Action (Gemini calls our tool):** `{t['action']['name']}({json.dumps(t['action']['args'])})`")
            sentence = U.tool_sentence(t["action"]["name"], t["observation"])
            if t["validator"]["blocked"]:
                st.warning(sentence)
            else:
                st.markdown(f"**Observation (our tool answers):** {sentence}")
                if t["validator"]["issues"]:
                    st.warning("The validator is off, so this wrong input was not stopped: " + "; ".join(i["message"] for i in t["validator"]["issues"]))
            with st.popover("Raw tool result"):
                st.json(t["observation"])
    if gold and not rec.error and run_cfg == C.DEFAULT:      # a recorded request has a known correct answer: say whether the model got it right
        ev = evaluate_run(gold, rec)
        notes = "\n".join(f"- {U.event_sentence(kind, detail)}" for kind, detail in ev["events"])
        if ev["success"]:
            st.success("Correct: Gemini's answer matches the known right answer.")
            if notes:
                st.info("Note:\n" + notes)
        else:
            st.error("Gemini made a mistake in this request:\n" + notes)
    elif not rec.error:
        st.info("There is no answer key for this request and these settings, so the app cannot mark it right or wrong. Compare your sentence with the rules in the Observation: they should be the same.")
    plans = [t for t in rec.trace if t.get("action") and t["action"]["name"] == "plan_route" and not t["validator"]["blocked"]
             and isinstance(t.get("observation"), dict) and t["observation"].get("status") == "ok"]
    if plans:
        obs = plans[-1]["observation"]
        route = rec.session.routes[obs["route_id"]]
        show_city(route_city(U.structural(run_cfg), tuple(route), f"Route {obs['route_id']} chosen by the dispatcher"))
        with st.expander("Numbers of this route"):
            stamped_table(pd.DataFrame({"result": ["route", "algorithm", "cost", "fuel burned", "moves", "delivery order", "constraints applied"],
                                        "value": [obs["route_id"], obs["algorithm"], obs["cost"], obs["fuel_burn"], obs["moves"],
                                                  str(obs["delivery_order"]), json.dumps(obs["applied_constraints"])]}))


ALGORITHM_NOTES = pd.DataFrame([
    ("BFS", "fewest moves from the start", "no, only the fewest moves", "ignores road, mud and water costs"),
    ("DLS", "goes deep, stops at a move limit", "no", "the limit may be wrong; repeats states"),
    ("IDS", "DLS with limit 0, 1, 2, 3 ...", "no, only the fewest moves", "repeats much work, but needs very little memory"),
    ("UCS", "smallest g (cost already paid)", "yes", "searches in every direction"),
    ("Greedy", "smallest h (guess of the cost left)", "no", "forgets the cost already paid"),
    ("A*", "smallest g + h", "yes, if h never guesses too high", "needs a good h and much memory"),
    ("Weighted A*", "smallest g + w x h", "not always", "faster, but may miss the cheapest route"),
], columns=["algorithm", "which state it takes next", "finds the cheapest route?", "weak point"])


@st.cache_data(show_spinner=False, max_entries=20)
def heuristic_cached(cfg, route):
    """(our h taken apart at every turn, the chart as PNG)."""
    ctx, _ = U.get_context_safe(cfg)
    steps = U.heuristic_steps(ctx.problem, list(route))
    return steps, U.fig_png(U.draw_heuristic(steps))


def heuristic_sentences(s):
    """One turn of heuristic_steps in plain words, with its real numbers."""
    if not s["todo"]:
        return f"Every parcel is delivered. The cost left is the way back to the depot: **{s['h']:g}**." if s["h"] else "Every parcel is delivered, nothing is left to pay, so **h = 0**."
    (near, near_to), (far, far_to) = s["nearest"], s["farthest"]
    links = " + ".join(f"{w:g} ({a} and {b})" for a, b, w in s["links"])
    gap = s["left"] - s["h"]
    return (f"1. **Nearest** = {near:g}: the real cheapest cost from here to {near_to}, the closest parcel still waiting.\n"
            f"2. **Tree** = {s['tree']:g}: " + (f"the cheapest links that join the places still to visit: {links}.\n" if links else "only one parcel is left, so there is nothing to join.\n")
            + f"3. **Farthest** = {far:g}: the real cheapest cost from here to {far_to}, the farthest place still to visit.\n"
            f"4. **h** = the bigger of ({near:g} + {s['tree']:g} = {near + s['tree']:g}) and {far:g} = **{s['h']:g}**.\n"
            f"5. The true cost left is {s['left']:g}, so " + (f"our guess is {gap:g} too low. Too low is safe, too high is not." if gap else "our guess is exactly right here."))


@st.fragment
def heuristic_by_turn(steps):
    """The slider reruns only this block, not the whole page."""
    turn = st.slider("Turn on the A* route", 0, len(steps) - 1, 0, key=f"how_turn_{len(steps)}", help="Move it to see h change while the van drives")
    s = steps[turn]
    st.markdown(f"**Turn {turn}:** the van is at ({s['cell'][0]}, {s['cell'][1]}). Delivered: {', '.join(s['done']) or 'nothing yet'}. Still waiting: {', '.join(s['todo']) or 'nothing'}.")
    value = lambda pair: "-" if pair is None else f"{pair[0]:g}"
    for col, (label, v) in zip(st.columns(5), [("Nearest", value(s["nearest"])), ("Tree", f"{s['tree']:g}"), ("Farthest", value(s["farthest"])),
                                              ("Our guess h", f"{s['h']:g}"), ("True cost left", f"{s['left']:g}")]):
        col.metric(label, v)
    st.markdown(heuristic_sentences(s))


def tab_how(cfg, ctx, p):
    """Our own heuristic in plain words with the numbers of the current route; the chart and tables open on a click."""
    st.subheader("Our own heuristic")
    st.markdown("A heuristic **h** is a guess of the **cost still left**. A* uses it to search towards the parcels and not in every direction. "
                "The rule: h must **never be higher than the true cost left**, or A* could miss the cheapest route.")
    st.markdown("**h = the bigger of (nearest + tree) and (farthest)**")
    res, _ = plan_cached(U.structural(cfg), "A*", U.HEURISTICS[0], p["weight"], p["dls_limit"], p["max_nodes"], p["max_seconds"], p["memory"])
    if res.solved:
        steps, chart = heuristic_cached(U.structural(cfg), tuple(res.path))
        heuristic_by_turn(steps)
    else:
        st.warning(f"The example needs an A* route, and A* gave: {U.status_text(res)}. Raise the caps in the sidebar.")
    c1, c2 = st.columns(2)
    c1.markdown("**Why it never guesses too high**\n"
                "1. The van must reach some parcel first. That costs at least **nearest**.\n"
                "2. Then it must visit the others. That costs at least the **tree**, the cheapest way to join them.\n"
                "3. It must also reach the **farthest** place, so the cost is at least that.\n"
                "4. We ignore the fuel limit and the fragile extra cost. Both can only make the real trip more expensive.\n\n"
                "Every part is safe, so the bigger one is safe too.")
    c2.markdown("**How it differs from the textbook**\n"
                "- The textbook counts rows and columns (Manhattan distance) and imagines every cell is a road.\n"
                "- Ours uses the real cheapest cost, with terrain, walls and one-way streets. We calculate it once with our own Dijkstra.\n"
                "- Ours also counts the trip between the parcels that are still waiting.")
    if res.solved:
        with st.expander("Chart: our guess h and the true cost left at every turn"):
            show_png(chart)
    runs, checks = ROOT / "report" / "tables" / "B_heuristic_astar_runs.csv", ROOT / "report" / "tables" / "B_heuristic_admissibility_checks.csv"
    if runs.exists() and checks.exists():
        box = st.expander("Results: did our heuristic help?")
        box.markdown("The closer h is to the true cost, the fewer states A* explores.")
        df = pd.read_csv(runs, comment="#")[["heuristic", "h_at_start", "expanded", "cost"]]
        with box:
            stamped_table(df.rename(columns={"h_at_start": "h at the start", "expanded": "nodes expanded"}), "Saved result for the assigned instance (it does not follow the sidebar). For live numbers use the Algorithm comparison tab.")
        own = pd.read_csv(checks, comment="#").iloc[0]
        box.caption(f"Checked by computer: {int(own['states']):,} states, {int(own['admissibility_violations'])} guesses too high; "
                   f"{int(own['edges']):,} moves, {int(own['consistency_violations'])} where h dropped by more than the cost of the move.")
    with st.expander("The search algorithms, one line each"):
        st.markdown("They all explore states (**position, delivered parcels, fuel**). The difference is which state they take next.")
        stamped_table(ALGORITHM_NOTES)


def saved_table(stem):
    """The text of one saved table; the page banner already shows the stamp, the saved file keeps it."""
    text = (ROOT / "report" / "tables" / f"{stem}.md").read_text(encoding="utf-8")
    return text.replace(f"**{C.stamp()}**", "", 1).replace(C.stamp(), "", 1) if text.startswith((C.stamp(), "**" + C.stamp())) else text


def tab_report():
    """The key results as questions with their finding; every other saved table and figure in one closed section."""
    tdir, fdir = ROOT / "report" / "tables", ROOT / "report" / "figures"
    st.markdown(f"**The {len(RI.KEY_RESULTS)} key results.** Click a question to see the finding, the figure and the table. They were produced by `python run_all.py` and saved.")
    for part, name in RI.PARTS.items():
        st.markdown(f"##### {name}")
        for number, (p, question, finding, how, stem, _) in enumerate(RI.KEY_RESULTS, start=1):
            if p != part or not (tdir / f"{stem}.md").exists():
                continue
            with st.expander(f"{number}. {question}"):
                st.markdown(f"**Finding:** {finding}")
                st.markdown(f"**How to read it:** {how}")
                if (fdir / f"{stem}.png").exists():
                    st.image(str(fdir / f"{stem}.png"), width=900)
                with st.expander("Full table"):
                    st.markdown(saved_table(stem))
    st.divider()
    with st.expander(f"All saved results ({len(RI.TABLES)} tables, {len(RI.FIGURES)} figures)"):
        all_results(tdir, fdir)


def all_results(tdir, fdir):
    """Every saved table and figure, grouped by Part A to E with readable titles (files: report/tables, report/figures)."""
    part = st.radio("Part", list(RI.PARTS), format_func=lambda k: RI.PARTS[k], horizontal=True, key="rep_part")
    st.subheader("Tables")
    tabs_ = [e for e in RI.entries("tables", part) if (tdir / f"{e[1]}.md").exists()]
    if tabs_:
        _, stem = st.selectbox("Table", tabs_, format_func=lambda e: e[0], key=f"rep_table_{part}")
        st.markdown(saved_table(stem))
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
        f"- **{TAB_HOW}** (Part B): our own heuristic taken apart with live numbers, and every algorithm in one line.\n"
        f"- **{TAB_ABOUT}**: this page.")


# ------------------------------------------------------------------ main
def main():
    banner()
    p = sidebar_params()
    cfg = U.make_config(p)
    problems = U.param_problems(p)
    ctx, err = (None, None)
    if not problems:
        ctx, err = build_world(U.structural(cfg))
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
            {TAB_PLAN: tab_plan, TAB_PLAY: tab_play, TAB_COMPARE: tab_compare, TAB_LLM: tab_llm, TAB_HOW: tab_how}[name](cfg, ctx, p)


main()

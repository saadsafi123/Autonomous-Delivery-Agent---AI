"""Control tower dashboard:  streamlit run app/control_tower.py

Tabs: Overview, Map & routes, Schedule, Risk, Rival, Day simulation, Dispatcher, Saved results. Everything is computed by the project modules; this file
only draws. The group stamp is on top of every screen and inside every figure.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

from src import config as C  # noqa: E402
from src.project import api, city, parcels as P  # noqa: E402
from src.project.csp import backtracking as BT, experiments as CX, min_conflicts as MC  # noqa: E402
from src.project.csp.checker import check, replay  # noqa: E402
from src.project.csp.model import daily_instance, evaluate_vehicle, items_by_vehicle  # noqa: E402
from src.project.fleet.day_sim import SETUPS, Setup, run_day  # noqa: E402
from src.project.instance import PROJECT, Disruption  # noqa: E402
from src.project.plots import VEHICLE_COLOURS, base_map, draw_parcels, legend_handles  # noqa: E402
from src.project.risk import exact, risk_costs, world_sim as W  # noqa: E402

st.set_page_config(page_title="Control tower", layout="wide")


def show(fig):
    """Every figure carries the stamp."""
    fig.tight_layout(rect=(0, 0.25 / fig.get_figheight(), 1, 1))       # keep a quarter of an inch free for the stamp
    fig.text(0.5, 0.005, C.stamp(), ha="center", fontsize=6)
    st.pyplot(fig, width="stretch")
    plt.close(fig)


# ---------------------------------------------------------------- cached work
@st.cache_resource(show_spinner="Solving the schedule ...")
def schedule(day, pcfg):
    inst = daily_instance(day, pcfg)
    r = BT.solve(inst, near=True, max_assignments=5000, max_seconds=30)
    if r.assignment is None:
        r = MC.solve(inst, max_steps=5000, max_seconds=30)
    return inst, r


@st.cache_resource(show_spinner="Simulating the day ...")
def simulate(day, setup, pcfg):
    return run_day(day, setup, pcfg, trace=True)


@st.cache_resource(show_spinner="Playing the game ...")
def game(g, kind, slip):
    from src.project.rival.drive import TUNED, play_drive
    from src.project.rival.experiments import make_game
    a, b, rival, model = make_game("ui", g)
    log = []
    van, drv = play_drive(C.DEFAULT.with_(**TUNED), a, b, rival, C.derived_rng(f"project:ui:{g}"), use_game=kind.startswith("Alpha"), model=model, slip=slip, log=log)
    return a, b, rival, log, van, drv


# ---------------------------------------------------------------- sidebar: the live parameters
st.sidebar.header("Settings")
day = st.sidebar.number_input("Simulated day", 0, 60, 0)
name = st.sidebar.radio("Configuration", list(SETUPS), index=2, help="C0 = OEL planner only, C1 = + CSP schedule, C2 = + risk-aware costs")
slip = st.sidebar.slider("Slip probability", 0.0, 0.5, C.DEFAULT.slip_probability, 0.05)
lam = st.sidebar.slider("Risk factor (lambda)", 0.0, 4.0, float(PROJECT.risk_lambda), 0.01)
bays = st.sidebar.number_input("Depot bays", 1, 3, PROJECT.charging_bays)
cap = st.sidebar.number_input("Vehicle capacity", 2, 8, PROJECT.vehicle_capacity)
pcfg = PROJECT.with_(risk_lambda=lam, charging_bays=int(bays), vehicle_capacity=int(cap), oel=C.DEFAULT.with_(slip_probability=slip))
ev = st.sidebar.multiselect("Disruptions", [d.kind for d in PROJECT.disruptions], [d.kind for d in PROJECT.disruptions])
down = st.sidebar.selectbox("Vehicle that breaks down", range(PROJECT.fleet_size), index=PROJECT.disruption("vehicle_breakdown").target)
pcfg = pcfg.with_(disruptions=tuple(Disruption(d.slot, d.kind, int(down) if d.kind == "vehicle_breakdown" else d.target) for d in PROJECT.disruptions if d.kind in ev))
setup = Setup(**{**SETUPS[name].__dict__, "disruptions": bool(ev)})

st.title("Smart City Delivery Control Tower")
st.info(C.stamp())
TABS = ["Overview", "Map & routes", "Schedule", "Risk", "Rival", "Day simulation", "Dispatcher", "Saved results"]
asked = st.query_params.get("tab", "0")                       # a link such as ?tab=5 opens a tab directly (demo, screenshots)
tabs = st.tabs(TABS, default=TABS[int(asked)] if asked.isdigit() and int(asked) < len(TABS) else TABS[0])

# ---------------------------------------------------------------- overview
with tabs[0]:
    c1, c2 = st.columns(2)
    c1.subheader("Our instance")
    c1.dataframe(pd.DataFrame([("City", f"{C.INSTANCE.instance_id}, {C.INSTANCE.n}x{C.INSTANCE.n}"), ("Depot", str(pcfg.depot)), ("Fleet", f"{pcfg.fleet_size} vans, {pcfg.vehicle_capacity} parcels each"),
                               *[(f"V{v} carries", ", ".join(k)) for v, k in enumerate(pcfg.vehicle_capabilities)], ("Parcels per day", str(pcfg.parcels_per_day)),
                               ("Day", f"{pcfg.horizon_slots} slots, windows of {pcfg.window_width}"), ("Rival", f"{C.DEFAULT.rival_type}, search depth {C.DEFAULT.rival_depth}"),
                               ("Slip probability", str(slip)), ("Risk factor", str(lam))], columns=["setting", "value"]), hide_index=True, height=38 + 35 * (9 + pcfg.fleet_size))
    c2.subheader("How a day works")
    c2.markdown("1. **Schedule**: the CSP gives every parcel a van and a slot.\n2. **Risk**: the Bayesian network turns weather, rush hour and events into P(delay) per zone; C2 prices roads with it.\n"
                "3. **Driving**: vans slip, refuel and dodge the rival with Alpha-Beta search.\n4. **Disruptions**: road closure, breakdown, rival swarm. The rest of the day is scheduled again.\n"
                "5. **Dispatcher**: ask in plain language; every tool call is checked first.")
    for w in pcfg.validate():
        c2.error(w)

# ---------------------------------------------------------------- map and routes / schedule
inst, sol = schedule(int(day), pcfg)
with tabs[1]:
    c1, c2 = st.columns([3, 1])
    pick = c2.multiselect("Vans", range(pcfg.fleet_size), list(range(pcfg.fleet_size)), format_func=lambda v: f"V{v}")
    c2.caption("Planned trips of the morning schedule. Drives go through charging stations when the tank requires it.")
    part = {p: v for p, v in (sol.assignment or {}).items() if v[0] in pick}
    with c1:
        show(CX.routes_figure(inst, part, f"Planned trips, day {day}"))
with tabs[2]:
    chk = check(inst, sol.assignment) if sol.assignment else None
    c = st.columns([1.6, 1, 1, 1, 1])
    c[0].metric("Solver", "Backtracking" if sol.method.startswith("BT") else "Min-conflicts", help=sol.method)
    c[1].metric("Assignments tried", sol.stats.assignments)
    c[2].metric("Run time", f"{sol.stats.seconds:.2f} s")
    c[3].metric("Rules broken", len(chk.violations) if chk else "-")
    c[4].metric("Trips", chk.trips if chk else "-")
    if chk and chk.valid:
        show(CX.gantt_figure(inst, sol.assignment, f"Morning schedule, day {day} (hatched = reload at the depot bay)"))
        st.dataframe(CX.schedule_table(inst, sol.assignment), hide_index=True)
        st.caption("Independent replay on the raw map: " + ("no problem found" if not replay(inst, sol.assignment) else "problems found"))
    else:
        st.warning("No schedule keeps every rule with these settings. Broken rules: " + (str(chk.by_rule()) if chk else sol.stats.status))
    with st.expander("The constraints"):
        st.table(CX.constraints_table())

# ---------------------------------------------------------------- risk
with tabs[3]:
    cond = risk_costs.day_conditions(int(day), pcfg.horizon_slots, pcfg.seed_tag)
    slot = st.slider("Slot", 0, pcfg.horizon_slots - 1, 8, key="risk_slot")
    c1, c2 = st.columns([3, 2])
    pid = c2.selectbox("Parcel to drive to", [p.pid for p in inst.parcels])
    dest = inst.by_pid[pid].dest
    m = api.CostModel(risk=risk_costs.risk_layer(cond, slot, pcfg))
    plain, aware = api.leg(pcfg.depot, dest), api.leg(pcfg.depot, dest, model=m)
    fig, ax = plt.subplots(figsize=(7.6, 7.4))
    base_map(ax, show_segments=False)
    for z in city.zones():
        q, size = cond.p_delay(z, slot), city.ZONE_SIZE
        ax.add_patch(plt.Rectangle((z[1] * size - 0.5, z[0] * size - 0.5), size, size, fc="red", ec="black", lw=0.5, alpha=0.05 + 0.5 * q, zorder=3))
        ax.text(z[1] * size, z[0] * size + 0.4, f"{q:.2f}", fontsize=7, weight="bold", zorder=9)
    for lg, model, col, lab in ((plain, api.PLAIN, "#1f4e9c", "plain"), (aware, m, "#d62728", "risk-aware")):
        cells = lg.cells(pcfg.depot, dest, model)
        ax.plot([x[1] for x in cells], [x[0] for x in cells], color=col, lw=3, alpha=0.8, zorder=6, label=f"{lab} (travel {lg.burn:g})")
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.04), ncol=2, fontsize=8)
    ax.set_title(f"P(delay) per zone, day {day}, slot {slot} (weather {W.STATES['weather'][cond.weather]}, rush hour {W.STATES['rush_hour'][cond.rush[slot]]})", fontsize=9)
    with c1:
        show(fig)
    c2.dataframe(pd.DataFrame([(d, f"{100 * cond.district_p_delay(d, slot):.0f} %") for d in city.DISTRICTS], columns=["district", "P(delay)"]), hide_index=True)
    c2.subheader("Ask the network")
    target = c2.selectbox("Probability of", W.NODES, index=5)
    evidence = {n: v for n in W.NODES if n != target for v in [c2.selectbox(f"given {n}", ["unknown", *W.STATES[n]], key=f"ev_{n}")] if v != "unknown"}
    c2.dataframe(pd.DataFrame([(s_, round(v, 4)) for s_, v in exact.engine().query(target, evidence).items()], columns=[target, "exact probability"]), hide_index=True)
    with st.expander("The network and its tables"):
        from src.project.risk.experiments import cpt_table, network_figure
        from src.project.risk.network import learned
        show(network_figure(learned()))
        st.dataframe(cpt_table(learned()), hide_index=True)

# ---------------------------------------------------------------- rival
with tabs[4]:
    c1, c2 = st.columns([3, 1])
    g = c2.number_input("Game", 0, 200, 0)
    kind = c2.radio("Our driver", ["Alpha-Beta (7x7 window)", "Follower (waits when blocked)"])
    a, b, r0, log, van, drv = game(int(g), kind, slip)
    t = c2.slider("Turn", 1, max(2, len(log)), max(2, len(log)))
    seen = log[:t]
    fig, ax = plt.subplots(figsize=(7.6, 7.4))
    base_map(ax, show_segments=False)
    ax.plot([a[1]] + [x[0][1] for x in seen], [a[0]] + [x[0][0] for x in seen], color="#e67e22", lw=2.5, zorder=6)
    (r, k), h = seen[-1][0], C.DEFAULT.window_size
    ax.add_patch(plt.Rectangle((k - h / 2, r - h / 2), h, h, fill=False, ec="#3498db", lw=1.5, zorder=9))
    ax.scatter([k], [r], s=150, c="#3498db", edgecolors="black", zorder=10)
    if seen[-1][1]:
        ax.scatter([seen[-1][1][1]], [seen[-1][1][0]], s=190, marker="X", c="#c0392b", edgecolors="white", zorder=11)
    ax.scatter([b[1]], [b[0]], s=300, marker="*", c="#8e44ad", edgecolors="black", zorder=8)
    ax.set_title(f"Game {g}, turn {t}: van (blue, with its search window), rival (red X), goal (star)", fontsize=9)
    with c1:
        show(fig)
    c2.metric("Cost so far", f"{seen[-1][3]:.0f}", help=f"slip-free plan {api.leg(a, b).cost:g}")
    c2.metric("Interceptions (whole game)", van.interceptions)
    c2.write(f"This turn: **{seen[-1][2]}**. Slips {van.slips}, waits {van.waits}, replans {drv.replans}, nodes searched {drv.nodes}.")

# ---------------------------------------------------------------- the day
with tabs[5]:
    res = simulate(int(day), setup, pcfg)
    c = st.columns(6)
    for col, (lab, v) in zip(c, [("On time", f"{100 * res.on_time_rate:.0f} %"), ("Delivered", f"{len(res.delivered)}/{len(res.parcels)}"), ("Route cost", f"{res.route_cost:.0f}"),
                                 ("Interceptions", res.interceptions), ("Reschedules", res.reschedules), ("No van can carry", len(res.unservable))]):
        col.metric(lab, v)
    last = max((x[0] for x in res.trace), default=1) / res.slot
    now = st.slider("Time (slots)", 0.0, float(round(last + 0.05, 1)), 4.5 if last > 4.5 else 1.0, 0.1)
    c1, c2 = st.columns([3, 2])
    fig, ax = plt.subplots(figsize=(7.6, 7.4))
    closure = next((d for d in pcfg.disruptions if d.kind == "road_closure"), None)
    base_map(ax, closed=city.segment_cells(closure.target) if closure and now >= closure.slot else frozenset())
    draw_parcels(ax, [p for p in res.parcels if res.delivered.get(p.pid, 1e18) > now * res.slot], label_ids=True)
    past = [x for x in res.trace if x[0] <= now * res.slot]
    for v in range(pcfg.fleet_size):
        mine = [x for x in past if x[1] == v]
        if mine:
            trail = [x[2] for x in mine if x[0] > (now - 1) * res.slot]
            ax.plot([q[1] for q in trail], [q[0] for q in trail], color=VEHICLE_COLOURS[v], lw=2.2, alpha=0.8, zorder=5)
            q = mine[-1][2]
            ax.scatter([q[1]], [q[0]], s=170, c=VEHICLE_COLOURS[v], edgecolors="black", zorder=12)
            ax.text(q[1], q[0], str(v), ha="center", va="center", color="white", fontsize=8, weight="bold", zorder=13)
    if past and past[-1][5]:
        ax.scatter([past[-1][5][1]], [past[-1][5][0]], s=190, marker="X", c="#c0392b", edgecolors="white", zorder=12)
    ax.legend(handles=legend_handles(), loc="upper center", bbox_to_anchor=(0.5, -0.03), ncol=4, fontsize=6, frameon=False)
    ax.set_title(f"Day {day}, {setup.name}, slot {now:.1f}: vans with their last slot of driving, open parcels, rival", fontsize=9)
    with c1:
        show(fig)
    c2.dataframe(pd.DataFrame([(f"{t_ / res.slot:.2f}", e) for t_, e in res.events if t_ <= now * res.slot][::-1], columns=["slot", "event (newest first)"]), hide_index=True, height=620)

# ---------------------------------------------------------------- dispatcher
with tabs[6]:
    from src.project.dispatcher import tools as T
    from src.project.dispatcher.agent import FREE_CACHE_DIR, make_pool, run_request
    from src.project.dispatcher.run import PROBES, REQUESTS, evaluate
    st.caption(f"The dispatcher works on simulated day {T.DAY} (storm) of our original instance. Test requests replay saved answers and need no key.")
    mode = st.radio("Request", ["Test request (replay)", "My own request (live Gemini)"], horizontal=True)
    on = st.toggle("Validator: check every tool call first", True)
    rec = req = None
    if mode.startswith("Test"):
        req = st.selectbox("Choose", REQUESTS + PROBES, format_func=lambda q: f"{q['id']}: {q['text']}")
        rec = run_request(req, make_pool(False), on)
    else:
        text = st.text_input("Ask the control tower", "Is the east corridor risky in slot 8?")
        if st.button("Send"):
            pool = make_pool(True, FREE_CACHE_DIR)
            if not len(pool.keypool):
                st.warning("No Gemini key found in .env.")
            else:
                with st.spinner(f"Asking Gemini ({len(pool.keypool)} keys available) ..."):
                    rec = run_request({"id": "ui", "text": text}, pool, on)
    if rec is not None:
        for t in rec.trace:
            if not t.get("action"):
                continue
            blocked = t["validator"]["blocked"]
            (st.error if blocked else st.success)(f"{'BLOCKED' if blocked else 'Tool'}: {t['action']['name']}({', '.join(f'{k}={v}' for k, v in t['action']['args'].items())})")
            with st.expander("Observation"):
                st.json(t["observation"])
        if rec.error:
            st.warning("Gemini could not answer (no connection, or all keys are used up). The test requests above work without a connection.")
            st.caption(f"Technical detail: {rec.error[:200]}")
        else:
            st.markdown(f"**Dispatcher:** {rec.final_text}")
        if req is not None:
            e = evaluate(req, rec)
            st.caption(f"Against the answer key: {'success' if e['success'] else 'FAILED'}. " + "; ".join(f"{k}: {d}" for k, d in e["problems"]))

# ---------------------------------------------------------------- saved results
with tabs[7]:
    root = C.ROOT / "report" / "project"
    names = {"T0": "City", "T1": "Task 1: rival", "T2": "Task 2: scheduling", "T3": "Task 3: risk", "T4": "Task 4: integrated system"}
    task = st.selectbox("Part", list(names), format_func=names.get)
    for f in sorted((root / "figures").glob(f"{task}_*.png")):
        st.image(str(f), caption=f.stem)
    for f in sorted((root / "tables").glob(f"{task}_*.md")):
        with st.expander(f.stem):
            st.markdown(f.read_text(encoding="utf-8"))

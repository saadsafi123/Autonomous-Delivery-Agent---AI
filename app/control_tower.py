"""Control tower dashboard:  streamlit run app/control_tower.py

Pages: Live day, Schedule & routes, Risk, Rival game, Dispatcher, Results, About. Only the open page is computed. Everything is computed by the
project modules (src/project); this file only shows it. The maps are the animated pages of src/project/ui_map.py.
The group stamp is in the green sign on top of every page and inside every map.
Settings live in one dictionary (`S`) and in the link of the page, so they survive the light / dark button, and a link such as
?page=Risk&day=1 opens exactly that view. "What if?" on a page holds only the settings that this page uses.
Sizes: all text is in rem and the root size follows the window width (see CSS), so 100 % zoom fits a laptop as well as a projector.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import streamlit as st  # noqa: E402

from src import config as C  # noqa: E402

st.set_page_config(page_title="Control tower", page_icon=":material/local_shipping:", layout="wide")
PAGES = ["Live day", "Schedule & routes", "Risk", "Rival game", "Dispatcher", "Results", "About"]
DARK = st.context.theme.type == "dark"

# ---------------------------------------------------------------- the frame: sign, theme button, pages
CSS = f"""<style>
[data-testid="stHeader"] {{background: transparent;}} [data-testid="stHeader"], [data-testid="stHeader"] * {{pointer-events: none;}} [data-testid="stHeader"] button, [data-testid="stHeader"] button * {{pointer-events: auto;}}
html {{font-size: clamp(13px, calc(5px + .625vw), 16px) !important;}}
.block-container {{padding: .7rem 1.6rem 2rem; max-width: 1560px; --map: clamp(510px, calc(100vh - 13.4rem), 900px);}} .st-key-map_day {{--map: clamp(510px, calc(100vh - 10.8rem), 900px);}}
[data-testid="stTabPanel"], [role="tabpanel"] {{padding-top: .4rem !important;}}
.sign {{background: #00664b; color: #fff; border-radius: 10px; padding: 4px;}}
.sign > div {{border: 1.5px solid rgba(255,255,255,.9); border-radius: 7px; padding: 5px 14px; display: flex; flex-wrap: wrap; align-items: baseline; gap: 0 1.6rem;}}
.sign .name {{font-size: 1.4rem; font-weight: 600; line-height: 1.3;}} .sign .team {{font-size: .95rem;}} .sign .facts {{font-size: .9rem; color: #d3ebe2; margin-left: auto;}}
[data-testid="stMetric"] {{background: {'#16211f' if DARK else '#fff'}; border: 1px solid {'#2c3b38' if DARK else '#d5dee0'}; border-radius: 8px; padding: .4rem .8rem;}} [data-testid="stMetricValue"] {{font-size: 1.45rem;}}
[data-testid="stTab"] p, button[data-baseweb="tab"] p {{font-size: 1.04rem;}} h3 {{font-size: 1.3rem !important; padding: .4rem 0 .2rem !important;}}
[class*="st-key-map"] iframe, [class*="st-key-map"] .stElementContainer:has(iframe) {{height: var(--map) !important; flex-basis: auto !important;}}
.wait {{display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 10px; min-height: var(--map, 420px); text-align: center; border: 1px solid {'#2c3b38' if DARK else '#d5dee0'}; border-radius: 10px; background: {'#16211f' if DARK else '#fff'};}}
.wait i {{width: 46px; height: 46px; border-radius: 50%; border: 5px solid {'#2c3b38' if DARK else '#dfe8e6'}; border-top-color: {'#1f9d78' if DARK else '#00664b'}; animation: turn .9s linear infinite;}}
.wait b {{font-size: 1.1rem; font-weight: 600;}} .wait span {{color: {'#9fb2ae' if DARK else '#5a6b70'};}} @keyframes turn {{to {{transform: rotate(360deg);}}}}
</style>"""


def sign():
    inst = C.INSTANCE
    left, right = st.columns([12, 1.2], vertical_alignment="center")
    left.markdown(CSS + f"""<div class="sign"><div><div class="name">Smart City Delivery Control Tower</div><div class="team">{C.stamp()}</div>
<div class="facts">Instance {inst.instance_id}</div></div></div>""",
                  unsafe_allow_html=True)
    if right.button("Light" if DARK else "Dark", icon=":material/light_mode:" if DARK else ":material/dark_mode:", key="theme", width="stretch", help="Switch between the light and the dark look"):
        switch_theme("Light" if DARK else "Dark")


def switch_theme(name):
    """Streamlit keeps the chosen theme in the browser (the same place its own menu uses). Write it there and load the page again; settings and page are in the link."""
    st.iframe(f"""<script>const w = window.parent; w.localStorage.setItem("stActiveTheme-" + w.location.pathname + "-v2", JSON.stringify("{name}")); w.location.reload();</script>""", height=1)


def loading(box, title, note=""):
    """A turning wheel in `box` that says what the page is waiting for."""
    box.markdown(f'<div class="wait" role="status"><i></i><b>{title}</b><span>{note}</span></div>', unsafe_allow_html=True)


def show_map(key, steps):
    """Run `steps` [(what we wait for, function), ...] and show the last result, a map page.
    The loading note appears only the first time: a map that is already known stays where it is, so its animation is not interrupted."""
    known = st.session_state.setdefault("known_maps", set())
    place = st.container(key=f"map_{key[0]}")                                # the CSS gives every map the height of the window
    box, out = None if key in known else place.empty(), None
    for i, (what, work) in enumerate(steps, 1):
        if box:
            loading(box, what, f"Step {i} of {len(steps)}")
        out = work()
    (box or place).iframe(out, height=720)
    known.add(key)


# The sign and a loading note are on the screen before the slow imports start, so nobody looks at an empty page.
sign()
boot = st.empty()
if "src.project.ui_map" not in sys.modules:
    loading(boot, "Starting the control tower", "Loading the city, the planner and the risk model. This happens once.")

import altair as alt  # noqa: E402
import pandas as pd  # noqa: E402

from src.project import api, results_index as RI, ui_map as M  # noqa: E402
from src.project.csp import backtracking as BT, experiments as CX, min_conflicts as MC  # noqa: E402
from src.project.csp.checker import check, replay  # noqa: E402
from src.project.csp.model import RULES, daily_instance, evaluate_vehicle, items_by_vehicle  # noqa: E402
from src.project.fleet.day_sim import SETUPS, Setup, run_day  # noqa: E402
from src.project.instance import PROJECT, Disruption  # noqa: E402
from src.project.risk import exact, risk_costs, world_sim as W  # noqa: E402

KINDS = [d.kind for d in PROJECT.disruptions]
KIND_NAMES = {"road_closure": "Road closure", "vehicle_breakdown": "Van breaks down", "rival_swarm": "Rival swarm (2 moves)"}
DRIVERS = ["Alpha-Beta search", "Follower (waits when blocked)"]

# ---------------------------------------------------------------- settings: name -> (default, how to read it from the link)
DEFAULTS = {"day": 0, "setup": "C2", "events": ",".join(KINDS), "down": PROJECT.disruption("vehicle_breakdown").target, "slip": C.DEFAULT.slip_probability,
            "lam": float(PROJECT.risk_lambda), "bays": PROJECT.charging_bays, "cap": PROJECT.vehicle_capacity, "game": 0, "driver": DRIVERS[0], "slot": 8}
LIMITS = {"day": (0, 60), "down": (0, PROJECT.fleet_size - 1), "slip": (0.0, 0.5), "lam": (0.0, 4.0), "bays": (1, 3), "cap": (2, 8), "game": (0, 200), "slot": (0, PROJECT.horizon_slots - 1)}
CHOICES = {"setup": list(SETUPS), "driver": DRIVERS}


def from_link(name):
    """The value in the link if there is a valid one, else the default (a link can contain anything)."""
    default, text = DEFAULTS[name], st.query_params.get(name)
    if text is None:
        return default
    if name == "events":
        return ",".join(k for k in KINDS if k in text.split(","))
    if name in CHOICES:
        return text if text in CHOICES[name] else default
    try:
        value = type(default)(text)
    except ValueError:
        return default
    lo, hi = LIMITS[name]
    return value if lo <= value <= hi else default


if "S" not in st.session_state:
    st.session_state.S = {k: from_link(k) for k in DEFAULTS}
S = st.session_state.S


def setting(name, widget, *args, **kw):
    """A widget whose value is kept in S even while its page is closed (Streamlit forgets widgets that are not drawn)."""
    key = f"w_{name}"
    if key not in st.session_state:
        st.session_state[key] = S[name]
    value = widget(*args, key=key, **kw)
    S[name] = S[name] if value is None else value                   # a segmented control can be clicked off: keep the last choice
    return S[name]


def reset():
    st.session_state.S = dict(DEFAULTS)
    for k in [k for k in st.session_state if k.startswith("w_")]:
        del st.session_state[k]


# ---------------------------------------------------------------- cached work
@st.cache_resource(show_spinner=False, max_entries=30)
def schedule(day, pcfg):
    inst = daily_instance(day, pcfg)
    r = BT.solve(inst, near=True, max_assignments=5000, max_seconds=30)
    if r.assignment is None:
        r = MC.solve(inst, max_steps=5000, max_seconds=30)
    return inst, r


@st.cache_resource(show_spinner=False, max_entries=30)
def simulate(day, setup, pcfg):
    return run_day(day, setup, pcfg, trace=True)


def conditions(day, pcfg):
    return risk_costs.day_conditions(day, pcfg.horizon_slots, pcfg.seed_tag)


@st.cache_data(show_spinner=False, max_entries=30)
def day_map(day, setup, _pcfg, key, dark):
    return M.day_html(simulate(day, setup, _pcfg), _pcfg, conditions(day, _pcfg), dark)


@st.cache_data(show_spinner=False, max_entries=60)
def changed_routes(day, slot, _pcfg, key):
    """{parcel: extra travel time} for every parcel whose route changes when the planner knows the risk."""
    inst, m, out = daily_instance(day, _pcfg), api.CostModel(risk=risk_costs.risk_layer(conditions(day, _pcfg), slot, _pcfg)), {}
    for p in inst.parcels:
        a, b = api.leg(_pcfg.depot, p.dest), api.leg(_pcfg.depot, p.dest, model=m)
        x, y = a.cells(_pcfg.depot, p.dest), b.cells(_pcfg.depot, p.dest, m)
        if x != y:
            out[p.pid] = (len(set(x) ^ set(y)), b.burn - a.burn)
    return out


@st.cache_resource(show_spinner=False, max_entries=60)
def game(g, slip):
    """The same drive three times: Alpha-Beta, follower, and without a rival (the yardstick for win / draw / loss)."""
    from src.project.rival.drive import TUNED, play_drive
    from src.project.rival.experiments import make_game, outcome
    a, b, rival, model = make_game("ui", g)
    out = {}
    for name, start, search in (("none", None, True), (DRIVERS[0], rival, True), (DRIVERS[1], rival, False)):
        log = []
        van, drv = play_drive(C.DEFAULT.with_(**TUNED), a, b, start, C.derived_rng(f"project:ui:{g}"), use_game=search, model=model, slip=slip, log=log)
        out[name] = {"log": log, "van": van, "drv": drv}
    base = out["none"]["van"].cost
    for r in out.values():
        r["result"] = outcome(r["van"].cost, base, r["van"].pos == r["van"].target)
    return a, b, rival, out


# ---------------------------------------------------------------- settings of the open page
def stamped(chart, height):
    """A chart in the page's colours with the stamp under it."""
    st.altair_chart(chart.properties(height=height).configure_view(strokeWidth=0), width="stretch")
    st.caption(C.stamp())


def config():
    """The settings as the one ProjectConfig every module takes."""
    on = S["events"].split(",") if S["events"] else []
    return PROJECT.with_(risk_lambda=float(S["lam"]), charging_bays=int(S["bays"]), vehicle_capacity=int(S["cap"]), oel=C.DEFAULT.with_(slip_probability=float(S["slip"])),
                         disruptions=tuple(Disruption(d.slot, d.kind, int(S["down"]) if d.kind == "vehicle_breakdown" else d.target) for d in PROJECT.disruptions if d.kind in on))


USES = {"Live day": ("events", "slip", "lam", "bays", "cap"), "Schedule & routes": ("bays", "cap"), "Risk": ("lam",), "Rival game": ("slip",)}
SHORT = {"slip": "slip {}", "lam": "lambda {}", "bays": "{} depot bays", "cap": "{} parcels per van", "down": "V{} breaks down"}


def what_if(place, page):
    """The button "What if?": change a value of our instance. Only the settings that this page uses."""
    uses = USES[page]
    box = place.popover("What if?", icon=":material/tune:", width="stretch", help="Change a value of our instance and see what happens (also the live change for the viva)")
    if "events" in uses:
        on = [k for k in KINDS if box.checkbox(KIND_NAMES[k] + f", slot {PROJECT.disruption(k).slot}", k in S["events"].split(","), key=f"w_ev_{k}_{S['events']}")]
        if ",".join(on) != S["events"]:
            S["events"] = ",".join(on)
            st.session_state.pop("w_kind", None)
            st.rerun()
        if "vehicle_breakdown" in on:
            setting("down", box.selectbox, "Which van breaks down", range(PROJECT.fleet_size), format_func=lambda v: f"V{v}" + (" (the cold-chain van)" if PROJECT.capable_vehicles("cold_chain") == (v,) else ""))
    if "slip" in uses:
        setting("slip", box.slider, "Slip probability", 0.0, 0.5, step=0.05, help="How often a van slides to a wrong neighbouring cell")
    if "lam" in uses:
        setting("lam", box.slider, "Risk factor (lambda)", 0.0, 4.0, step=0.01, help="Cost of a road = c x (1 + lambda x chance of delay). 0 = ignore the risk")
    if "bays" in uses:
        setting("bays", box.number_input, "Depot bays", 1, 3, help="How many vans can load at the same time")
        setting("cap", box.number_input, "Parcels per van", 2, 8)
    changed = [SHORT[k].format(S[k]) for k in SHORT if k in uses and S[k] != DEFAULTS[k]]
    if changed:                                                             # always visible, so nobody takes a what-if result for our instance
        a, b = st.columns([5, 1.2], vertical_alignment="center")
        a.info("What if: " + ", ".join(changed) + ". These are not the values of our instance.", icon=":material/tune:")
        b.button("Back to our instance", on_click=reset, width="stretch", icon=":material/restart_alt:")


def checked_config(page):
    """The settings as a config, or a clear message when they cannot work."""
    pcfg = config()
    problems = pcfg.validate()
    if problems:
        st.error("These settings do not work: " + "; ".join(problems))
        write_link(page)
        st.stop()
    return pcfg


def write_link(page):
    """Everything that differs from the default goes into the link."""
    want = {k: str(v) for k, v in S.items() if v != DEFAULTS[k]} | ({"page": page} if page != PAGES[0] else {})
    if dict(st.query_params) != want:
        st.query_params.from_dict(want)


# ---------------------------------------------------------------- Live day
def page_live():
    c1, c2, c3, c4 = st.columns([2.2, 4.6, 1, 1.1], vertical_alignment="bottom")
    now = "Normal day" if not S["events"] else "Day with disruptions"
    st.session_state.setdefault("w_kind", now)
    kind = c1.segmented_control("Kind of day", ["Normal day", "Day with disruptions"], key="w_kind") or now
    if kind != now:
        S["events"] = "" if kind == "Normal day" else DEFAULTS["events"]
        st.rerun()
    setting("setup", c2.segmented_control, "How the company plans", list(SETUPS), format_func=M.SETUP_NAMES.get)
    setting("day", c3.number_input, "Day", 0, 60)
    what_if(c4, "Live day")
    pcfg = checked_config("Live day")
    setup = Setup(**{**SETUPS[S["setup"]].__dict__, "disruptions": bool(S["events"])})
    day = int(S["day"])
    show_map(("day", day, repr((pcfg, setup)), DARK), [
        ("Loading the risk model", lambda: exact.engine()),
        (f"Simulating day {day}: schedule, routes, slips and the rival", lambda: simulate(day, setup, pcfg)),
        ("Drawing the city", lambda: day_map(day, setup, pcfg, repr((pcfg, setup)), DARK))])
    with st.expander("Compare the three ways of planning on this day"):
        if st.toggle("Simulate this day with C0, C1 and C2", key="compare"):
            rows = []
            for name in SETUPS:
                with st.spinner(f"Simulating the day with {M.SETUP_NAMES[name]}"):
                    r = simulate(int(S["day"]), Setup(**{**SETUPS[name].__dict__, "disruptions": bool(S["events"])}), pcfg)
                rows.append({"Planning": M.SETUP_NAMES[name], "On time": 100 * r.on_time_rate, "Delivered": f"{len(r.delivered)} of {len(r.parcels)}", "Route cost": round(r.route_cost),
                             "Blocked by rival": r.interceptions, "New schedules": r.reschedules, "No van can carry": len(r.unservable)})
            st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch", column_config={"On time": st.column_config.ProgressColumn(format="%.0f %%", min_value=0, max_value=100)})
            st.caption("One day is luck. The Results page has the mean over 30 days with 95 % confidence intervals.")


# ---------------------------------------------------------------- Schedule & routes
def gantt(inst, assignment):
    """Trips, reloads and deliveries of every van over the slots."""
    trips, stops = [], []
    for vid, items in sorted(items_by_vehicle(assignment).items()):
        for k, r in enumerate(evaluate_vehicle(inst, vid, items).runs):
            trips.append({"van": f"V{vid}", "from": r.first, "to": r.last + 1, "what": "trip", "text": f"Trip {k + 1}: parcels {', '.join(map(str, r.trip.order))}"})
            if r.bay_slot is not None:
                trips.append({"van": f"V{vid}", "from": r.bay_slot, "to": r.bay_slot + 1, "what": "loading at the depot", "text": "Loads the next trip at the depot bay"})
            for s, pid in r.items:
                same = [q for t, q in r.items if t == s]
                p = inst.by_pid[pid]
                stops.append({"van": f"V{vid}", "slot": s + (same.index(pid) + .5) / len(same), "parcel": str(pid), "class": M.CLASS_NAMES[p.cls], "window": f"slots {p.first} to {p.last}"})
    x = alt.X("from:Q", title="slot of the day", scale=alt.Scale(domain=[0, inst.horizon], nice=False), axis=alt.Axis(values=list(range(inst.horizon + 1)), format="d"))
    y = alt.Y("van:N", title=None)
    vans = [f"V{v.vid}" for v in inst.vehicles]
    t = pd.DataFrame(trips)
    bars = alt.Chart(t[t.what == "trip"]).mark_bar(height=34, cornerRadius=4, opacity=.35).encode(
        x=x, x2="to:Q", y=y, color=alt.Color("van:N", scale=alt.Scale(domain=vans, range=list(M.VAN_COLOURS[:len(vans)])), legend=None), tooltip=["van", "text"])
    load = alt.Chart(t[t.what != "trip"]).mark_bar(height=34, cornerRadius=4, color="#8a9498", opacity=.55).encode(x=x, x2="to:Q", y=y, tooltip=["van", "text"])
    word = alt.Chart(t[t.what != "trip"].assign(mid=lambda d: d["from"] + .5, word="loading")).mark_text(fontSize=11, color="#e8efed" if DARK else "#17262b").encode(x="mid:Q", y=y, text="word:N")
    cls = alt.Color("class:N", title="parcel", scale=alt.Scale(domain=["standard", "fragile", "cold chain"], range=["#5a6b70" if DARK else "#3a464b", "#c8352b", "#0a8fb0"]))
    dots = alt.Chart(pd.DataFrame(stops)).encode(x="slot:Q", y=y, tooltip=["van", "parcel", "class", "window"])
    return alt.layer(bars, load, word, dots.mark_circle(size=470, opacity=1).encode(color=cls), dots.mark_text(color="white", fontSize=12, fontWeight="bold").encode(text="parcel:N")).resolve_scale(color="independent")


def why_not(inst, pcfg, chk):
    """Why there is no schedule. Every trip after a van's first one needs a depot bay in the slot before it, which limits the number of trips."""
    trips = pcfg.fleet_size + pcfg.charging_bays * (pcfg.horizon_slots - 1)
    room = trips * pcfg.vehicle_capacity
    if room < len(inst.parcels):
        return (f"**No valid schedule can exist with these settings.** {pcfg.charging_bays} depot bay(s) allow at most {trips} trips a day. With {pcfg.vehicle_capacity} parcels per van that is {room} parcels, "
                f"but {len(inst.parcels)} are waiting. Allow more parcels per van or more bays.")
    broken = ", ".join(f"{RULES[r]} ({n} times)" for r, n in chk.by_rule().items()) if chk else "none found in time"
    return f"**Neither method found a schedule that keeps every rule.** Rules still broken in the best try: {broken}."


def trip_table(inst, assignment):
    """Every planned trip in words. Times are in slots: 4.1 = shortly after slot 4 begins."""
    rows, L = [], inst.slot_len
    for vid, items in sorted(items_by_vehicle(assignment).items()):
        for k, r in enumerate(evaluate_vehicle(inst, vid, items).runs, 1):
            rows.append({"Van": f"V{vid}", "Trip": k, "Loads in slot": "before the day" if r.bay_slot is None else str(r.bay_slot), "Delivers in slots": f"{r.first} to {r.last}" if r.last > r.first else str(r.first),
                         "Parcels in driving order": ", ".join(f"{p} ({M.CLASS_NAMES[inst.by_pid[p].cls]})" for p in r.trip.order), "Back at": r.trip.back / L, "Must be back by": r.deadline / L, "Route cost": r.trip.cost})
    return pd.DataFrame(rows)


TRIP_COLUMNS = {"Loads in slot": "The slot in which the van stands at the depot bay. Only one van can load at a time. The first trip is loaded before the day starts.",
                "Delivers in slots": "Every parcel is handed over in one of these slots, inside the time window of its customer.", "Parcels in driving order": "Parcel number and class. A trip never has more parcels than fit into a van.",
                "Back at": "When the van is home again, in slots. 4.1 = shortly after slot 4 begins.", "Must be back by": "Then the van has to load its next trip, or the day ends.", "Route cost": "OEL cost of the drive: terrain, one-way detours, stations, fragile parcels."}
VIEWS = ["Play the plan", "Timetable", "All trips on the map"]


def page_schedule():
    st.markdown("**The plan of the morning.** 31 customers wait for a parcel, each in a time window. Before any van leaves, the computer decides **which van** brings **which parcel** in **which slot**, so that no rule is broken.")
    c1, c2, c3 = st.columns([1, 6.8, 1.1], vertical_alignment="bottom")
    setting("day", c1.number_input, "Day", 0, 60)
    view = c2.segmented_control("Show", VIEWS, default=VIEWS[0], key="plan_view") or VIEWS[0]
    what_if(c3, "Schedule & routes")
    pcfg = checked_config("Schedule & routes")
    day = int(S["day"])
    with st.spinner("Searching for a schedule that keeps every rule"):
        inst, sol = schedule(day, pcfg)
    chk = check(inst, sol.assignment) if sol.assignment else None
    if not (chk and chk.valid):
        st.warning(why_not(inst, pcfg, chk))
    elif view == VIEWS[0]:
        show_map(("plan", day, repr(pcfg), DARK), [("Driving the plan", lambda: M.plan_html(inst, sol.assignment, pcfg, DARK, f"Plan of day {day}", f"{day}{hash(pcfg)}"))])
    elif view == VIEWS[1]:
        st.caption("One row per van. A coloured bar is a trip, a number is a parcel handed over in that slot, grey means the van loads at the depot.")
        stamped(gantt(inst, sol.assignment), 210)
        st.dataframe(trip_table(inst, sol.assignment), hide_index=True, width="stretch", height="content", column_config={
            k: (st.column_config.NumberColumn(help=h, format="%.1f" if k != "Route cost" else "%d") if k in ("Back at", "Must be back by", "Route cost") else st.column_config.TextColumn(help=h)) for k, h in TRIP_COLUMNS.items()})
        st.caption("Point at a column title to read what it means. " + ("Checked a second time on the raw city map: no problem found." if not replay(inst, sol.assignment) else "Checked a second time on the raw city map: problems found."))
    else:
        show_map(("trips", day, repr(pcfg), DARK), [("Drawing the trips", lambda: M.routes_html(inst, sol.assignment, pcfg, DARK, f"Trips of day {day}"))])
    st.subheader("How the schedule was found")
    c = st.columns(5)
    c[0].metric("Method", "Backtracking" if sol.method.startswith("BT") else "Min-conflicts", help=sol.method)
    c[1].metric("Assignments tried", f"{sol.stats.assignments:,}", help="31 parcels need at least 31 assignments")
    c[2].metric("Run time", f"{sol.stats.seconds:.2f} s")
    c[3].metric("Rules broken", len(chk.violations) if chk else "-", help="Counted by a separate checker, not by the search")
    c[4].metric("Trips", chk.trips if chk else "-")
    with st.expander("The rules (constraints)"):
        st.table(CX.constraints_table())


# ---------------------------------------------------------------- Risk
QUESTIONS = {
    "Is a van late in a storm at rush hour?": ("delay", [{"weather": "storm", "rush_hour": "yes"}, {"weather": "clear", "rush_hour": "no"}], "The same network, two situations: bad weather and rush hour raise the chance of a delay."),
    "Why is there a traffic jam? (explaining away)": ("public_event", [{"congestion": "high"}, {"congestion": "high", "rush_hour": "yes"}],
                                                      "A jam makes a public event more likely. Once we know it is rush hour, the jam is already explained, so the event becomes less likely again."),
    "My own question": None}


def page_risk():
    st.markdown("How likely is a delay in each part of the city? A Bayesian network answers, and the planner **drives around risky zones** when the detour is worth it.")
    c1, c2, c3, c4 = st.columns([1, 3, 3.6, 1.1], vertical_alignment="bottom")
    day = int(setting("day", c1.number_input, "Day", 0, 60))
    slot = int(setting("slot", c2.slider, "Time slot", 0, PROJECT.horizon_slots - 1))
    what_if(c4, "Risk")
    pcfg = checked_config("Risk")
    inst, cond = daily_instance(day, pcfg), conditions(day, pcfg)
    with st.spinner(f"Planning every route of slot {slot} with and without the risk"):
        moved = changed_routes(day, slot, pcfg, repr(pcfg))
    ids = sorted(inst.by_pid, key=lambda p: (-moved.get(p, (0, 0))[0], p))                      # clearest change first
    pid = c3.selectbox(f"Drive to parcel (the route changes for {len(moved)} of {len(ids)})", ids, key=f"risk_pid_{day}_{slot}",
                       format_func=lambda p: f"{p}: " + (f"route changes, {moved[p][1]:+g} travel time" if p in moved else "same route"))
    show_map(("risk", day, slot, pid, repr(pcfg), DARK), [("Drawing the risk map", lambda: M.risk_html(cond, slot, inst.by_pid[pid], pcfg, DARK))])
    st.subheader("Ask the network")
    q = st.selectbox("Question", list(QUESTIONS), label_visibility="collapsed")
    if QUESTIONS[q]:
        target, cases, note = QUESTIONS[q]
    else:
        target = st.selectbox("Probability of", W.NODES, index=W.NODES.index("delay"), format_func=lambda n: n.replace("_", " "))
        others = [n for n in W.NODES if n != target]
        known = {n: col.selectbox(f"{n.replace('_', ' ')} is", ["unknown", *W.STATES[n]], key=f"ev_{n}") for n, col in zip(others, st.columns(len(others)))}
        cases, note = [{n: v for n, v in known.items() if v != "unknown"}], "Leave a value on unknown and the network works with what is left."
    for col, given in zip(st.columns(2), cases):
        told = ", ".join(f"{n.replace('_', ' ')} = {v}" for n, v in given.items()) or "nothing known"
        col.markdown(f"**{target.replace('_', ' ').capitalize()}**, given {told}")
        col.dataframe(pd.DataFrame([(s, 100 * v) for s, v in exact.engine().query(target, given).items()], columns=["answer", "probability"]), hide_index=True, width="stretch",
                      column_config={"probability": st.column_config.ProgressColumn(format="%.1f %%", min_value=0, max_value=100)})
    st.caption(note)
    with st.expander("The network and its probability tables"):
        from src.project.risk.experiments import cpt_table
        from src.project.risk.network import learned
        st.graphviz_chart(network_dot(learned()))
        st.caption(C.stamp())
        st.dataframe(cpt_table(learned()), hide_index=True, width="stretch")


def network_dot(net):
    from src.project.risk.network import PARENTS
    ink, line = ("#e8efed", "#9fb2ae") if DARK else ("#17262b", "#5a6b70")
    fill = {True: "#173a2a" if DARK else "#d9f0e2", False: "#16211f" if DARK else "#ffffff"}
    out = [f'digraph {{ rankdir=LR; bgcolor="transparent"; node [shape=box, style="rounded,filled", fontname="Segoe UI", fontsize=12, color="{line}", fontcolor="{ink}"]; edge [color="{line}"];']
    for n in W.NODES:
        sub = "\\n" + ", ".join(f"{s} {100 * v:.0f} %" for s, v in zip(W.STATES[n], net.cpt[n])) if not PARENTS[n] else ""
        out.append(f'{n} [label="{n.replace("_", " ")}{sub}", fillcolor="{"#c8352b" if n == "delay" else fill[not PARENTS[n]]}"{", fontcolor=white" if n == "delay" else ""}];')
        out += [f"{q} -> {n};" for q in PARENTS[n]]
    return "\n".join(out) + "}"


# ---------------------------------------------------------------- Rival game
def page_rival():
    st.markdown("The red rival tries to block our van. Inside the dashed square the van **thinks ahead with Alpha-Beta**: my move, the rival's best answer, my next move.")
    c1, c2, c3 = st.columns([1, 6.8, 1.1], vertical_alignment="bottom")
    g = int(setting("game", c1.number_input, "Game number", 0, 200))
    kind = setting("driver", c2.segmented_control, "Our driver", DRIVERS)
    what_if(c3, "Rival game")
    with st.spinner(f"Playing game {g} with both drivers"):
        a, b, rival, runs = game(g, float(S["slip"]))
    r = runs[kind]
    base = runs["none"]["van"].cost
    text = f"{r['result'].upper()}: cost {r['van'].cost:g}. Without the rival the same drive costs {base:g}."
    show_map(("game", g, kind, S["slip"], DARK), [("Drawing the game", lambda: M.game_html(C.DEFAULT, a, b, rival, r["log"], (r["result"], text), f"Game {g}: {kind}", DARK))])
    st.dataframe(pd.DataFrame([{"Driver": n, "Result": runs[n]["result"], "Cost": runs[n]["van"].cost, "Without rival": base, "Blocked": runs[n]["van"].interceptions, "Slips": runs[n]["van"].slips,
                                "Waits": runs[n]["van"].waits, "New plans": runs[n]["drv"].replans, "Positions searched": runs[n]["drv"].nodes} for n in DRIVERS]), hide_index=True, width="stretch")
    st.caption("Win: at most 1.25 times the cost without the rival. Draw: at most 2 times. Loss: more than that. Both drivers get the same start, goal and dice. "
               "Over 120 games Alpha-Beta does not beat the simple follower (see Results, Task 1).")


# ---------------------------------------------------------------- Dispatcher
def dispatcher_day():
    from src.project.dispatcher import tools as T
    return T.DAY


def show_result(rec, t, n):
    """The result of one tool call as something to look at."""
    from src.project.dispatcher import tools as T
    name, args, obs = t["action"]["name"], t["action"]["args"], t["observation"]
    if obs.get("status") != "ok":
        return
    if name == "query_risk":
        st.metric(f"Chance of a delay, {obs['where']}, slot {obs['slot']}", f"{obs['p_delay_percent']} % ({obs['level']})")
    elif name == "reschedule":
        st.dataframe(pd.DataFrame([{"Van": v.replace("vehicle ", "V"), **{f"slot {s}": ", ".join(str(x["parcel"]) for x in stops if x["slot"] == s) for s in range(obs["from_slot"], PROJECT.horizon_slots)}} for v, stops in obs["schedule"].items()]),
                     hide_index=True, width="stretch")
    elif name == "simulate":
        c = st.columns(4)
        for col, (k, v) in zip(c, [("On time", f"{obs['on_time_percent']} %"), ("Late", len(obs["late"])), ("Not delivered", len(obs["not_delivered"])), ("Blocked by rival", obs["rival_interceptions"])]):
            col.metric(k, v)
    elif name == "plan_route" and isinstance(rec.session, T.Session):
        s = rec.session
        layer = risk_costs.risk_layer(s.cond, args.get("slot") or 0, s.pcfg) if obs["risk_aware"] else None
        with st.container(key=f"map_trip_{'_'.join(map(str, obs['delivery_order']))}_{args.get('slot')}_{n}"):
            st.iframe(M.trip_html(s.pcfg, s.by_pid, obs["delivery_order"], "Trip planned by the dispatcher", layer, DARK), height=720)


def page_dispatcher():
    with st.spinner("Loading the dispatcher"):
        from src.project.dispatcher.agent import FREE_CACHE_DIR, make_pool, run_request
        from src.project.dispatcher.run import PROBES, REQUESTS, evaluate
    st.markdown("Ask in plain language. The AI model chooses one of four tools, and **every value is checked before a tool runs**. " f"It always works on our original instance, day {dispatcher_day()}.")
    c1, c2 = st.columns([3, 2], vertical_alignment="bottom")
    mode = c1.segmented_control("Request", ["Saved test request", "My own question (live Gemini)"], default="Saved test request", key="mode") or "Saved test request"
    on = c2.toggle("Check every value first (validator)", True, key="validator", help="Switch it off to see what happens when a made-up value reaches a tool. Try x02.")
    rec = req = None
    if mode.startswith("Saved"):
        req = st.selectbox("Choose", REQUESTS + PROBES, index=8, format_func=lambda q: f"{q['id']}: {q['text']}", key="request")
        with st.spinner("The dispatcher is working on the request"):
            rec = run_request(req, make_pool(False), on)
        text = req["text"]
    else:
        with st.form("ask", border=False):
            text = st.text_input("Your question (name the slot)", "Is the east corridor risky in slot 8?")
            sent = st.form_submit_button("Ask", type="primary")
        if sent:
            pool = make_pool(True, FREE_CACHE_DIR)
            if not len(pool.keypool):
                st.warning("No Gemini key found in .env.")
            else:
                with st.spinner(f"Asking Gemini ({len(pool.keypool)} keys available) ..."):
                    st.session_state.answer = (text, on, run_request({"id": "ui", "text": text}, pool, on))
        if "answer" in st.session_state:
            text, _, rec = st.session_state.answer
    if rec is None:
        return
    st.chat_message("user", avatar=":material/person:").markdown(text)
    with st.chat_message("assistant", avatar=":material/headset_mic:"):
        if rec.error:
            st.warning("Gemini could not answer (no connection, or all keys are used up). The saved test requests work without a connection.")
            st.caption(f"Technical detail: {rec.error[:200]}")
        else:
            st.markdown(rec.final_text.removeprefix("Thought:").strip())
        if req is not None:
            e = evaluate(req, rec)
            found = "; ".join(f"{k}: {d}" for k, d in e["problems"])
            (st.success if e["success"] else st.error)(("Checked against the correct answer: right." if e["success"] else "Checked against the correct answer: this one is wrong.") + (f" Noted: {found}" if found else ""))
        if any(t.get("action") for t in rec.trace):
            st.markdown("**How it got this answer**")
        for n, t in enumerate(rec.trace):
            if not t.get("action"):
                continue
            call = f"{t['action']['name']}({', '.join(f'{k} = {v}' for k, v in t['action']['args'].items())})"
            if t["validator"]["blocked"]:
                st.error(f"Stopped before it ran: `{call}`\n\n" + "\n\n".join(i["message"] for i in t["validator"]["issues"]), icon=":material/block:")
            else:
                bad = "; ".join(i["message"] for i in t["validator"]["issues"])
                (st.warning if bad else st.success)(f"Tool used: `{call}`" + (f"\n\nNot checked: {bad}" if bad else ""), icon=":material/warning:" if bad else ":material/build:")
                show_result(rec, t, n)
            with st.expander("Raw result"):
                st.json(t["observation"])


# ---------------------------------------------------------------- Results
def comparison_chart(root):
    """On-time rate of the three configurations with its 95 % interval, from the saved table."""
    df = pd.read_csv(root / "tables" / "T4_config_comparison.csv", comment="#")
    df[["mean", "ci"]] = df["on-time rate %"].str.split(" ± ", expand=True).astype(float)
    df = df.assign(low=df["mean"] - df.ci, high=(df["mean"] + df.ci).clip(upper=100), planning=df.configuration.map(M.SETUP_NAMES), text=df["mean"].map("{:.1f} %".format), day=df.days.map({"3 disruptions": "Day with 3 disruptions", "normal day": "Normal day"}))
    base = alt.Chart().encode(y=alt.Y("planning:N", title=None, axis=alt.Axis(labelLimit=260)))
    ink = "#e8efed" if DARK else "#17262b"
    bars = base.mark_bar(height=22, cornerRadiusEnd=4, color="#1f9d78" if DARK else "#00664b").encode(x=alt.X("mean:Q", title="parcels on time, %", scale=alt.Scale(domain=[0, 108], nice=False), axis=alt.Axis(values=[0, 25, 50, 75, 100])),
                                                                                                  tooltip=["planning", alt.Tooltip("mean:Q", title="mean %"), alt.Tooltip("ci:Q", title="± 95 % interval")])
    span = base.mark_rule(strokeWidth=2, color=ink).encode(x="low:Q", x2="high:Q")
    text = base.mark_text(align="left", dx=8, dy=0, fontSize=13, color=ink).encode(x="high:Q", text="text:N")
    return alt.layer(bars, span, text, data=df).properties(width=430, height=130).facet(column=alt.Column("day:N", title=None, sort="descending", header=alt.Header(labelFontSize=14, labelColor=ink)))


def page_results():
    root = C.ROOT / "report" / "project"
    st.markdown("The measured results of the report: 30 simulated days, 120 rival games, 10 + 6 dispatcher requests.")
    if (root / "tables" / "T4_config_comparison.csv").exists():
        st.subheader("Does planning help?")
        st.altair_chart(comparison_chart(root).configure_view(strokeWidth=0))
        st.caption(f"Mean of 30 days, line = 95 % confidence interval. The schedule (C1) helps a lot. Risk-aware roads (C2) add no measurable gain. {C.stamp()}")
    task = st.segmented_control("Task", list(RI.TASKS), format_func=RI.TASKS.get, default="T4", key="task") or "T4"
    figs = [e for e in RI.entries("figures", task) if (root / "figures" / f"{e[2]}.png").exists()]
    tabs = [e for e in RI.entries("tables", task) if (root / "tables" / f"{e[2]}.md").exists()]
    if not tabs:
        st.info("No saved results yet: run `python run_all.py --project-only`.")
        return
    _, title, stem = st.selectbox("Table", tabs, format_func=lambda e: e[1], key=f"table_{task}")
    st.markdown((root / "tables" / f"{stem}.md").read_text(encoding="utf-8").replace(C.stamp(), "", 1))
    if figs:
        _, title, stem = st.selectbox("Figure", figs, format_func=lambda e: e[1], key=f"figure_{task}")
        st.image(str(root / "figures" / f"{stem}.png"))


# ---------------------------------------------------------------- About
def page_about():
    c1, c2 = st.columns(2)
    c1.subheader("How a day works")
    c1.markdown("1. **Schedule.** Every parcel gets a van and a slot (constraint satisfaction, backtracking).\n2. **Risk.** A Bayesian network turns weather, rush hour and events into the chance of a delay per zone.\n"
                "3. **Driving.** Vans follow the cheapest route, slip, charge at stations and dodge the rival (Alpha-Beta).\n4. **Disruptions.** A road closes, a van breaks down, the rival gets faster. The rest of the day is scheduled again.\n"
                "5. **Dispatcher.** An AI model answers questions with four tools. Every value is checked first.")
    c1.subheader("The three ways of planning")
    c1.markdown("- **C0, OEL planner only:** parcels are handed out in turn.\n- **C1, with schedule:** C0 plus the schedule of Task 2.\n- **C2, schedule + risk-aware roads:** C1 plus the risk prices of Task 3.")
    c1.subheader("What each page shows")
    c1.markdown("- **Schedule & routes:** the plan of the morning, driven without surprises (Task 2)\n- **Live day:** what really happens to that plan: slips, rival, disruptions (Task 4)\n- **Risk:** the network and risk-aware routes (Task 3)\n- **Rival game:** one drive against the rival (Task 1)\n"
                "- **Dispatcher:** requests in plain language (Task 4)\n- **Results:** every table and figure of the report")
    c2.subheader("Our instance")
    c2.dataframe(pd.DataFrame([("City", f"{C.INSTANCE.instance_id}, {C.INSTANCE.n} x {C.INSTANCE.n}"), ("Depot", str(PROJECT.depot)), ("Fleet", f"{PROJECT.fleet_size} vans, {PROJECT.vehicle_capacity} parcels each"),
                               *[(f"V{v} can carry", ", ".join(M.CLASS_NAMES[x] for x in k)) for v, k in enumerate(PROJECT.vehicle_capabilities)], ("Parcels per day", str(PROJECT.parcels_per_day)), ("Stress test", f"{PROJECT.stress_parcels} parcels"),
                               ("Day", f"{PROJECT.horizon_slots} slots, delivery windows of {PROJECT.window_width}"), ("Depot bays", str(PROJECT.charging_bays)), ("Rival", f"{C.DEFAULT.rival_type}, looks {C.DEFAULT.rival_depth} moves ahead"),
                               ("Slip probability", str(C.DEFAULT.slip_probability)), ("Risk factor lambda", str(PROJECT.risk_lambda)),
                               *[(f"Disruption in slot {d.slot}", {"road_closure": f"road S{d.target} closes", "vehicle_breakdown": f"V{d.target} breaks down", "rival_swarm": f"rival makes {d.target} moves per turn"}[d.kind]) for d in PROJECT.disruptions]],
                              columns=["What", "Value"]), hide_index=True, width="stretch", height="content")


# ---------------------------------------------------------------- main
boot.empty()
if "first_page" not in st.session_state:                                 # the page in the link counts only when the visit starts: if `default` changed later, Streamlit
    asked = st.query_params.get("page", PAGES[0])                         # would build the tab bar again and lose the click that is being handled
    st.session_state.first_page = asked if asked in PAGES else PAGES[0]
tabs = st.tabs(PAGES, default=st.session_state.first_page, on_change="rerun", key="page")
page = next((n for n, t in zip(PAGES, tabs) if t.open), PAGES[0])
with tabs[PAGES.index(page)]:
    {"Live day": page_live, "Schedule & routes": page_schedule, "Risk": page_risk, "Rival game": page_rival, "Dispatcher": page_dispatcher, "Results": page_results, "About": page_about}[page]()
write_link(page)

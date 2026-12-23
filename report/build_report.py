"""Build the project report (IEEE style, two columns) from the generated tables and figures.

    python report/build_report.py             -> report/Project_report.docx and .pdf (PDF needs Word)
    python report/build_report.py --no-pdf

The page layout is in report/layout.py. Measured numbers in the text are read from report/tables/*.md, so after
`python run_all.py` rerun this script and the report is up to date.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "report")]

import mdtables  # noqa: E402

from layout import Report, to_pdf  # noqa: E402
from src.config import MEMBERS, stamp  # noqa: E402

HERE = ROOT / "report"
FIG, SHOTS = HERE / "figures", HERE / "screenshots"


def tab(name):
    return mdtables.tables(name)[0]


def row(name, **where):
    """The first row whose cells start with the given strings, as a dict (underscores in keyword names stand for spaces)."""
    t = tab(name)
    for r in t.rows:
        d = dict(zip(t.head, r))
        if all(d[k.replace("_", " ")].startswith(str(v)) for k, v in where.items()):
            return d
    raise KeyError((name, where))


def raw(name):
    return (mdtables.TABLE_DIR / f"{name}.md").read_text(encoding="utf-8")


def pick(name, cols, rows=None, rename=None):
    t = tab(name)
    idx = [t.head.index(c) for c in cols]
    return [(rename or {}).get(c, c) for c in cols], [[r[i] for i in idx] for r in t.rows if rows is None or rows(dict(zip(t.head, r)))]


ROMAN = "I II III IV V VI VII VIII IX X XI XII XIII XIV XV XVI XVII XVIII XIX XX XXI XXII XXIII XXIV XXV XXVI XXVII XXVIII".split()


def mean(s):
    return s.split(" ±")[0]


def build() -> Report:
    R = Report()
    nxt = lambda k=1: ROMAN[R.tn + k - 1]          # number of the k-th table from here                    # noqa: E731
    nfig = lambda k=1: R.fn + k                                                                     # noqa: E731
    fact = {r[0]: r[1] for r in tab("T0_city_facts").rows}
    f = lambda start: next(v for k, v in fact.items() if k.startswith(start))                       # noqa: E731
    dis = lambda c: row("T4_config_comparison", days="3 disruptions", configuration=c)              # noqa: E731
    nor = lambda c: row("T4_config_comparison", days="normal", configuration=c)                     # noqa: E731
    dd = lambda x, d="3 disruptions": row("T4_config_differences", days=d, difference=x)            # noqa: E731
    q = lambda s: row("T3_queries", question=s)["exact answer"]                                     # noqa: E731
    fol, ab, tuned = (row("T1_games", agent=a) for a in ("follower", "Alpha-Beta, OEL", "Alpha-Beta, tuned"))
    wt = tab("T1_why_losses")
    wl = {(("follow" if x[1] == "follower" else "game"), ("with the tank" if x[0].startswith("with the") else "without")): dict(zip(wt.head, x)) for x in wt.rows}
    n5 = row("T1_node_counts", depth=5)
    s20 = row("T1_replanning", slip="0.2")
    bt, mc = row("T2_csp_methods", instance="daily", method="backtracking"), row("T2_csp_methods", instance="daily", method="min")
    sbt, smc = row("T2_csp_methods", instance="stress", method="backtracking"), row("T2_csp_methods", instance="stress", method="min")
    sd = tab("T2_stress_days")
    abl = {r[0]: dict(zip(tab("T2_backtracking_ablation").head, r)) for r in tab("T2_backtracking_ablation").rows}
    A = "assignments tried (mean ± 95% CI)"
    served = [int(r[tab("T2_min_conflicts_seeds").col("scheduled")]) for r in tab("T2_min_conflicts_seeds").rows if r[0] == "stress"]
    iso = {r[0]: dict(zip(tab("T4_risk_isolated").head, r)) for r in tab("T4_risk_isolated").rows}
    pl_t, pl = row("T4_planned_routes", measure="trips"), row("T4_planned_routes", measure="planned")
    runs, probes = raw("T4_dispatcher_runs"), raw("T4_dispatcher_probes")
    ok = lambda t: re.search(r"ON (\d+)/(\d+), OFF (\d+)/(\d+)", t).groups()                        # noqa: E731
    on, tot, off, _ = ok(runs)
    pon, ptot, poff, _ = ok(probes)
    paired = re.search(r"minus follower: (\S+ ± \S+) .*?better in (\d+), worse in (\d+) of (\d+)", raw("T1_games")).groups()
    ex = re.search(r"day (\d+), parcel (\d+).*?travels (\S+) \(risk-weighted (\d+)\).*?travels (\S+) \(risk-weighted (\d+)\)", raw("T3_route_changes")).groups()
    ch = [int(r[tab("T3_route_changes").col("routes changed by risk")]) for r in tab("T3_route_changes").rows]

    R.title_block("Smart City Delivery Control Tower", MEMBERS, "CS-370 Artificial Intelligence, Semester Project (built on our Open Ended Lab)")
    R.two_columns()
    R.abstract(
        f"We extend our single-vehicle delivery agent to a small delivery company with three vans, 31 parcels a day, one depot bay and a rival. The system combines adversarial search, a "
        f"constraint satisfaction scheduler, a Bayesian network for delay risk and an LLM dispatcher; all core algorithms are our own code. Over 30 simulated days with three disruptions "
        f"each, the CSP schedule raises the on-time rate from {dis('C0')['on-time rate %']} % to {dis('C1')['on-time rate %']} % at about "
        f"{100 * float(dd('C1 - C0')['total route cost'].split(' ')[0]) / float(mean(dis('C0')['total route cost'])):.0f} % more route cost. Risk-aware road costs change routes and save a little time in delays, "
        f"but they do not bring measurably more parcels on time. Alpha-Beta search does not beat a simple follower, because its detours cost more than the short waits they avoid. "
        f"The dispatcher solves {on} of {tot} plain-language requests; checking its arguments first stops the values it invents when a request leaves something out.",
        "adversarial search, constraint satisfaction, Bayesian networks, risk-aware planning, LLM agents")

    R.h1("Introduction")
    R.p("In the Open Ended Lab (OEL) we built an agent that delivers three parcels in a 34x34 city with one-way streets, a limited tank with charging stations, and our own twist: fragile cargo, "
        "for which mud and ford cost double. This project turns that agent into a company. Every morning a scheduler gives each parcel a van and a time slot. The vans then drive "
        "through a city in which moves slip, a rival blocks the way and traffic causes delays. A road closes, a van breaks down, the rival gets faster, and the remaining day is scheduled again. "
        "A dispatcher lets a person use the system in plain language.")
    R.p("The OEL code is the core of the system. Two functions connect it to every new task: <c>plan(start, goals)</c> runs our OEL A* with our own heuristic, and <c>cost(a, b)</c> returns "
        "the cheapest travel cost between two cells. <c>plan</c> reproduces the OEL optimum of 418 with the same 4,355 expansions.")

    R.table("Parts of the system", ["part", "own algorithms", "module"], [
        ["Planner", "A*, Dijkstra, refuelling policy", "<c>project/api.py</c>"], ["Rival", "Minimax, Alpha-Beta, evaluation", "<c>game/, project/rival/</c>"],
        ["Scheduler", "backtracking, MRV, forward checking, min-conflicts", "<c>project/csp/</c>"], ["Risk", "counting, rejection sampling (exact: pgmpy)", "<c>project/risk/</c>"],
        ["Day", "event loop, rescheduling, C0/C1/C2", "<c>project/fleet/</c>"], ["Dispatcher", "agent loop, validator (model: Gemini)", "<c>project/dispatcher/</c>"]], "src/", "", widths=[0.9, 2.2, 1.9])

    R.h1("City, Instance and Agent Model")
    R.p("The instance is generated from our four CMS IDs: three vans that carry four parcels each, 31 parcels per day, 12 time slots, delivery windows of three slots, one depot bay, a blocker with search depth 5, "
        "slip probability 0.20 and risk factor 1.43. All vans carry standard and fragile parcels; only V0 carries cold-chain parcels. The disruptions are a road closure (slot 3), the breakdown of V0 (slot 4) and a rival swarm (slot 8).")
    R.table("PEAS description of the control tower", ["", "Description"], [
        ["Performance", "parcels delivered inside their window; then route cost, interceptions, and honest reporting of parcels that cannot be delivered"],
        ["Environment", "34x34 city: terrain costs, one-way streets, 6 charging points, one depot bay, blocker, weather, events, traffic. Partly observable, stochastic, sequential, dynamic, discrete, multi-agent"],
        ["Actuators", "assign parcels to vans and slots; move, wait, refuel, deliver; schedule again; answer the user"],
        ["Sensors", "map, positions, tanks, open parcels, weather, clock, event calendar, traffic sensors (70 % working), disruption messages, user requests"]],
        "src/project/", "The agent is utility-based: it trades punctuality, cost and risk.", widths=[1, 4.4])
    R.p(f"<b>Fuel shapes the city.</b> The tank holds 160 units and entering a cell burns its terrain cost (5 to 9). Only {f('cells inside the fuel network')} of {f('city cells')} cells can be reached and left again, so parcels "
        f"are drawn from that area. The median depot-parcel-depot trip costs {f('plain round trip').split(' / ')[1]} without a tank but {f('fuel-aware round trip').split(' / ')[1]} with the detours to charging stations. "
        f"That real median, rounded up, defines the length of a time slot: L = {float(f('slot length L')):.0f} cost units.")

    R.figure(FIG / "T0_city_map.png", "Our city with the depot, charging stations, one-way arrows, road segments, districts and the parcels of day 0. Pale cells cannot be served, because every station is too far away.", width=3.4)
    R.p("<b>Route planning (reused from the OEL).</b> A search state is (cell, set of delivered parcels, fuel). A move enters a neighbouring free cell, respects one-way streets, costs the terrain cost of that cell (twice for mud and ford while a fragile parcel is on board) and burns the same amount of fuel. "
        "Our heuristic is h = max(distance to the nearest open stop + minimum spanning tree over the open stops, distance to the farthest open stop), with exact distances on the one-way map but without tank and surcharge. Each part is a lower bound on the remaining cost, so h is admissible, and A* returns optimal routes.")
    R.p("<b>Fast drives.</b> The scheduler asks for thousands of travel times, so exact A* over fuel states is too slow there. A drive from a to b therefore uses a fixed policy: go directly if the tank allows it, otherwise through the cheapest chain of charging stations, and always arrive with enough fuel to reach a station. "
        "The policy may miss a cheaper route, but it never proposes one that cannot be driven; tests replay the drives cell by cell.")

    R.h1("Task 1: Rival Agent")
    R.p("<b>Game.</b> The van and the rival move in turns inside a 7x7 window around the van. The van (MAX) wants a low cost to its next waypoint, the blocker (MIN) a high one. Minimax and Alpha-Beta search five plies. Our evaluation is a cost estimate with five "
        "weighted features: exact distance to the waypoint, rival close to our best path, missing fuel margin, fragile surcharge still ahead, and lack of exits. Our move ordering tries the cheapest continuation first.")
    tt = tab("T1_weight_tuning")
    cw = dict(zip(tt.head, next(x for x in tt.rows if x[tt.col("chosen")] == "yes")))
    R.table("Our evaluation function: five features and why we use them", ["feature", "reason"], [
        ["exact distance h", "the real remaining cost on the one-way map; Manhattan distance would ignore walls and street directions"],
        ["rival near our path", "a blocker hurts when it stands on our route, not when it is merely close to the van"],
        ["missing fuel margin", "a van that cannot reach a station needs expensive help, so a tight tank is a cost"],
        ["fragile surcharge", "rough cells ahead cost double while a fragile parcel is on board (our own twist)"],
        ["few exits", "in a dead end or one-way corridor a blocker can trap the van"]], "src/game/evaluation.py", "All features are measured in cost units, so the weights can be compared.", widths=[1.2, 3.6])
    R.table("Formal model of the window game", ["", "Definition"], [
        ["State", "cells of van and rival, player to move, cost so far, fuel, moves the rival has stood still"], ["Moves", "legal steps inside the window; the van may wait (cost 8), the rival may stand still for two turns at most"],
        ["End", "van reaches its waypoint, or five plies"], ["Utility", "-(g + h + 1.0 f<sub>fragile</sub> + w<sub>r</sub> f<sub>rival</sub> + w<sub>f</sub> f<sub>fuel</sub> + w<sub>m</sub> f<sub>exits</sub>)"],
        ["Tuned", f"w<sub>r</sub> = {cw['w_rival']}, w<sub>f</sub> = {cw['w_fuel']}, w<sub>m</sub> = {cw['w_mobility']}"]], "src/game/game.py, T1_weight_tuning", "g: cost paid so far; h: exact distance to the waypoint.", widths=[0.7, 4])
    R.p(f"<b>Search effort.</b> At depth 5 Minimax visits {int(n5['Minimax']):,} nodes and Alpha-Beta with our ordering {int(n5['Alpha-Beta + our ordering']):,}, a saving of {n5['saved % (our ordering)']} %; both always return the same value (Table {nxt()}).")
    R.table("Nodes searched at each depth", *pick("T1_node_counts", ["depth", "Minimax", "Alpha-Beta", "Alpha-Beta + our ordering", "saved % (our ordering)"], rename={"Alpha-Beta + our ordering": "AB, our order", "saved % (our ordering)": "saved %"}),
            "T1_node_counts", "Sums over 24 positions.")
    R.p(f"<b>Slips.</b> After every slip the van plans again from its new cell. At slip probability 0.20, {s20['drives with a replan'].split(' = ')[1].split(' ')[0]} of the drives need at least one new plan, and driving takes {s20['driving time / plan (total)']} times the slip-free plan. "
        "In the OEL most games were lost to an empty tank before the rival mattered, so tuning on them said little. Here one game is a single drive, vans carry a small emergency canister that plans never count on, a stranded van is refuelled on the road at a high price, and the rival gives up after 20 moves near a van.")
    hh, rr = pick("T1_replanning", ["slip", "drives with a replan", "roadside helps per drive", "driving time / plan (total)"], rename={"drives with a replan": "drives with a new plan", "roadside helps per drive": "road help / drive", "driving time / plan (total)": "time / plan"})
    R.table("How often slips force a new plan (150 drives each, no rival)", hh, [[x[0], x[1].split(" = ")[1], *x[2:]] for x in rr], "T1_replanning", "95 % Wilson intervals.", widths=[0.6, 1.6, 1.1, 0.9])
    R.table("120 games against the blocker (95 % Wilson intervals)", ["driver", "win", "draw", "loss", "cost ratio"],
            [[lab, *(d[k].split(" = ")[1] for k in ("win", "draw", "loss")), d["cost / no-rival cost"]] for lab, d in (("Follower", fol), ("Alpha-Beta, OEL weights", ab), ("Alpha-Beta, tuned", tuned))],
            "T1_games", "Win / draw: at most 1.25 / 2.0 times the cost of the same drive without the rival.", widths=[1.5, 1.2, 1.2, 1.1, 1.1])
    R.p(f"<b>Result.</b> The game search is intercepted less often than a follower that simply waits when blocked ({mean(tuned['interceptions'])} against {mean(fol['interceptions'])} times per game), but it is not cheaper: the paired difference in cost ratio is {paired[0]} "
        f"(better in {paired[1]}, worse in {paired[2]} of {paired[3]} games). Dodging saves waiting ({wl['game','with the tank']['waiting cost per game']} against {wl['follow','with the tank']['waiting cost per game']} units per game) but adds more driving "
        f"({wl['game','with the tank']['driving cost per game']} against {wl['follow','with the tank']['driving cost per game']}). It also uses fuel: in {wl['game','with the tank']['losses with roadside help']} of its {wl['game','with the tank']['loss']} losses the van had to be refuelled on the road. "
        f"Without the fuel twist the same drives give {wl['game','without']['loss']} losses, so the tank explains about half of them. A likely reason for the rest: within five plies the rival answers only twice, and it may stand still both times. The search therefore cannot see that the blocker must then move, and it drives around although waiting would be cheaper.")

    R.figure(SHOTS / "report_rival_game.png", "One rival game in the dashboard. The dashed square is the 7x7 window of the search; the striped rival blocks the next cell of the van's route.")

    keep = [x for i, x in enumerate(tt.rows) if i < 3 or x[tt.col("chosen")] == "yes" or i == len(tt.rows) - 1]
    R.table("Weight tuning: the best sets, the chosen one and the worst of 16", ["rival", "fuel", "exits", "cost ratio", "difference to best", "chosen"], [[*x[:5], x[tt.col("chosen")]] for x in keep], "T1_weight_tuning",
            "40 tuning drives, never used for the results above. Several sets cannot be told apart. Among those we chose the one that uses all five features.", widths=[0.6, 0.5, 0.5, 0.8, 1.4, 0.7])

    R.h1("Task 2: Fleet Scheduling as a CSP")
    R.p(f"<b>Model.</b> Each parcel p has one variable X<sub>p</sub> = (vehicle, slot). Consecutive slots of a van form one trip: it leaves the depot full and loaded, delivers, and returns. Before its next trip it needs one empty slot at the depot bay. Table {nxt()} lists the constraints. The first two only limit the domain of a variable (9 values, 3 for cold chain); the others concern whole trips.")
    R.table("Constraints of the fleet schedule", ["", "Rule", "Formula"], [
        ["a", "time window", "first ≤ slot ≤ last"], ["b", "special parcels", "class ∈ capabilities(vehicle)"], ["c", "capacity", "≤ 4 parcels on every trip"],
        ["d", "travel time", "every slot deadline and the return deadline are met, with travel times from the OEL planner"], ["e", "depot", "≤ 1 vehicle reloads per slot"],
        ["f", "fuel twist", "every drive fits the tank, using charging stations, and keeps enough fuel to reach one"]], "docs/task2_csp_model.md", "", widths=[0.2, 1, 3.2])
    R.p("<b>Backtracking</b> chooses the parcel with the fewest remaining values (MRV) and, after each assignment, removes every value that breaks a rule (forward checking). Travel-time and fuel rules may only remove values once no other parcel can join a trip: refuelling is greedy, so an extra stop can bring a van home earlier. "
        "We found this while testing our first, stricter version, which was not strictly sound. <b>Min-conflicts</b> starts from a random complete schedule and repeatedly moves one conflicted parcel to its best value. A separate program replays each schedule cell by cell.")
    R.listing(["BACKTRACK(assignment, domains)", "  if all parcels assigned: return assignment", "  p = parcel with the fewest values left        (MRV)", "  for value in domains[p]:", "    if value breaks a decided rule: continue",
               "    new = domains without values that now break", "          a decided rule                (forward checking)", "    if no domain in new is empty:", "      result = BACKTRACK(assignment + {p: value}, new)", "      if result: return result", "  return failure"])
    R.table("Both methods on both instances", ["instance", "method", "assignments", "time (s)", "result"], [
        ["daily, 31", "backtracking", bt["assignments tried"], bt["run time s"], "solved"], ["daily, 31", "min-conflicts", mc["assignments tried"], mc["run time s"], "solved"],
        ["stress, 149", "backtracking", sbt["assignments tried"], sbt["run time s"], "impossible in one day (proved)"], ["stress, 149", "min-conflicts", smc["assignments tried"], smc["run time s"], f"{smc['parcels scheduled']} parcels, no rule broken"]],
        "T2_csp_methods", "Assignments = values tried (backtracking) or evaluated (min-conflicts).", widths=[1, 1.2, 1, 0.7, 1.6])
    R.p(f"<b>The stress instance does not fit into one day.</b> One bay allows at most 3 + 11 trips, so at most 56 of the 149 parcels fit into a day; backtracking confirms it. We therefore let min-conflicts postpone parcels. Over five seeds it serves {min(served)} to {max(served)} on the first day. "
        f"If postponed parcels continue on the next day, it delivers all 149 in {len(sd.rows)} days without breaking a rule (Table {nxt()}); fewer than three days are impossible.")
    R.table("The whole stress instance with min-conflicts", ["day", "open", "served", "trips", "rules broken"], [[x[sd.col(c)] for c in ("day", "open parcels", "served", "trips", "rules broken")] for x in sd.rows], "T2_stress_days", "Each day was also replayed cell by cell.")
    hh, rr = pick("T2_backtracking_ablation", ["variant", "days solved", A, "run time s (mean ± 95% CI)"], rename={A: "assignments", "run time s (mean ± 95% CI)": "time (s)", "days solved": "solved"})
    R.table("What each part of the backtracking solver contributes (ten days)", hh, rr, "T2_backtracking_ablation", "BT is stopped after 100,000 assignments. FC: forward checking. LCV: least-constraining value first.", widths=[1.5, 0.7, 1.5, 1.1])
    R.p(f"<b>When does each method work better?</b> Over ten daily instances plain backtracking solves {abl['BT']['days solved']} within 100,000 assignments. MRV solves all of them with {mean(abl['BT+MRV'][A])} assignments on average, and forward checking lowers this to {mean(abl['BT+MRV+FC'][A])}. "
        f"Least-constraining-value ordering makes it worse ({mean(abl['BT+MRV+FC+LCV'][A])}), because testing every value costs more than the few dead ends it avoids. Backtracking gives certainty, including proofs that no schedule exists. Min-conflicts is the better choice for repairs and for instances that are too full, but its failure proves nothing.")
    R.figure(FIG / "T2_schedule_gantt.png", "The schedule of day 0. A coloured bar is a trip, a dot is a parcel handed over in that slot, grey: the van loads at the single depot bay.")

    R.figure(FIG / "T2_daily_routes.png", "The trips of this schedule. Many of them pass the same charging stations.", width=3.3)

    R.h1("Task 3: Delivery Risk")
    R.figure(FIG / "T3_network.png", "The Bayesian network. Root nodes show their counted probabilities.")
    R.p(f"<b>Network.</b> Rush hour, public events and bad weather cause congestion; congestion, bad weather and a tired driver cause a delay (Fig. {R.fn}). A simulator with hidden probabilities, which are our own assumptions, produced 5,000 runs, and we estimated each table by counting with add-one smoothing. "
        f"Tables {nxt()} and {nxt(2)} show the two conditional tables. The mean absolute error of the counted congestion table is {mean(row('T3_cpt_error', simulated_runs='5000')['congestion'])}.")
    R.p("<b>Why these tables?</b> In the simulator each cause adds pressure on a logistic scale, so causes reinforce each other but a probability never exceeds one. Rush hour adds the most to congestion because it affects every street, an event slightly less because it is local, and rain or storm the least. For a delay, congestion counts most; bad weather and a tired driver also slow a van on an empty road. "
        "Rush hour is likely in slots 2, 3, 8 and 9, fatigue grows during the day, and events are most frequent in the east, where we place the venue.")
    R.p("The network factorises the joint distribution as P(W) P(R) P(E) P(F) P(C | W, R, E) P(D | C, W, F), with weather W, rush hour R, event E, driver fatigue F, congestion C and delay D. An event has no arrow to the delay, because it delays a van only through the congestion it causes.")
    cg = {tuple(re.findall(r"=(\w+)", r[1])): r[3].split("high ")[1] for r in tab("T3_cpts").rows if r[0] == "congestion"}
    R.table("P(congestion = high) counted from the simulation", ["rush hour", "event", "clear", "rain", "storm"],
            [[a, b, *(cg[w, a, b] for w in ("clear", "rain", "storm"))] for a in ("no", "yes") for b in ("no", "yes")], "T3_cpts", f"Root tables: see Fig. {R.fn}.")
    dl = [r for r in tab("T3_cpts").rows if r[0] == "delay"]
    val = lambda s, k: re.search(rf"{k}=(\w+)", s)[1]                                               # noqa: E731
    pd_ = {(val(r[1], "congestion"), val(r[1], "weather"), val(r[1], "driver_fatigue")): r[3].split("yes ")[1] for r in dl}
    R.table("P(delay = yes) counted from the simulation", ["congestion", "tired", "clear", "rain", "storm"],
            [[c, t, *(pd_[c, w, t] for w in ("clear", "rain", "storm"))] for c in ("low", "high") for t in ("no", "yes")], "T3_cpts", "All tables are in the same file.")
    R.table("Exact answers (pgmpy, variable elimination)", ["query", "answer"], [
        ["P(delay | rain, rush hour)", q("Q1")], ["P(delay | event), weather unknown", q("Q2")], ["P(event | delay)", q("Q3")], ["P(event | congestion high)", q("Q4a")], ["P(event | congestion high, rush hour)", q("Q4b")]], "T3_queries", "", widths=[3, 1])
    R.p(f"<b>Explaining away.</b> A traffic jam raises the probability of an event to {q('Q4a')}. If we then learn that it is rush hour, it falls to {q('Q4b')}: rush hour already explains the jam.")
    e1 = lambda s, n: next(r for r in tab("T3_sampling_vs_exact").rows if r[0] == s and r[1] == str(n))[4]      # noqa: E731
    R.p(f"<b>Rejection sampling</b> (our own) draws complete samples and discards those that contradict the evidence. For the first query the mean error falls from {e1('Q1', 1000)} with 1,000 samples to {e1('Q1', 100000)} with 100,000. Rare evidence is the weak point: "
        f"for a storm, a tired driver and a jam only about 1 % of the samples survive, and 1,000 samples give an error of {e1('Q5', 1000)}.")
    se = tab("T3_sampling_vs_exact").rows
    R.table("Rejection sampling against exact inference (30 repetitions)", ["query", "exact", "error, 1,000", "error, 100,000", "accepted"],
            [[a[0], a[2], a[4], b[4], a[6] + " %"] for a, b in zip(se[::2], se[1::2])], "T3_sampling_vs_exact", "Mean absolute error with 95 % CI. Q5: delay given storm, tired driver and jam.", widths=[0.5, 0.6, 1.3, 1.3, 0.7])
    R.p(f"<b>Risk-aware planning.</b> The city is divided into 7x7 zones. In each slot the network computes P(delay) for each zone from the weather, the clock, the event calendar and the traffic sensor; if the sensor is down, congestion is simply left unobserved. The planner multiplies road costs by 1 + 1.43 P(delay). "
        f"All factors are at least 1, so our A* heuristic stays admissible. On ten days, {min(ch)} to {max(ch)} of 31 depot-parcel routes change. In Fig. {nfig()} the plain route travels {ex[2]} (risk-weighted {ex[3]}) and the risk-aware one {ex[4]} (risk-weighted {ex[5]}).")
    hh, rr = pick("T3_route_changes", ["day", "weather", "zones with an event", "routes changed by risk", "risk-weighted cost saved % (mean)"], rename={"zones with an event": "events", "routes changed by risk": "changed routes", "risk-weighted cost saved % (mean)": "risk cost saved %"})
    R.table("Depot-parcel routes that change because of risk (31 per day)", hh, rr, "T3_route_changes", "Saving: mean over the changed routes, at risk-weighted prices.")
    R.figure(FIG / "T3_route_change.png", f"A route that changes because of risk (day {ex[0]}, parcel {ex[1]}). The redder a zone, the more likely is a delay there.", width=3.3)

    R.h1("Task 4: Integrated System")
    R.p("<b>Day loop.</b> The scheduler assigns the parcels, each van drives its trips cell by cell with the Task 1 driver, and the van with the earliest clock always moves next. Delays are drawn from the hidden truth of the day, which the planner never sees. The rival hunts the nearest van. "
        f"Because slips stretch each drive, a slot lasts 2.4 L in the simulation; this scales all planned times equally and leaves the CSP unchanged. After each disruption, all parcels that are not on board are scheduled again: by backtracking, or by min-conflicts if backtracking finds nothing within 2,000 assignments.")
    log = tab("T4_day_log").rows
    want = ["morning schedule", "is closed", "after road_closure", "breaks down", "no available van", "after vehicle_breakdown", "rival swarm, the", "after rival_swarm"]
    R.table("A day with disruptions (day 0, C2), main events", ["slot", "event"], [next(x for x in log if w in x[1]) for w in want], "T4_day_log", "", widths=[0.5, 4])
    R.listing(["schedule all parcels", "repeat until nothing is left to do:", "  if a disruption is due: apply it, schedule again", "  van = active van with the earliest clock", "  at the depot: queue for the bay, load the next trip",
               "  on the road:", "    choose a move (Alpha-Beta if the rival is near)", "    move, slip or wait; advance clock and fuel", "    after a slip: plan again", "    at a customer: wait for the window, deliver", "    the rival answers if it hunts this van"])
    R.p("<b>Configurations.</b> C0 deals the parcels round-robin and uses only the OEL planner. C1 adds the CSP. C2 adds risk-aware costs. All three play the same 30 days with the same luck, so we compare them in pairs.")
    cols = ["configuration", "on-time rate %", "total route cost", "rival interceptions"]
    ren = {"configuration": "", "on-time rate %": "on time %", "total route cost": "route cost", "rival interceptions": "interceptions"}
    h, r1 = pick("T4_config_comparison", cols, lambda d: d["days"] == "3 disruptions", ren)
    _, r2 = pick("T4_config_comparison", cols, lambda d: d["days"] != "3 disruptions", ren)
    R.table("C0, C1 and C2 over 30 days (mean ± 95 % CI)", h, [["<b>3 disruptions</b>", "", "", ""], *r1, ["<b>normal day</b>", "", "", ""], *r2], "T4_config_comparison", "Student-t intervals. Costs use the same prices for all configurations.", widths=[1.1, 1, 1.4, 1.1])
    hh, rr = pick("T4_config_differences", ["days", "difference", "on-time rate %", "total route cost", "rival interceptions"], rename={"on-time rate %": "on time (points)", "total route cost": "route cost", "rival interceptions": "interceptions"})
    R.table("Paired differences over the same 30 days", hh, [[x[0].replace("3 disruptions", "disrupted").replace("normal day", "normal"), *x[1:]] for x in rr], "T4_config_differences", "* The 95 % interval excludes 0.", widths=[0.8, 0.8, 1.1, 1.3, 1.1])
    R.figure(FIG / "T4_config_comparison.png", "The three configurations with 95 % confidence intervals.")
    R.p(f"<b>Scheduling pays.</b> On disrupted days C1 delivers {dd('C1 - C0')['on-time rate %'].replace(' *', '').strip('+')} percentage points more parcels on time than C0, and {dd('C1 - C0', 'normal')['on-time rate %'].replace(' *', '').strip('+')} on normal days. The price is {dd('C1 - C0')['total route cost'].replace(' *', '').strip('+')} units of route cost. The schedules themselves are not longer: without anything random, the morning plans of C1 cost {pl['paired difference']} units compared with C0 and use {mean(pl_t['C1 CSP'])} instead of {mean(pl_t['C0 round-robin'])} trips. "
        "The extra cost appears only when slips are simulated, and its interval is wide, so we do not read much into it. "
        f"C1 is also intercepted more often ({dd('C1 - C0')['rival interceptions'].replace(' *', '')} per disrupted day). No configuration takes the rival into account when it plans; we did not study why the schedules of C1 meet it more often.")
    R.p(f"<b>Risk-aware costs save some time, but no deliveries.</b> The on-time rate of C2 differs from C1 by {dd('C2 - C1')['on-time rate %']} points on disrupted days and {dd('C2 - C1', 'normal')['on-time rate %']} on normal days. The time lost in delays changes by {dd('C2 - C1')['time lost in delays'].replace(' *', '')} "
        f"and {dd('C2 - C1', 'normal')['time lost in delays'].replace(' *', '')} units. To see the effect without other noise, we switched slips, rival and disruptions off: then risk-aware routes lose less time in delays ({iso['time lost in delays']['paired difference']} units, lower on {iso['time lost in delays']['days lower / higher'].split(' / ')[0]} of 30 days). "
        "The effect is small because most trips have few alternative streets, and delivery windows of three slots absorb it.")
    R.table("Risk-aware routes on their own (no slips, rival or disruptions)", ["", "plain", "risk-aware", "difference"], [[k, v["plain routes (C1)"], v["risk-aware routes (C2)"], v["paired difference"]] for k, v in iso.items()], "T4_risk_isolated", "30 days, mean ± 95 % CI. This check was added after we had seen the result for C2.", widths=[1.1, 1.1, 1.1, 1])
    R.p("<b>The breakdown of V0 is the most serious disruption.</b> No other van may carry cold-chain parcels. The scheduler does not bend this rule; it reports the affected parcels (about three per day) so that the customers can be told.")
    R.figure(SHOTS / "report_live_day.png", "The dashboard page Live day in slot 4 of a disrupted day: road S2 is closed (red and white), V0 has broken down, the grey parcels can no longer be delivered, and two vans wait for a time window. Right: numbers, vans with their tank and load, timeline and log.")

    R.h1("Task 4: LLM Dispatcher")
    R.p("The dispatcher (Gemini) can call four tools: <c>plan_route</c>, <c>simulate</c>, <c>reschedule</c> and <c>query_risk</c>. Before a tool runs, a validator checks that the arguments have the right type, that each vehicle, parcel, segment, district and slot exists, and that every number appeared in the request or in an earlier tool result.")
    import json
    reqs = json.loads((ROOT / "src/project/dispatcher/requests_10.json").read_text(encoding="utf-8"))
    good = {x[0]: x[tab("T4_dispatcher_runs").col("success (validator ON)")] for x in tab("T4_dispatcher_runs").rows}
    R.table("The ten test requests", ["request", "ok"], [[q_["text"], good[q_["id"]].lower()] for q_ in reqs], "T4_dispatcher_runs", "Validator on. The answer keys are never shown to the model.", widths=[5, 0.5])
    R.table("Dispatcher results", ["requests", "validator on", "validator off"], [["10 test requests", f"{on} / {tot}", f"{off} / {tot}"], [f"{ptot} probes with missing or impossible details", f"{pon} / {ptot}", f"{poff} / {ptot}"]], "T4_dispatcher_runs, T4_dispatcher_probes",
            "Success = the right calls with the right arguments, and a final answer with the correct figures and no invented unit.", widths=[2.4, 1, 1])
    R.p(f"<b>Findings.</b> (1) In the ten test requests the model always chose the right tools and arguments. (2) If a detail was missing, it invented one: asked whether the south is risky “right now”, it silently used slot 0. In our probes this happened three times, and once it passed on a vehicle that does not exist. With the validator the calls were blocked and the model asked back; without it the customer received a confident answer to a question nobody had asked. "
        f"(3) The validator cannot check the final sentence: in {int(tot) - int(on)} of the ten answers the model added the unit “minutes”, which no tool had returned. (4) It mostly ignored the instruction to state a thought before each call. (5) It correctly refused to give cold-chain parcels to V2. "
        "One probe was first marked as failed because our answer key was too strict; we corrected the key.")

    fl = [x for x in tab("T4_dispatcher_failures").rows if x[2] != "no thought given" and "wrong tool" not in x[2]]
    seen, rows_ = set(), []
    for x in fl:
        k = (x[0], x[2].split(" (")[0])
        if k not in seen:
            seen.add(k)
            rows_.append([x[0], x[2].split(" (")[0], x[3].split(" Do not guess")[0]])
    R.table("Failures of the language model", ["id", "kind", "detail"], rows_, "T4_dispatcher_failures", "p: test requests, x: probes. One line per request and kind; missing thoughts are left out.", widths=[0.4, 1.1, 3])
    R.p("The following excerpt shows probe x02 with the validator switched on. Without it, the model answered that the risk is medium “right now (slot 0)”.")
    keep = []
    for ln in (HERE / "traces" / "T4_dispatcher_x02_on.md").read_text(encoding="utf-8").splitlines():
        if ln.startswith((">", "**Thought", "**Action")):
            keep.append(ln.replace("**", "").replace("`", "").replace("Thought / answer 1: (none)", "").strip("> "))
        elif ln.startswith("**Observation"):
            keep.append("Observation: rejected_by_validator, " + re.search(r"invented_value[^\"]*", ln)[0])
    R.listing([ln[i:i + 62] for ln in keep if ln for i in range(0, len(ln), 62)])

    R.h1("Dashboard and Reproducibility")
    R.p("The Streamlit dashboard has seven pages. <b>Schedule and routes</b> plays the plan of the morning without any surprise, and shows it as a timetable and on the map. <b>Live day</b> plays what really happens to that plan: slips, charging, the rival and the disruptions. "
        "<b>Risk</b> compares the normal and the risk-aware route and their prices, <b>Rival game</b> replays one game turn by turn, <b>Dispatcher</b> shows each answer with the tool calls behind it (Fig. " + str(nfig()) + "), and <b>Results</b> holds every table and figure. "
        "Python computes everything and records it; the browser only plays the recording back, and tests check that both show the same moves, times and costs. A button <b>What if?</b> changes one parameter and marks the page, so that nobody takes the result for our instance.")
    R.figure(SHOTS / "report_dispatcher.png", "The dispatcher refuses to give cold-chain parcels to V2 and shows the tool call that led to the answer.")
    R.p("The names and CMS IDs of the group appear on each screen, table and figure. One command, <c>python run_all.py</c>, reproduces all results; <c>--viva</c> reruns a short version of every task for one "
        "changed parameter in one to two minutes. All random choices are seeded with our CMS IDs. Language model answers are cached, so they can be replayed without a key.")

    R.h1("Limitations")
    R.table("Rules we had to choose ourselves", ["rule", "choice", "reason"], [
        ["Slot length", "L = 495, 2.4 L with slips", "median real round trip; measured slowdown"], ["Reload", "one empty slot at the bay", "reading of “uses the depot”"], ["Canister", "40 units, only after slips", "some hops need 157 of 160 units"],
        ["Road help", "250 time units", "about half a slot"], ["Rival hunt", "20 moves near a van", "otherwise a van can be blocked for ever"], ["Delay", "a delayed zone takes twice as long", "assumption"], ["Sensors", "work 70 % of the time", "assumption"]],
        "progress/DECISIONS.md", "", widths=[0.8, 1.6, 2])
    R.bullets(["The probabilities in the risk simulator are assumptions. The network recovers them, but it says nothing about a real city.",
               "Several rules are ours because the task leaves them open: slot length, reload slot, emergency canister, roadside refuelling and the end of a rival hunt. They change absolute numbers, less so the comparisons.",
               "The CSP looks for a valid schedule, not for the cheapest one. It only prefers nearby parcels when it chooses a value.",
               "Drives use a fast refuelling policy, not the exact search over position and fuel. It never plans an impossible drive, but it can miss a cheaper one.",
               "Ten requests and six probes with one language model are a small test. They show which failures occur, not how often."])

    R.h1("Ethics")
    R.p("<b>Who is affected if the risk model delays some neighbourhoods?</b> A risk factor makes some areas more expensive to enter. If a company used it to decide who is served first, people in areas with many events or broken traffic sensors would wait longer again and again. They would not know why, and they could not object. The effect can also reinforce itself: fewer visits give less data about an area, and the model stays uncertain about it. "
        "Some of the people there may depend on deliveries more than others, for example if they cannot travel to a shop themselves.")
    fd = tab("T4_by_district")
    R.p("We checked this in our own system (Table " + nxt() + "). For each district we compared the on-time rate with and without the risk model on the same 30 days. " + (
        "No district shows a measurable disadvantage, but the intervals are wide, so a small one could remain hidden." if not any(x[fd.col("C2 - C1 (points)")].startswith("-") and "*" in x[fd.col("C2 - C1 (points)")] for x in fd.rows) else
        "At least one district is served measurably worse with the risk model, which a company would have to correct before using it."))
    R.table("On-time rate per district with and without the risk model", ["district", "C1 %", "C2 %", "C2 - C1"], [[x[0], x[fd.col("C1 on-time %")], x[fd.col("C2 on-time %")], x[fd.col("C2 - C1 (points)")]] for x in fd.rows], "T4_by_district", "Disrupted days, mean ± 95 % CI.", widths=[0.8, 1.1, 1.1, 1.1])
    R.p("<b>Safeguards.</b> Risk changes only the <i>route</i>. It never changes a parcel's window, its priority or whether it is delivered, and the scheduler does not see it. Before real use, this district check should run every month, and customers should be told the reason for a delay.")
    R.p("<b>Who is affected by a confident but wrong dispatcher?</b> A wrong answer can send a van to the wrong place, or let a customer wait for medicine that no van can carry. The user cannot see that a figure was invented, because the sentence sounds the same. Our probes show that this happens: the model assumed a time slot and a unit that nobody had given. "
        "Our safeguards are: every argument is checked before a tool runs, and values nobody mentioned are blocked; the tools compute all figures, not the model; hard rules such as the cold chain are part of the scheduler, where no request can switch them off; parcels that cannot be delivered are reported openly; and every call is logged. The final sentence is not checked, so a person must confirm each change to the fleet.")
    R.p("<b>Drivers</b> are affected too. Fatigue is an input to our network. It must be used to plan breaks, not to rank or punish people, and drivers should know that it is recorded.")

    R.h1("Conclusion")
    R.p("Combining the four techniques gave a working control tower, but they did not contribute equally. The CSP schedule made a large, clear difference. Alpha-Beta and risk-aware costs work as designed, but the detours of the first cost more than waiting, and the delivery windows absorb the little time that the second saves. For the dispatcher, a simple check on where a number came from was the most useful safeguard.")
    R.h1_plain("Team Contributions")
    R.p("[To be completed by the group: who worked on which task.]")
    R.h1_plain("References")
    R.references(["S. Russell and P. Norvig, <i>Artificial Intelligence: A Modern Approach</i>, 4th ed. Pearson, 2021.",
                  "S. Minton, M. D. Johnston, A. B. Philips, and P. Laird, “Minimizing conflicts: a heuristic repair method for constraint satisfaction and scheduling problems,” <i>Artificial Intelligence</i>, vol. 58, pp. 161-205, 1992.",
                  "J. Pearl, <i>Probabilistic Reasoning in Intelligent Systems</i>. Morgan Kaufmann, 1988.",
                  "A. Ankan and A. Panda, “pgmpy: Probabilistic graphical models using Python,” in <i>Proc. 14th Python in Science Conf.</i>, 2015.",
                  "S. Yao et al., “ReAct: Synergizing reasoning and acting in language models,” in <i>Proc. ICLR</i>, 2023.",
                  "E. B. Wilson, “Probable inference, the law of succession, and statistical inference,” <i>J. Amer. Statist. Assoc.</i>, vol. 22, pp. 209-212, 1927."])
    return R


def main():
    print(stamp())
    R = build()
    docx = HERE / "Project_report.docx"
    R.save(docx)
    print("wrote", docx)
    if "--no-pdf" not in sys.argv:
        pages = to_pdf(docx, HERE / "Project_report.pdf")
        print("pages (counted by Word):", pages)
        if pages is not None and not 8 <= pages <= 10:
            print("WARNING: the task asks for 8 to 10 pages")


if __name__ == "__main__":
    main()

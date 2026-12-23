"""Data for the animated city maps of the dashboard. No streamlit here, so everything can be tested directly.

Two pages do the drawing; both only play back numbers that Python sends, they compute no route, cost or outcome:
  app/fleet_map.html   several vans on one clock (Live day), or several routes on one map (Schedule, Risk)
  app/city_map.html    the OEL page: one van, turn by turn (Rival game, a trip planned by the dispatcher)
The houses, roads, water, depot, stations and vehicles are the OEL's own painters: fleet_html() copies that part of the script out of
city_map.html, so both pages always look the same and there is only one version of the drawing code.

  day_html(res, ...)      a recorded day (run_day(..., trace=True).tape)
  plan_html(inst, ...)    the morning schedule, driven exactly as planned
  routes_html(inst, ...)  the planned trips of a schedule
  risk_html(...)          P(delay) per zone and two routes
  game_html(...)          a recorded rival game
  trip_html(...)          one trip in a given order
"""
from __future__ import annotations

import json
import re

from src import config as C
from src import ui_backend as U
from src.project import api, city
from src.project.csp.model import evaluate_vehicle, items_by_vehicle

TEMPLATE = C.ROOT / "app" / "fleet_map.html"
PAINT_MARK = "/*OEL_PAINTERS*/"
VAN_COLOURS = ("#1767c9", "#e8710a", "#d6268c", "#0a8f8f", "#7a5c3a")       # checked for colour-blind readers on light and dark
PLAIN_COLOUR, RISK_COLOUR = "#1767c9", "#e8710a"
CLASS_NAMES = {"standard": "standard", "fragile": "fragile", "cold_chain": "cold chain", "hazmat": "hazmat"}
SETUP_NAMES = {"C0": "C0: OEL planner only", "C1": "C1: with schedule", "C2": "C2: schedule + risk-aware roads"}
TERRAINS = ("road", "grass", "mud", "ford")


# ------------------------------------------------------------------ the page
def painters() -> str:
    """The drawing functions of the OEL map (terrain, depot, station, arrows, vehicles, pins)."""
    page = U.CITY_TEMPLATE.read_text(encoding="utf-8")
    a, b = (re.search(rf"// -+ {t}", page).start() for t in ("small drawing helpers", "playback state and camera"))
    return page[a:b]


def fleet_html(payload) -> str:
    """The page with the payload inside. '<' is escaped so that no text in the data can end the script tag."""
    text = json.dumps(payload, default=int, separators=(",", ":")).replace("<", "\\u003c")
    return TEMPLATE.read_text(encoding="utf-8").replace(PAINT_MARK, painters()).replace(U.CITY_MARK, text)


def _idx(cell):
    return int(cell[0]) * C.INSTANCE.n + int(cell[1])


def _city(oel_cfg, dark) -> dict:
    ct = api.city(oel_cfg)
    ban = ct.one_way.forbidden if ct.one_way else set()
    return {"grid": ct.grid.tolist(), "names": TERRAINS, "costs": [C.INSTANCE.terrain_cost[k] for k in TERRAINS], "start": ct.depot,
            "stations": sorted(c for c in ct.stations if c != ct.depot), "one_way": sorted((b, a) for a, b in ban if (b, a) not in ban),
            "capacity": ct.capacity, "dark": bool(dark), "stamp": C.stamp(), "classes": CLASS_NAMES}


def _vans(pcfg):
    return [{"name": f"V{v}", "colour": VAN_COLOURS[v % len(VAN_COLOURS)], "carries": [CLASS_NAMES[k] for k in caps]} for v, caps in enumerate(pcfg.vehicle_capabilities)]


def _parcels(parcels):
    return [{"id": p.pid, "p": p.dest, "cls": p.cls, "first": p.first, "last": p.last} for p in parcels]


# ------------------------------------------------------------------ a day
EVENT_TEXT = [                                                                      # simulator log -> plain sentence, kind (first match wins)
    (r"C0: parcels handed out.*", "Parcels handed out in turn, without a schedule (C0).", "info"),
    (r"morning schedule: (\S+) \((.*?)\), (\d+) parcels scheduled(.*)", r"Morning schedule ready: \3 parcels planned by \1\4.", "info"),
    (r"schedule after (\w+): C0 hands out the (\d+) open parcels.*", r"After the \1: \2 open parcels handed out again.", "info"),
    (r"schedule after (\w+): (\S+) \((.*?)\), (\d+) parcels scheduled(.*)", r"New schedule after the \1: \4 parcels\5.", "info"),
    (r"slot \d+: road segment (S\d) is closed", r"Road \1 is closed.", "bad"),
    (r"slot \d+: (V\d) breaks down with parcels \[(.*)\] on board.*", r"\1 breaks down. Its parcels \2 go back to the depot.", "bad"),
    (r"slot \d+: (V\d) breaks down", r"\1 breaks down.", "bad"),
    (r"slot \d+: rival swarm.* makes (\d+) moves.*", r"Rival swarm: the rival now makes \1 moves per turn.", "bad"),
    (r"no available van can carry parcels \[(.*?)\].*", r"No other van can carry parcels \1. The customers are told.", "bad"),
    (r"(V\d) leaves the depot with parcels \[(.*)\]", r"\1 leaves the depot with parcels \2.", "plain"),
    (r"(V\d) is back at the depot", r"\1 is back at the depot.", "plain"),
    (r"(V\d) ran out of range.*", r"\1 cannot reach a charging station. A service car brings fuel.", "plain"),
    (r"(V\d) delivers parcel (\d+) \((\w+)\) on time", r"\1 delivers parcel \2 (\3) on time.", "good"),
    (r"(V\d) delivers parcel (\d+) \((\w+)\) LATE", r"\1 delivers parcel \2 (\3) late.", "warn"),
]


def event_text(raw: str) -> tuple:
    """(sentence, kind) for one line of the simulator's log."""
    for pattern, text, kind in EVENT_TEXT:
        m = re.fullmatch(pattern, raw)
        if m:
            return m.expand(text).replace("_", " "), kind
    return raw[0].upper() + raw[1:], "info"


def _rival_moves(tape, start, slide=5.0):
    """The rival answers right after a move of the van it hunts. On the map that answer takes `slide` clock units (the cheapest cell costs 5,
    so it is always finished before the van's next move ends). Returns [(start, end, from, to)] and [(clock, hunting?)]."""
    moves, awake, pos, free = [], [(0.0, 1)], start, 0.0
    for t, what in tape.rival:
        if isinstance(what, str):                                                   # it finishes its last move before it rests
            awake.append((round(max(t, free, awake[-1][0]), 1), int(what == "hunt")))
            continue
        t = max(t, free)
        for k, cell in enumerate(what):
            a = t + slide * k / len(what)
            free = t + slide * (k + 1) / len(what)
            if cell != pos:
                moves.append((round(a, 1), round(free, 1), _idx(pos), _idx(cell)))
                pos = cell
    return moves, awake


def day_payload(res, pcfg, cond=None, dark=False, at=0.0) -> dict:
    """Everything fleet_map.html needs to play a recorded day. `at` = slot at which the page opens."""
    if res.tape is None:
        raise ValueError("run_day(..., trace=True) is needed for the animated map")
    from src.project.rival.drive import HUNT
    tape, code = res.tape, {"ok": 0, "slip": 1, "wait": 2}
    vans = _vans(pcfg)
    for v, van in enumerate(vans):
        van["steps"] = [(round(a, 1), round(b, 1), _idx(c), f, code[o], round(cost), int(hit), int(late)) for a, b, w, c, f, o, cost, hit, late in tape.steps if w == v]
        van["phases"] = [(0, "depot", [])] + [(round(t, 1), what, load) for t, w, what, load in tape.phases if w == v]
        van["plans"] = [(round(t, 1), [_idx(c) for c in cells]) for t, w, cells in tape.plans if w == v]
    parcels = _parcels(res.parcels)
    for p, q in zip(res.parcels, parcels):
        q |= {"t": round(res.delivered[p.pid], 1), "van": res.by_van[p.pid], "late": not res.on_time(p.pid)} if p.pid in res.delivered else {"t": None}
    lost = next((t for t, e in res.events if e.startswith("no available van")), None)
    moves, awake = _rival_moves(tape, res.rival_start) if res.rival_start is not None else ([], [])
    rests = [(t, f"The rival gives up after {HUNT} tries. It parks and rests for a while.", "plain") for t, hunts in awake if not hunts]
    events = sorted([(round(t, 1), *event_text(e)) for t, e in res.events] + rests, key=lambda e: e[0])
    end = max([b for _, b, *_ in tape.steps] + [t for t, *_ in tape.phases] + [t for t, _ in res.events] + [pcfg.horizon_slots * res.slot])
    out = _city(_key(pcfg), dark) | {
        "mode": "day", "key": f"{res.setup}{res.day}{hash(pcfg)}", "title": f"Day {res.day}", "setup": SETUP_NAMES.get(res.setup.name, res.setup.name), "slot": res.slot,
        "slots": pcfg.horizon_slots, "end": round(end, 1), "at": at, "vans": vans, "parcels": parcels, "events": events, "tank": api.city(_key(pcfg)).capacity,
        "lost": {"t": lost, "ids": list(res.unservable)}, "closure": None, "rival": None, "marks": []}
    if res.setup.disruptions:
        for d in pcfg.disruptions:
            name = {"road_closure": f"S{d.target} closed", "vehicle_breakdown": f"V{d.target} breaks down", "rival_swarm": "rival swarm"}.get(d.kind)
            if name:
                out["marks"].append((round(d.slot * res.slot, 1), name))
            if d.kind == "road_closure":
                out["closure"] = {"t": round(d.slot * res.slot, 1), "cells": sorted(city.segment_cells(d.target, _key(pcfg)))}
    if res.rival_start is not None:
        out["rival"] = {"start": _idx(res.rival_start), "moves": moves, "awake": awake}
    if cond is not None:
        out["zones"] = _zones(cond, range(pcfg.horizon_slots))
        out["sky"] = [_sky(cond, s) for s in range(pcfg.horizon_slots)]
    return out


def _key(pcfg):
    from src.project.rival.drive import cfg_key
    return cfg_key(pcfg.oel)


def _sky(cond, slot):
    from src.project.risk import world_sim as W
    return W.STATES["weather"][cond.weather] + (", rush hour" if W.STATES["rush_hour"][cond.rush[slot]] == "yes" else "")


def _zones(cond, slots):
    zs = list(city.zones())
    return {"size": city.ZONE_SIZE, "at": zs, "p": {s: [round(cond.p_delay(z, s), 3) for z in zs] for s in slots}}


def day_html(res, pcfg, cond=None, dark=False, at=0.0) -> str:
    return fleet_html(day_payload(res, pcfg, cond, dark, at))


# ------------------------------------------------------------------ routes on one map
def run_cells(inst, run) -> list:
    """All cells one planned trip drives through, stations included."""
    pts, fuel, cells = list(run.trip.route_points), None, [run.trip.route_points[0]]
    fragile = {q for q in run.trip.order if inst.by_pid[q].cls == "fragile"}
    for i, (a, b) in enumerate(zip(pts, pts[1:])):
        model = inst.model.with_(fragile=True) if fragile else inst.model
        lg = api.leg(a, b, fuel, model)
        cells += lg.cells(a, b, model)[1:]
        fuel = lg.arrive_fuel
        if i < len(run.trip.order):
            fragile.discard(run.trip.order[i])
    return cells


def plan_payload(inst, assignment, pcfg, dark=False, title="The plan", key="") -> dict:
    """The schedule as an animation: every van drives its planned trips, with no slip, no rival and no delay. Same rules as model.simulate_trip
    (a van that is early waits for its slot), so every delivery and every return happens at the time the schedule checker used."""
    ct, L, vans, events, done, end = api.city(_key(pcfg)), inst.slot_len, _vans(pcfg), [], {}, inst.horizon * inst.slot_len
    for van in vans:
        van |= {"steps": [], "phases": [(0, "depot", [])], "plans": []}
    for vid, items in sorted(items_by_vehicle(assignment).items()):
        van, name, cost = vans[vid], vans[vid]["name"], 0.0
        for run in evaluate_vehicle(inst, vid, items).runs:
            load, slot_of, pos, fuel, tank, t = list(run.trip.order), {p: s for s, p in run.items}, inst.depot, None, ct.capacity, run.depart
            if run.bay_slot is not None:
                van["phases"].append((run.bay_slot * L, "loading", list(load)))
                events.append((run.bay_slot * L, f"{name} loads parcels {', '.join(map(str, load))} at the depot.", "plain"))
            van["phases"].append((t, "driving", list(load)))
            events.append((t, f"{name} leaves the depot with parcels {', '.join(map(str, load))}.", "plain"))
            for pid in [*load, None]:
                model = inst.model.with_(fragile=True) if any(inst.by_pid[q].cls == "fragile" for q in load) else inst.model
                dest = inst.depot if pid is None else inst.by_pid[pid].dest
                lg = api.leg(pos, dest, fuel, model)
                cells = lg.cells(pos, dest, model)
                van["plans"].append((t, [_idx(c) for c in cells]))
                for c in cells[1:]:
                    cost += model.step(ct, c)
                    tank = None if tank is None else ct.capacity if c in ct.stations else tank - ct.terrain[c]
                    van["steps"].append((t, t + ct.terrain[c], _idx(c), tank, 0, round(cost), 0, 0))
                    t += ct.terrain[c]
                pos, fuel = dest, lg.arrive_fuel
                if pid is None:
                    van["phases"].append((t, "depot", []))
                    events.append((t, f"{name} is back at the depot.", "plain"))
                    continue
                if t < slot_of[pid] * L:
                    van["phases"].append((t, "door", list(load)))
                    t = slot_of[pid] * L
                done[pid] = (t, vid, slot_of[pid])
                load.remove(pid)
                van["phases"].append((t, "driving", list(load)))
                events.append((t, f"{name} delivers parcel {pid} ({CLASS_NAMES[inst.by_pid[pid].cls]}) in slot {slot_of[pid]}, as planned.", "good"))
    parcels = [q | ({"t": done[q["id"]][0], "van": done[q["id"]][1], "slot": done[q["id"]][2], "late": False} if q["id"] in done else {"t": None}) for q in _parcels(inst.parcels)]
    return _city(_key(pcfg), dark) | {"mode": "day", "plan": True, "key": f"plan{key}", "title": title, "setup": "", "slot": L, "slots": inst.horizon, "end": end, "at": 0, "vans": vans, "parcels": parcels,
                                    "events": sorted(events, key=lambda e: e[0]), "tank": ct.capacity, "lost": {"t": None, "ids": []}, "closure": None, "rival": None, "marks": []}


def plan_html(inst, assignment, pcfg, dark=False, title="The plan", key="") -> str:
    return fleet_html(plan_payload(inst, assignment, pcfg, dark, title, key))


def routes_payload(inst, assignment, pcfg, dark=False, title="Planned trips") -> dict:
    lines, vans = [], _vans(pcfg)
    parcels = _parcels(inst.parcels)
    for vid, items in sorted(items_by_vehicle(assignment or {}).items()):
        for k, run in enumerate(evaluate_vehicle(inst, vid, items).runs):
            if not (run.trip and run.trip.ok):
                continue
            lines.append({"colour": vans[vid]["colour"], "cells": [_idx(c) for c in run_cells(inst, run)], "name": f"V{vid}, trip {k + 1}", "van": vid, "shift": (vid - 1) * 0.16,
                          "text": (f"Slots {run.first} to {run.last}" if run.last > run.first else f"Slot {run.first}") + f". Parcels {', '.join(map(str, run.trip.order))}.", "ids": list(run.trip.order)})
    for q in parcels:
        got = (assignment or {}).get(q["id"])
        if got and got[0] != "defer":
            q |= {"van": got[0], "slot": got[1]}
    return _city(_key(pcfg), dark) | {"mode": "lines", "title": title, "note": "Click a trip to see only that one. Trips go through a charging station when the tank needs it.",
                                    "vans": vans, "parcels": parcels, "lines": lines}


def routes_html(inst, assignment, pcfg, dark=False, title="Planned trips") -> str:
    return fleet_html(routes_payload(inst, assignment, pcfg, dark, title))


def risk_payload(cond, slot, parcel, pcfg, dark=False) -> dict:
    from src.project.risk import risk_costs
    m, ct = api.CostModel(risk=risk_costs.risk_layer(cond, slot, pcfg)), api.city(_key(pcfg))
    lines = []
    for name, model, colour in (("Normal route", api.PLAIN, PLAIN_COLOUR), ("Risk-aware route", m, RISK_COLOUR)):
        lg = api.leg(pcfg.depot, parcel.dest, None, model, _key(pcfg))
        if not lg.ok:
            continue
        cells = lg.cells(pcfg.depot, parcel.dest, model, _key(pcfg))
        risk = sum(ct.terrain[c] * cond.p_delay(city.zone_of(c), slot) for c in cells[1:]) / max(1, sum(ct.terrain[c] for c in cells[1:]))
        price = lg.burn * (1 + pcfg.risk_lambda * risk)                                # = the sum of c x (1 + lambda x P(delay)) over the cells
        lines.append({"colour": colour, "cells": [_idx(c) for c in cells], "name": name, "shift": -0.12 if model is api.PLAIN else 0.12, "burn": lg.burn, "risk": risk, "price": price,
                      "text": f"Travel time {lg.burn:g}, average chance of delay on the way {100 * risk:.0f}\u00a0%. Price with risk: {lg.burn:g} x (1 + {pcfg.risk_lambda:g} x {risk:.2f}) = {price:.0f}."})
    if len(lines) == 2:
        a, b = lines
        why = ("Both routes are the same: here no detour is worth it." if a["cells"] == b["cells"] else
               f"The planner takes the route with the lowest price. The risk-aware route is {b['burn'] - a['burn']:g} units longer, but its price is {a['price'] - b['price']:.0f} lower, because it avoids risky zones.")
    else:
        why = ""
    return _city(_key(pcfg), dark) | {"mode": "lines", "title": f"Chance of delay in slot {slot}", "note": f"{_sky(cond, slot).capitalize()}. A redder zone means a delay is more likely there.",
                                    "vans": [], "parcels": _parcels([parcel]), "lines": lines, "zones": _zones(cond, [slot]), "zone_slot": slot, "why": why,
                                    "facts": {"title": "Average chance of a delay per district", "rows": [(d.capitalize(), f"{100 * cond.district_p_delay(d, slot):.0f} %") for d in city.DISTRICTS]}}


def risk_html(cond, slot, parcel, pcfg, dark=False) -> str:
    return fleet_html(risk_payload(cond, slot, parcel, pcfg, dark))


# ------------------------------------------------------------------ one van on the OEL page
def _oel_payload(oel_cfg, dark, stops, frames, title, **more):
    capacity = more.pop("capacity", api.city(oel_cfg).capacity)
    return _city(oel_cfg, dark) | {"stops": stops, "frames": frames, "title": title, "route": None, "game": False, "follow": False, "outcome": None, "capacity": capacity, "wide": True} | more


def game_html(oel_cfg, start, goal, rival, log, outcome, title, dark=False) -> str:
    """One rival game (the log of play_drive) turn by turn."""
    from src.project.rival.drive import CANISTER, HUNT
    full = api.city(oel_cfg).capacity
    full = None if full is None else full + CANISTER
    frames, last = [{"p": start, "rival": rival, "ev": "", "cost": 0, "fuel": full, "replans": 0, "wp": goal}], rival
    for p, r, ev, cost, fuel, hit, replans, wp in log:                              # r = None: the rival has given up (D-24). It stays on the map, parked where it stopped
        frames.append({"p": p, "rival": r or last, "ev": ev, "cost": cost, "fuel": fuel, "hit": bool(hit), "replans": replans, "wp": wp} | ({} if r else {"parked": True}))
        last = r or last
    return U.city_html(_oel_payload(oel_cfg, dark, [{"p": goal, "fragile": False, "label": "G", "name": "Goal", "done": "The van reached its goal"}], frames, title, game=True, follow=True,
                                    outcome=outcome and {"kind": outcome[0], "text": outcome[1]}, window=C.DEFAULT.window_size, capacity=full,
                                    intro="The van is ready. The rival wants to block it. Press Play to start.",
                                    gave_up=f"The rival gives up after {HUNT} tries and parks at the roadside. The van can pass now."))


def trip_frames(pcfg, by_pid, order, risk=None) -> list:
    """The trip depot -> parcels in `order` -> depot as playback frames, driven with the same legs as the dispatcher's plan_route."""
    ct, pos, fuel, cost = api.city(_key(pcfg)), pcfg.depot, None, 0.0
    tank = ct.capacity
    frames = [{"p": pos, "rival": None, "ev": "", "cost": 0, "fuel": tank}]
    for i, pid in enumerate([*order, None]):
        model = api.CostModel(fragile=any(by_pid[q].cls == "fragile" for q in order[i:]), risk=risk)
        dest = pcfg.depot if pid is None else by_pid[pid].dest
        lg = api.leg(pos, dest, fuel, model)
        for c in lg.cells(pos, dest, model)[1:]:
            cost += model.step(ct, c)
            tank = None if tank is None else ct.capacity if c in ct.stations else tank - ct.terrain[c]
            frames.append({"p": c, "rival": None, "ev": "move", "cost": round(cost, 1), "fuel": tank})
        pos, fuel = dest, lg.arrive_fuel
    return frames


def trip_html(pcfg, by_pid, order, title, risk=None, dark=False) -> str:
    frames = trip_frames(pcfg, by_pid, order, risk)
    stops = [{"p": by_pid[p].dest, "fragile": by_pid[p].cls == "fragile", "label": str(p), "name": f"Parcel {p}"} for p in order]
    return U.city_html(_oel_payload(_key(pcfg), dark, stops, frames, title, route=[f["p"] for f in frames]))

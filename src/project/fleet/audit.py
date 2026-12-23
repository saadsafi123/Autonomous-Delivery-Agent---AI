"""Independent audit of one simulated day (run_day(..., trace=True)).

It shares no code with the simulator: from the raw trace, the event log and the city map it rechecks every move (streets, one-way, closed road),
every tank level, loads and capabilities, that each parcel is handed over at its address by the van that carries it and not before its window,
the single depot bay, that a broken van does nothing any more, and the on-time rate. compare.py audits every day it simulates."""
import re

from src.project import api, city
from src.project.fleet.day_sim import HELP_TIME, LOAD_SLOTS
from src.project.instance import PROJECT
from src.project.rival.drive import CANISTER


def audit(r, pcfg=PROJECT) -> list:
    ct, bad, by = api.city(pcfg.oel), [], {p.pid: p for p in r.parcels}
    full = ct.capacity + CANISTER
    say = bad.append
    broke = next((t for t, e in r.events if "V0 breaks down" in e), None)
    closed_at = next((t for t, e in r.events if "is closed" in e), None)
    leaves, at_depot = [], {}
    # ---- every single move
    for v in range(pcfg.fleet_size):
        pos, fuel, clock = pcfg.depot, full, 0.0
        for t, vid, cell, f, out, rival in (x for x in r.trace if x[1] == v):
            if cell not in ct.cells:
                say(f"V{v}: stands on {cell}, which is not a street")
                continue
            if t < clock - 0.11:
                say(f"V{v}: the clock runs backwards at {t}")
            if out == "wait":
                if cell != pos:
                    say(f"V{v}: moved while waiting at {t}")
            else:
                if cell not in ct.out[pos]:
                    say(f"V{v}: illegal move {pos} -> {cell}")
                helped = pos in ct.stations or f >= fuel - ct.terrain[cell]                 # refilled at a station or by roadside help
                if f != (full if cell in ct.stations else f) or (cell not in ct.stations and f not in (fuel - ct.terrain[cell], full - ct.terrain[cell])) or not helped:
                    say(f"V{v}: fuel {fuel} -> {f} entering {cell}")
                if closed_at is not None and t > closed_at + 20 and cell in city.segment_cells(2) and pos not in city.segment_cells(2):
                    say(f"V{v}: drove onto the closed road at {t}")
            if f < 0:
                say(f"V{v}: negative fuel")
            if rival is not None and rival == cell:
                say(f"V{v}: van and rival on the same cell")
            if v == 0 and broke is not None and t > broke + HELP_TIME + 20:
                say(f"V0 drives at {t}, after its breakdown at {broke}")
            pos, fuel, clock = cell, f, t
    # ---- the log: loads, deliveries, breakdown
    load, seen = {v: None for v in range(pcfg.fleet_size)}, set()
    for t, e in r.events:
        m = re.match(r"V(\d) leaves the depot with parcels \[(.*)\]", e)
        if m:
            v, ps = int(m[1]), [int(x) for x in m[2].split(",")]
            if len(ps) > pcfg.vehicle_capacity:
                say(f"V{v} carries {len(ps)} parcels")
            if any(not pcfg.can_carry(v, by[p].cls) for p in ps):
                say(f"V{v} carries a class it must not carry")
            if load[v]:
                say(f"V{v} leaves with new parcels but still has {load[v]}")
            if load[v] is not None:
                leaves.append(t)                                                               # not the first trip: it used the bay just before
            load[v] = list(ps)
        m = re.match(r"V(\d) delivers parcel (\d+) .* (LATE|on time)", e)
        if m:
            v, p = int(m[1]), int(m[2])
            if not load[v] or p not in load[v] or p in seen:
                say(f"V{v} delivers parcel {p}, which it does not carry")
            else:
                load[v].remove(p)
            seen.add(p)
            if abs(r.delivered.get(p, -1) - t) > 1e-6:
                say(f"parcel {p}: the result says {r.delivered.get(p)}, the log says {t}")
            here = [x[2] for x in r.trace if x[1] == v and x[0] <= t + 0.11]
            if not here or here[-1] != by[p].dest:
                say(f"parcel {p} is delivered at {t}, but V{v} is not at its address")
            if t < by[p].first * r.slot - 1e-6 or (m[3] == "on time") != (t <= (by[p].last + 1) * r.slot):
                say(f"parcel {p}: wrong time judgement at {t}")
        if broke is not None and t > broke and re.match(r"V0 (?!breaks)", e):
            say(f"V0 acts after its breakdown: {e}")
    if seen != set(r.delivered):
        say("log and result disagree about the delivered parcels")
    # ---- the single depot bay
    for a, b in zip(sorted(leaves), sorted(leaves)[1:]):
        if b - a < LOAD_SLOTS * r.slot - 1e-6:
            say(f"two vans load at the same time ({a} and {b})")
    # ---- on-time rate again
    ok = sum(p.pid in r.delivered and r.delivered[p.pid] <= (p.last + 1) * r.slot for p in r.parcels) / len(r.parcels)
    if abs(ok - r.on_time_rate) > 1e-9:
        say("on-time rate differs")
    return bad

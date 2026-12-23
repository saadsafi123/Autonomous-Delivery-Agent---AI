"""C0, "OEL planner only" (D-13): no schedule. Parcels sorted by the start of their window are dealt round-robin to the vans that can carry
them; each van takes them four at a time, and the OEL planner api.plan (our A*) chooses the visiting order of each load.

api.plan runs here WITHOUT the tank: with it, a four-parcel round trip exceeds 150,000 expansions (10 s per trip). The van still drives
tank-aware legs (api.leg), as in every configuration."""
from __future__ import annotations

from functools import lru_cache

from src.project import api
from src.project.instance import ProjectConfig


@lru_cache(maxsize=4096)
def _order(depot, stops, fragile, oel_cfg):
    r = api.plan(depot, stops, fragile_goals=fragile, return_home=True, use_fuel=False, oel_cfg=oel_cfg)
    return tuple(r.order) if r.solved else tuple(stops)


def round_robin(parcels, pcfg: ProjectConfig, vehicles) -> dict:
    """{vid: [[pid, ...] per trip]}"""
    vehicles, hands, turn = list(vehicles), {v: [] for v in vehicles}, 0
    for p in sorted(parcels, key=lambda q: (q.first, q.pid)):
        for k in range(len(vehicles)):                      # next van in the circle that can carry this class
            v = vehicles[(turn + k) % len(vehicles)]
            if pcfg.can_carry(v, p.cls):
                hands[v].append(p)
                turn = (turn + k + 1) % len(vehicles)
                break
    out = {}
    for v, ps in hands.items():
        out[v] = []
        for i in range(0, len(ps), pcfg.vehicle_capacity):
            load = ps[i:i + pcfg.vehicle_capacity]
            order = _order(pcfg.depot, tuple(p.dest for p in load), tuple(p.dest for p in load if p.cls == "fragile"), pcfg.oel)
            out[v].append([p.pid for p in sorted(load, key=lambda p: (order.index(p.dest), p.pid))])
    return out

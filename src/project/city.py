"""Named places of the city that the OEL never needed (progress/DECISIONS.md D-14).

ROAD SEGMENTS (targets 0-3 of the road_closure disruption)
  A segment is a short connected stretch of road cells that many cheapest routes from and to the depot use,
  so closing it really changes routes. How they are chosen (deterministic, no parcel list needed):
    1. traffic(cell) = how many cheapest depot->cell and cell->depot paths pass through the cell
       (our own Dijkstra trees from src/project/api.py, plain costs).
    2. Take the busiest road cell that is not the depot, a station or next to the depot; grow it into a
       stretch of SEGMENT_LEN cells, always adding the busiest neighbouring road cell.
    3. Keep the stretch only if the city stays strongly connected without it (a closure may force detours,
       but never makes a cell unreachable) and it does not touch an earlier segment. Repeat until N_SEGMENTS.
  Segment 0 is the busiest. Parcel destinations never lie on a segment (src/project/parcels.py).

DISTRICTS (risk areas for Task 3, names for the dispatcher: "is the east corridor risky?")
  north / east / south / west: the four triangles cut by the two diagonals through the grid centre.

ZONES (where traffic actually happens, D-22): 7x7 blocks of cells, the size of the rival window. A jam, an event and a traffic sensor
  belong to one zone, so a van can drive around a risky zone (a whole district is too large to avoid).
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

from src import config as C
from src.project import api
from src.twists.graph import is_strongly_connected

N_SEGMENTS = 4
SEGMENT_LEN = 4
DISTRICTS = ("north", "east", "south", "west")


@dataclass(frozen=True)
class Segment:
    index: int
    cells: tuple            # in growth order
    traffic: int            # sum of traffic over its cells
    district: str           # district of its first cell

    @property
    def name(self):
        return f"segment {self.index} ({self.district})"


def district_of(cell, n=None) -> str:
    """north/east/south/west by the diagonals through the grid centre (row 0 = north)."""
    n = n or C.INSTANCE.n
    mid = (n - 1) / 2
    dr, dc = cell[0] - mid, cell[1] - mid
    if abs(dr) >= abs(dc):
        return "north" if dr < 0 else "south"
    return "east" if dc > 0 else "west"


ZONE_SIZE = 7


def zone_of(cell) -> tuple:
    return (cell[0] // ZONE_SIZE, cell[1] // ZONE_SIZE)


@lru_cache(maxsize=4)
def zones(oel_cfg: C.Config = C.DEFAULT) -> dict:
    """zone -> frozenset of its city cells (zones without any drivable cell are left out)."""
    out = {}
    for c in api.city(oel_cfg).cells:
        out.setdefault(zone_of(c), set()).add(c)
    return {z: frozenset(v) for z, v in sorted(out.items())}


def zone_district(zone) -> str:
    """The district the zone's centre lies in."""
    return district_of((zone[0] * ZONE_SIZE + ZONE_SIZE // 2, zone[1] * ZONE_SIZE + ZONE_SIZE // 2))


@lru_cache(maxsize=4)
def districts(oel_cfg: C.Config = C.DEFAULT) -> dict:
    """district name -> frozenset of city cells."""
    ct = api.city(oel_cfg)
    out = {d: set() for d in DISTRICTS}
    for c in ct.cells:
        out[district_of(c)].add(c)
    return {d: frozenset(v) for d, v in out.items()}


@lru_cache(maxsize=4)
def traffic(oel_cfg: C.Config = C.DEFAULT) -> dict:
    """cell -> number of cheapest depot->x and x->depot paths (x = every city cell) that pass through it."""
    ct = api.city(oel_cfg)
    count = {c: 0 for c in ct.cells}
    _, parent = api._dijkstra(ct.depot, api.PLAIN, oel_cfg)
    for x in ct.cells:                                   # depot -> x: walk the shortest-path tree back to the depot
        v = parent.get(x)
        while v is not None and v != ct.depot:
            count[v] += 1
            v = parent[v]
    for x in ct.cells:                                   # x -> depot
        p = api.path(x, ct.depot, api.PLAIN, oel_cfg)
        for v in (p or [])[1:-1]:
            count[v] += 1
    return count


def _strongly_connected_without(ct, removed) -> bool:
    nodes = ct.cells - set(removed)
    out = {c: [n for n in ct.out[c] if n in nodes] for c in nodes}
    rev = {c: [] for c in nodes}
    for c, ns in out.items():
        for n in ns:
            rev[n].append(c)
    return is_strongly_connected(out, rev, ct.depot, nodes)


@lru_cache(maxsize=4)
def segments(oel_cfg: C.Config = C.DEFAULT) -> tuple:
    ct = api.city(oel_cfg)
    tr = traffic(oel_cfg)
    road = {c for c in ct.cells if int(ct.grid[c]) == 0}
    near_depot = {ct.depot} | set(ct.out[ct.depot]) | {c for c in ct.cells if ct.depot in ct.out[c]}
    banned = set(ct.stations) | near_depot
    chosen, used = [], set()
    # busiest first; ties broken by cell coordinates (deterministic)
    for seed in sorted((c for c in road if c not in banned), key=lambda c: (-tr[c], c)):
        if len(chosen) == N_SEGMENTS:
            break
        if seed in used or any(n in used for n in ct.out[seed]):
            continue
        stretch = [seed]
        while len(stretch) < SEGMENT_LEN:
            # grow along the driving direction: road cells you can step to from the stretch
            cand = {n for c in stretch for n in ct.out[c] if n in road and n not in banned and n not in stretch}
            cand -= used
            if not cand:
                break
            stretch.append(max(cand, key=lambda c: (tr[c], c)))
        if len(stretch) < SEGMENT_LEN:
            continue
        if any(n in used for c in stretch for n in ct.out[c]):
            continue                                     # must not touch an earlier segment
        if not _strongly_connected_without(ct, stretch):
            continue
        chosen.append(stretch)
        used |= set(stretch)
    if len(chosen) < N_SEGMENTS:
        raise RuntimeError(f"only {len(chosen)} road segments found; lower SEGMENT_LEN")
    return tuple(Segment(i, tuple(s), sum(tr[c] for c in s), district_of(s[0])) for i, s in enumerate(chosen))


def segment_cells(index: int, oel_cfg: C.Config = C.DEFAULT) -> frozenset:
    return frozenset(segments(oel_cfg)[index].cells)


def all_segment_cells(oel_cfg: C.Config = C.DEFAULT) -> frozenset:
    return frozenset(c for s in segments(oel_cfg) for c in s.cells)


if __name__ == "__main__":
    print(C.stamp())
    for s in segments():
        print(f"{s.name:24s} cells {list(s.cells)}  traffic {s.traffic}")
    for d, cells in districts().items():
        print(f"district {d:6s} {len(cells)} cells")
    print(C.stamp())

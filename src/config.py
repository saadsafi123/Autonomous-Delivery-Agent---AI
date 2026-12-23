"""Single place for the instance, the group stamp, seeded randomness and every tunable.

Everything the viva might change live (slip probability, stops, twist flags, rival depth)
is a field of `Config`. Edit it here (or pass overrides to `Config(...)`) and rerun.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
from dataclasses import dataclass, field, replace
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:          # oel_instance.py lives in the project root
    sys.path.insert(0, str(ROOT))

from oel_instance import make_instance, stamp as _stamp   # noqa: E402  (do NOT edit that file)

# ---- Group (stamp must appear on every output) ---------------------------------------
MEMBERS = [
    ("Saad Safi", "466810"),
    ("Muhammad Aitazaz Ahsan", "457366"),
    ("Ehtisham Ahmed", "486682"),
    ("Hina Mehboob", "465967"),
]
CMS_IDS = [cms for _, cms in MEMBERS]
EXPECTED_INSTANCE_ID = "b4af44b6"

# grid code -> terrain name (codes are fixed by oel_instance.py)
TERRAIN_NAMES = {0: "road", 1: "grass", 2: "mud", 3: "ford"}
BLOCKED = -1
UNLIMITED_STAY = 10 ** 6      # rival_max_stay value meaning "may park forever"


def stamp() -> str:
    """The group line printed on every plot, table, log and UI screen."""
    return _stamp(MEMBERS)


def derived_rng(tag: str) -> np.random.Generator:
    """Deterministic RNG for anything the instructor's script does not generate
    (one-way edges, charging stations, rival start, ...).

    Seed = sha256(sorted upper-cased CMS IDs + '|' + tag), same recipe as oel_instance.py,
    so the same IDs always give the same numbers and different tags are independent.
    """
    key = "|".join(sorted(c.strip().upper() for c in CMS_IDS)) + "|" + tag
    return np.random.default_rng(int(hashlib.sha256(key.encode()).hexdigest()[:16], 16))


def tagged(base: str, cfg) -> str:
    """RNG tag for a derived choice. The default config uses the plain tag (e.g. "one_way");
    a different cfg.seed_tag gives an independent draw ("one_way:other")."""
    return base if cfg.seed_tag == "main" else f"{base}:{cfg.seed_tag}"


# ---- Instance ------------------------------------------------------------------------
@dataclass(frozen=True)
class Instance:
    """Read-only facts produced by oel_instance.py (before any live override)."""
    instance_id: str
    n: int
    terrain_cost: dict          # {"road": 5, ...}
    obstacle_density: float
    start: tuple
    stops: tuple                # tuple of (row, col)
    adversary: str
    slip_probability: float
    adversary_depth: int
    twists: tuple
    grid: np.ndarray            # int8, -1 blocked, 0..3 terrain


def load_instance(cms_ids=None) -> Instance:
    """Regenerate the instance from the CMS IDs (no cached .npy needed)."""
    d, grid = make_instance(list(cms_ids or CMS_IDS))
    return Instance(
        instance_id=d["instance_id"], n=d["grid_size"], terrain_cost=d["terrain_cost"],
        obstacle_density=d["obstacle_density"], start=tuple(d["start"]),
        stops=tuple(tuple(s) for s in d["delivery_stops"]), adversary=d["adversary"],
        slip_probability=d["slip_probability"], adversary_depth=d["adversary_search_depth"],
        twists=tuple(d["twists"]), grid=np.asarray(grid, dtype=np.int8),
    )


INSTANCE = load_instance()


# The fragile parcel: one of the instance's stops, picked with the seeded RNG (reproducible).
FRAGILE_STOP = INSTANCE.stops[int(derived_rng("fragile").integers(len(INSTANCE.stops)))]


# ---- The one editable config ---------------------------------------------------------
@dataclass(frozen=True)
class Config:
    """Defaults come from the instance; override any field for a live viva change,
    e.g. `Config(slip_probability=0.5)` or `Config(stops=((5, 5), (9, 9)))`."""
    slip_probability: float = INSTANCE.slip_probability
    stops: tuple = INSTANCE.stops
    start: tuple = INSTANCE.start
    rival_type: str = INSTANCE.adversary
    rival_depth: int = INSTANCE.adversary_depth
    # twist flags (turn a twist off to compare against the plain problem)
    one_way_streets: bool = "one_way_streets" in INSTANCE.twists
    fuel_limit: bool = "fuel_limit_with_charging_stations" in INSTANCE.twists
    fragile_enabled: bool = True        # third twist: fragile cargo (see src/twists/third.py)
    # does the agent have to drive back to the depot after the last parcel?
    return_to_depot: bool = False
    seed_tag: str = "main"      # change to get a different set of derived random choices
    # --- twist parameters (all editable) ---
    one_way_fraction: float = 0.25      # target share of road pairs made one-way (actual is reported)
    fuel_capacity: int = 160            # fuel units; a move burns the terrain cost of the entered cell
    n_stations: int = 5                 # charging stations besides the depot (depot always refuels)
    station_attempt: int = 0            # first station-set attempt to try (experiments/scenarios.py stores the attempt that worked)
    station_attempts: int = 200         # how many station sets to try before giving up (scenario draws use fewer)
    station_tag: str = ""               # "" = the instance's stations; any text = an independent station draw (experiments/scenarios.py)
    fragile_stop: tuple = FRAGILE_STOP  # which stop carries the fragile parcel (derived_rng("fragile"))
    fragile_multiplier: float = 2       # rough cells cost multiplier x terrain cost while carrying it
    rough_terrains: tuple = ("mud", "ford")
    # --- Part C: reduced game, rival, slips, evaluation (see docs/oel/part_c_rival_game_rules.md) ---
    window_size: int = 7                # side of the square window around the agent used by game search
    rival_start: tuple | None = None    # None = a seeded cell on the agent's route per game; or fix a cell
    b1_factor: float = 1.25             # win: all stops delivered within b1_factor x no-rival optimal cost
    b2_factor: float = 2.0              # draw: delivered within b2_factor x optimal; otherwise loss
    rival_max_stay: int = 2             # rival may stand still at most this many CONSECUTIVE turns; 0 = must move, UNLIMITED_STAY = never forced
    standoff_waits: int = 3             # after this many waits within the last 2x this many turns, detour around the rival (0 = off)
    standoff_hold: int = 10             # turns during which the rival's cell (at trigger time) stays closed after a detour decision
    wait_cost: float = 8.0              # cost of one turn waiting in place (about one average step; no fuel burned)
    fuel_reserve: float = 0.0           # replanning keeps this much fuel unspent on arrival (Part C choice on tuning seeds: 0 = plain plan)
    max_turns: int = 600                # hard stop for an episode (counts as a loss if not finished)
    # evaluation weights (Part C). Defaults = best row of the tuning grid (report/tables/C_weight_tuning.csv)
    w_heuristic: float = 1.0            # cost still to pay to the remaining stops (scale of the whole function)
    w_rival: float = 0.0                # penalty per step the rival is closer than 4 to the agent's best path
    w_fuel: float = 0.5                 # penalty per fuel unit of safety margin that is missing
    w_fragile: float = 1.0              # weight on the fragile surcharge still ahead on the in-window path
    w_mobility: float = 3.0             # penalty per missing legal move (Part C re-tune; weakly determined, see docs/oel/part_c_rival_game_rules.md)
    fuel_margin: float = 20.0           # fuel we want to keep after reaching a station or stop

    def with_(self, **kw) -> "Config":
        return replace(self, **kw)


def env_overrides(name: str) -> dict:
    """Live viva change (src/project/viva.py): a JSON object in an environment variable replaces defaults BEFORE any module reads them,
    so every module and every worker process sees the same changed instance. Unset in normal runs."""
    def tup(v):
        return tuple(tup(x) for x in v) if isinstance(v, list) else v
    return {k: tup(v) for k, v in json.loads(os.environ.get(name, "{}")).items()}


DEFAULT = Config(**env_overrides("TOWER_CITY"))


def cost_of(code: int) -> int:
    """Travel cost of entering a cell with grid code `code` (blocked cells have none)."""
    return INSTANCE.terrain_cost[TERRAIN_NAMES[code]]


if __name__ == "__main__":
    print(stamp())
    print(INSTANCE.instance_id, INSTANCE.n, DEFAULT)

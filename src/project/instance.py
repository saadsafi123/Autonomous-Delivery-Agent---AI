"""The project instance: the instructor's `--project` extension + our own choices, in ONE editable dataclass.

    python oel_instance.py --project 466810 457366 486682 465967      (what the instructor runs)
    python -m src.project.instance                                      (prints this config with the stamp)

The OEL city (grid, terrain costs, depot, twists) still comes from `src.config` (unchanged). This file adds
the fleet, the parcels, the time slots, the risk factor and the three disruptions. Everything the viva might
change live is a field of `ProjectConfig`, e.g. `PROJECT.with_(charging_bays=2)` or `PROJECT.with_(risk_lambda=0.5)`.

Fields marked "ours" are NOT given by the generator; they are our documented choices (progress/DECISIONS.md).
"""
from __future__ import annotations

from dataclasses import dataclass, replace

from oel_instance import make_project_extension
from src import config as C

EXTENSION = make_project_extension(C.CMS_IDS)     # dict, exactly what --project prints under "project_extension"

CLASSES = ("standard", "fragile", "cold_chain", "hazmat")
DISRUPTION_TYPES = ("road_closure", "vehicle_breakdown", "rush_parcel", "depot_outage", "rival_swarm")


@dataclass(frozen=True)
class Disruption:
    """One disruption event. `target` means: road segment index (road_closure), vehicle index (vehicle_breakdown),
    number of parcels (rush_parcel), outage length in slots (depot_outage), rival moves per turn (rival_swarm)."""
    slot: int
    kind: str
    target: int


def _disruptions(ext):
    return tuple(Disruption(int(e["slot"]), str(e["type"]), int(e["target"])) for e in ext["disruptions"])


@dataclass(frozen=True)
class ProjectConfig:
    # ---- given by the generator (--project) ----
    fleet_size: int = EXTENSION["fleet_size"]
    vehicle_capacity: int = EXTENSION["vehicle_capacity"]                    # parcels on board at once (one trip)
    vehicle_capabilities: tuple = tuple(tuple(v) for v in EXTENSION["vehicle_capabilities"])
    special_classes: tuple = tuple(EXTENSION["special_parcel_classes"])
    parcels_per_day: int = EXTENSION["parcels_per_day"]
    stress_parcels: int = EXTENSION["stress_test_parcels"]
    horizon_slots: int = EXTENSION["horizon_slots"]
    window_width: int = EXTENSION["time_window_width_slots"]
    charging_bays: int = EXTENSION["charging_bays"]                          # vehicles that can use the depot in one slot
    bn_extra_causes: tuple = tuple(EXTENSION["bn_extra_causes"])
    risk_lambda: float = EXTENSION["risk_lambda"]                            # risk-aware cost = c * (1 + lambda * P(delay))
    disruptions: tuple = _disruptions(EXTENSION)
    # ---- ours (progress/DECISIONS.md) ----
    # D-5: share of each parcel class; special classes not in this instance get 0. Order = CLASSES.
    class_mix: tuple = (("standard", 0.70), ("fragile", 0.15), ("cold_chain", 0.15))
    # D-1: length of one time slot in travel-cost units. None = derive with the fixed rule in src/project/parcels.py
    slot_length: float | None = None
    seed_tag: str = "main"                                                   # change for an independent set of draws
    oel: C.Config = C.DEFAULT                                                # the OEL city config (twists, tank, slip, rival)

    def with_(self, **kw) -> "ProjectConfig":
        return replace(self, **kw)

    # ---- small helpers ----
    @property
    def depot(self) -> tuple:
        return tuple(self.oel.start)

    def can_carry(self, vehicle: int, parcel_class: str) -> bool:
        return parcel_class in self.vehicle_capabilities[vehicle]

    def capable_vehicles(self, parcel_class: str) -> tuple:
        return tuple(v for v in range(self.fleet_size) if self.can_carry(v, parcel_class))

    def class_probabilities(self) -> dict:
        """Class -> probability, limited to the classes that exist in this instance (standard + the special ones), renormalised."""
        allowed = {"standard", *self.special_classes}
        mix = {c: p for c, p in self.class_mix if c in allowed and p > 0}
        total = sum(mix.values())
        if total <= 0:
            raise ValueError("class_mix gives no probability to any class of this instance")
        return {c: p / total for c, p in mix.items()}

    def disruption(self, kind: str):
        """The first disruption of this kind, or None."""
        return next((d for d in self.disruptions if d.kind == kind), None)

    def validate(self) -> list:
        """Human-readable problems with this config (empty list = fine). Used by the viva overrides and the UI."""
        out = []
        if self.fleet_size < 1 or self.vehicle_capacity < 1 or self.horizon_slots < 2:
            out.append("fleet, capacity and horizon must be positive")
        if len(self.vehicle_capabilities) != self.fleet_size:
            out.append(f"{len(self.vehicle_capabilities)} capability lists for {self.fleet_size} vehicles")
        if not 1 <= self.window_width <= self.horizon_slots:
            out.append("window width must be between 1 and the horizon")
        if self.parcels_per_day < 1:
            out.append("at least one parcel a day is needed")
        if not 0 <= self.oel.slip_probability < 1:
            out.append(f"the slip probability is a chance from 0 up to (not including) 1, not {self.oel.slip_probability:g}")
        if self.oel.rival_depth < 1 or self.oel.rival_max_stay < 0:
            out.append("the search depth must be at least 1 and the rival cannot stand still for a negative number of turns")
        if self.oel.fuel_limit and self.oel.fuel_capacity < 1:
            out.append("the tank must hold at least 1 unit")
        if self.charging_bays < 1:
            out.append("at least one depot bay is needed")
        if self.risk_lambda < 0:
            out.append("risk lambda must be >= 0 (a negative lambda would make the planner's heuristic inadmissible)")
        for c in self.special_classes:
            if not any(c in caps for caps in self.vehicle_capabilities):
                out.append(f"no vehicle can carry class {c}")
        for d in self.disruptions:
            if d.kind not in DISRUPTION_TYPES:
                out.append(f"unknown disruption {d.kind}")
            if not 0 <= d.slot < self.horizon_slots:
                out.append(f"disruption {d.kind} at slot {d.slot} is outside the horizon")
            if d.kind == "road_closure" and not 0 <= d.target < 4:
                out.append(f"closure of road segment {d.target}, but the segments are 0 to 3")
            if d.kind == "vehicle_breakdown" and not 0 <= d.target < self.fleet_size:
                out.append(f"breakdown of vehicle {d.target}, but the fleet has {self.fleet_size}")
        return out


_changed = C.env_overrides("TOWER_PROJECT")          # live viva change (src/project/viva.py); empty in normal runs
if "disruptions" in _changed:
    _changed["disruptions"] = tuple(Disruption(*d) for d in _changed["disruptions"])
PROJECT = ProjectConfig(**_changed)


if __name__ == "__main__":
    print(C.stamp())
    for k, v in PROJECT.__dict__.items():
        if k != "oel":
            print(f"{k:22s} {v}")
    print("problems:", PROJECT.validate() or "none")
    print(C.stamp())

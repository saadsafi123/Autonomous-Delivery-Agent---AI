"""Assemble the TwistStack for a Config (which twists are on is decided only by the flags)."""
from src import config as C
from src.twists.base import TwistStack


def build_stack(cfg=None) -> TwistStack:
    cfg = cfg or C.DEFAULT
    twists = []
    if cfg.one_way_streets:
        from src.twists.one_way import build_one_way
        twists.append(build_one_way(cfg))
    if cfg.fragile_enabled:
        from src.twists.third import build_third
        twists.append(build_third(cfg))
    if cfg.fuel_limit:               # last: its feasibility check uses the twists above
        from src.twists.fuel import build_fuel
        twists.append(build_fuel(cfg))
    return TwistStack(C.INSTANCE.grid, twists)

"""Scenario generator for the Stage 7 experiments.   `python -m experiments.scenarios [N]`

A scenario keeps the instance's grid and all three twists (one-way streets, fuel limit with charging stations, fragile cargo)
and varies: the number of stops (3 to 5), the stop cells, the depot (start) cell, which stop is fragile, the charging-station
draw (Config.station_tag) and the slip / rival-start seeds (`tag`, used by the simulator).  Scenario 0 is the assigned instance.

Everything comes from derived_rng(f"scenario:{i}") i.e. the CMS IDs: the same IDs always give the same 30 scenarios.
A candidate is DISCARDED (and the next one drawn from the same stream) when the world cannot be built:
the fuel twist would not bind for it (a tank of 160 is enough), no feasible station set exists, or no delivery exists.
The number of discards per scenario and their reasons are recorded and printed.
"""
from __future__ import annotations

import json
import sys
from dataclasses import dataclass, field

from src import config as C
from src.twists.graph import component

MAX_DRAWS = 40
STATION_ATTEMPTS = 15        # station sets tried per candidate before it is discarded (each attempt is a full fuel-aware tour search)
CACHE = C.ROOT / "experiments" / "scenarios_cache.json"     # resolved scenarios (a pure function of the CMS IDs; delete to regenerate)
VERSION = 1


@dataclass
class Scenario:
    index: int
    cfg: C.Config
    tag: str                                  # seeds the slip stream and the rival start in the simulator
    discarded: int = 0
    reasons: list = field(default_factory=list)

    @property
    def n_stops(self):
        return len(self.cfg.stops)


def _candidate(i, rng, attempt, cells):
    """One random candidate for scenario i (not yet checked for feasibility)."""
    k = int(rng.integers(3, 6))                                   # 3, 4 or 5 stops
    pick = rng.choice(len(cells), k + 1, replace=False)           # k stops + the depot, all distinct reachable cells
    chosen = [cells[int(j)] for j in pick]
    start, stops = chosen[0], tuple(chosen[1:])
    fragile = stops[int(rng.integers(k))]
    return C.DEFAULT.with_(start=start, stops=stops, fragile_stop=fragile, station_tag=f"s{i}.{attempt}", station_attempts=STATION_ATTEMPTS)


def _resolved(cfg):
    """Build the problem once (the slow part: finds the first feasible station set) and pin the attempt that worked,
    so every later build of this scenario tries exactly that one station set."""
    from src.search.problem import DeliveryProblem
    problem = DeliveryProblem.from_config(cfg)
    attempt = problem.stack.get("fuel_limit_with_charging_stations").info["attempt"]
    return cfg.with_(station_attempt=attempt, station_attempts=1)


def make_scenario(i):
    """Scenario i (0 = the assigned instance). Discards infeasible candidates and counts them."""
    if i == 0:
        from src.search.problem import DeliveryProblem
        DeliveryProblem.from_config(C.DEFAULT)                    # the default instance must build
        return Scenario(0, C.DEFAULT, "scn0")
    rng = C.derived_rng(f"scenario:{i}")
    cells = sorted(component(C.INSTANCE.grid, C.DEFAULT.start))   # the depot's connected area: every cell is reachable
    reasons = []
    for attempt in range(MAX_DRAWS):
        cfg = _candidate(i, rng, attempt, cells)
        try:
            cfg = _resolved(cfg)                                  # runs the fuel twist's feasibility checks
        except RuntimeError as e:
            reasons.append(str(e)[:70])
            continue
        return Scenario(i, cfg, f"scn{i}", len(reasons), reasons)
    raise RuntimeError(f"scenario {i}: no feasible candidate in {MAX_DRAWS} draws")


def _load_cache():
    if CACHE.exists():
        d = json.loads(CACHE.read_text(encoding="utf8"))
        if d.get("version") == VERSION and d.get("instance") == C.INSTANCE.instance_id:
            return d["scenarios"]
    return {}


def _from_record(r):
    cfg = C.DEFAULT.with_(start=tuple(r["start"]), stops=tuple(map(tuple, r["stops"])), fragile_stop=tuple(r["fragile"]),
                          station_tag=r["station_tag"], station_attempt=r["station_attempt"], station_attempts=1)
    return Scenario(r["index"], cfg, f"scn{r['index']}", r["discarded"], r["reasons"])


def _record(s):
    c = s.cfg
    return {"index": s.index, "start": list(c.start), "stops": [list(x) for x in c.stops], "fragile": list(c.fragile_stop),
            "station_tag": c.station_tag, "station_attempt": c.station_attempt, "discarded": s.discarded, "reasons": s.reasons}


def _make_record(i):
    """Worker: build scenario i and return its cache record (module level so a process pool can call it)."""
    return _record(make_scenario(i))


def make_scenarios(n=30, verbose=False, workers=6):
    """Scenarios 0..n-1. Resolved scenarios are cached in experiments/scenarios_cache.json (deterministic; safe to delete).
    Missing ones are built in parallel (each is independent: its own derived_rng stream)."""
    cache = _load_cache()
    missing = [i for i in range(1, n) if str(i) not in cache]
    if missing:
        print(f"building {len(missing)} scenarios (one-off, cached afterwards; ~1-2 min each, {min(workers, len(missing))} in parallel)", flush=True)
        from concurrent.futures import ProcessPoolExecutor, as_completed
        with ProcessPoolExecutor(max_workers=min(workers, len(missing))) as ex:
            futs = {ex.submit(_make_record, i): i for i in missing}
            for f in as_completed(futs):
                cache[str(futs[f])] = f.result()
                CACHE.write_text(json.dumps({"version": VERSION, "instance": C.INSTANCE.instance_id, "scenarios": cache}, indent=1), encoding="utf8")
                print(f"  scenario {futs[f]} built", flush=True)
    out = []
    for i in range(n):
        s = make_scenario(0) if i == 0 else _from_record(cache[str(i)])
        out.append(s)
        if verbose:
            print(f"  scenario {i:2d}: {s.n_stops} stops, start {s.cfg.start}, fragile {s.cfg.fragile_stop}, discarded {s.discarded}", flush=True)
    return out


def summary_frame(scenarios):
    import pandas as pd
    return pd.DataFrame([{"scenario": s.index, "stops": s.n_stops, "start": str(s.cfg.start), "stop_cells": str(list(s.cfg.stops)),
                          "fragile_stop": str(s.cfg.fragile_stop), "station_tag": s.cfg.station_tag or "(instance)",
                          "discarded_before": s.discarded} for s in scenarios])


if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 30
    print(C.stamp())
    sc = make_scenarios(n, verbose=True)
    print(f"{n} scenarios, {sum(s.discarded for s in sc)} candidates discarded")
    print(C.stamp())

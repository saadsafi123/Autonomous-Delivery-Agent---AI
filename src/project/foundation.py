"""Stage 1 outputs: the city facts the project depends on (table T0_city_facts) and the city map (figure T0_city_map).

    python -m src.project.foundation            -> report/{tables,figures}
    python -m src.project.foundation --quick    -> report/quick/...
"""
from __future__ import annotations

import argparse

import pandas as pd

from src import config as C
from src.project import api, city, parcels
from src.project.instance import PROJECT
from src.project.output import banner, out_dir, plt, save_fig, save_table
from src.project.plots import CLOSED, base_map, draw_parcels, legend_below, parcel_handles


def facts_table(pcfg=PROJECT) -> pd.DataFrame:
    f = parcels.facts(pcfg)
    ct = api.city(pcfg.oel)
    daily, stress = parcels.generate("daily", 0, pcfg=pcfg), parcels.generate("stress", 0, pcfg=pcfg)
    rows = [
        ("city cells (depot's component)", f["city_cells"]),
        ("cells inside the fuel network (serviceable)", f"{f['fuel_serviceable_cells']} ({100 * f['fuel_serviceable_cells'] / f['city_cells']:.0f} %)"),
        ("parcel destination pool (serviceable, not depot/station/segment)", f["destination_pool"]),
        ("charging stations (depot included)", ", ".join(map(str, sorted(ct.stations)))),
        ("tank (fuel units)", f["tank"]),
        ("plain round trip depot-parcel-depot, day 0: min / median / max", " / ".join(f"{v:g}" for v in f["plain_round_trip_min_med_max"])),
        ("fuel-aware round trip (station detours), day 0: min / median / max", " / ".join(f"{v:g}" for v in f["fuel_round_trip_min_med_max"])),
        ("day-0 parcels whose plain round trip burns more than one tank", f"{f['plain_round_trips_over_tank']} of {len(daily)}"),
        ("slot length L (D-1 rule: median fuel-aware round trip, up to x5)", f["slot_length"]),
        ("daily instance (day 0): parcels by class", ", ".join(f"{k} {v}" for k, v in parcels.summary(daily).items())),
        ("stress instance: parcels by class", ", ".join(f"{k} {v}" for k, v in parcels.summary(stress).items())),
    ]
    for s in city.segments(pcfg.oel):
        rows.append((f"road segment {s.index} ({s.district}), traffic {s.traffic}", " ".join(map(str, s.cells))))
    return pd.DataFrame(rows, columns=["fact", "value"])


def city_figure(pcfg=PROJECT):
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch
    fig, ax = plt().subplots(figsize=(5.6, 6.1))
    base_map(ax, pcfg.oel, show_service=True)
    draw_parcels(ax, parcels.generate("daily", 0, pcfg=pcfg))
    legend_below(ax, [*parcel_handles(), Line2D([], [], color=CLOSED, lw=4, label="road segments S0 to S3"), Line2D([], [], color="#5a6b70", ls="--", label="district border"),
                      Patch(fc="#eef0ec", ec="#9aa5a8", label="cannot be served (fuel)")])
    ax.set_title(f"City {C.INSTANCE.instance_id} with the parcels of day 0", fontsize=10)
    return fig


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    a = ap.parse_args(argv)
    banner("Project foundation: city facts and map")
    out = out_dir(a.quick)
    df = facts_table()
    save_table(out, "T0_city_facts", "City facts used by every task (measured, seeded from the CMS IDs)", df,
               "Destinations are restricted to the fuel network (D-5b); L follows the D-1 rule fixed before any scheduling.")
    save_fig(city_figure(), out, "T0_city_map.png")
    print(df.to_string(index=False))
    print(f"wrote {out / 'tables' / 'T0_city_facts.md'} and {out / 'figures' / 'T0_city_map.png'}")
    print(C.stamp())


if __name__ == "__main__":
    main()

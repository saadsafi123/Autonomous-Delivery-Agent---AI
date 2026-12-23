"""Map drawing for the figures of the report. Same city, van colours and parcel colours as the dashboard.

The city itself (houses, roads, water ...) is a picture in src/project/art/, painted once by the dashboard's own drawing code
(`python report/take_screenshots.py --city`). Everything that a viva change can move (depot, stations, one-way arrows, closed roads) is drawn here.
"""
from __future__ import annotations

from functools import lru_cache

import numpy as np
from matplotlib import patheffects
from matplotlib.lines import Line2D

from src import config as C
from src.project import api, city
from src.project.ui_map import VAN_COLOURS

ART = C.ROOT / "src" / "project" / "art"
VEHICLE_COLOURS = VAN_COLOURS
CLASS_COLOURS = {"standard": "#3a464b", "fragile": "#c8352b", "cold_chain": "#0a8fb0", "hazmat": "#8a6d00"}
CLASS_NAMES = {"standard": "standard", "fragile": "fragile", "cold_chain": "cold chain", "hazmat": "hazmat"}
CLOSED = "#c8352b"


@lru_cache(maxsize=None)
def picture(name):
    from matplotlib.image import imread
    return imread(ART / name)


def outline(width=1.5, colour="white"):
    """A thin border around lines and letters, so they can be read on the coloured map."""
    return [patheffects.withStroke(linewidth=width, foreground=colour)]


def base_map(ax, oel_cfg: C.Config = C.DEFAULT, show_segments=True, show_service=False, show_districts=True):
    """The city with arrows, stations and depot; optionally road segments, districts, and the cells outside the fuel network paled."""
    n, ct = C.INSTANCE.n, api.city(oel_cfg)
    ax.imshow(picture(f"city_{C.INSTANCE.instance_id}.jpg"), extent=(-.5, n - .5, n - .5, -.5), interpolation="antialiased", zorder=0)
    if show_service:
        pale, ok = np.zeros((n, n, 4)), api.serviceable_cells(api.PLAIN, oel_cfg)
        for c in ct.cells:
            pale[c] = (1, 1, 1, 0 if c in ok else .62)
        ax.imshow(pale, extent=(-.5, n - .5, n - .5, -.5), interpolation="nearest", zorder=1)
    if ct.one_way:
        ban = ct.one_way.forbidden
        way = np.array([(b, a) for a, b in ban if (b, a) not in ban], float)              # driving b -> a is allowed, a -> b is not
        mid, step = way.mean(axis=1), way[:, 1] - way[:, 0]
        ax.quiver(mid[:, 1], mid[:, 0], step[:, 1], step[:, 0], color="white", angles="xy", scale_units="xy", scale=2, width=.0022, headwidth=4.5, headlength=4, headaxislength=4, pivot="mid", alpha=.9, zorder=2)
    if show_districts:                                                                      # borders = the two diagonals
        for y in ((-.5, n - .5), (n - .5, -.5)):
            ax.plot((-.5, n - .5), y, "--", color="white", lw=1.2, alpha=.9, zorder=3)
        mid = (n - 1) / 2
        for name, (r, c) in {"north": (.8, mid), "south": (n - 1.8, mid), "west": (mid, 1.8), "east": (mid, n - 2.8)}.items():
            ax.text(c, r, name, fontsize=8.5, weight="bold", ha="center", va="center", color="#17262b", zorder=12, bbox={"boxstyle": "round,pad=.25", "fc": "white", "ec": "none", "alpha": .88})
    if show_segments:
        for s in city.segments(oel_cfg):
            route(ax, s.cells, CLOSED, width=4.5)
            ax.text(s.cells[0][1] + .9, s.cells[0][0] + 1.1, f"S{s.index}", fontsize=8.5, weight="bold", color=CLOSED, zorder=12, path_effects=outline(2.5))
    for c in ct.stations:
        half = .95 if c == ct.depot else .72
        ax.imshow(picture("depot.png" if c == ct.depot else "station.png"), extent=(c[1] - half, c[1] + half, c[0] + half, c[0] - half), zorder=9 if c == ct.depot else 8)
    ax.set_xticks(range(0, n, 3))
    ax.set_yticks(range(0, n, 3))
    ax.tick_params(labelsize=8, length=0)
    ax.set_xlim(-.5, n - .5)
    ax.set_ylim(n - .5, -.5)


def route(ax, cells, colour, off=0.0, width=2.2, label=None):
    """A driven route: coloured line with a white border."""
    ax.plot([c[1] + off for c in cells], [c[0] + off for c in cells], "-", color=colour, lw=width, solid_joinstyle="round", solid_capstyle="round", zorder=6, label=label,
            path_effects=outline(width + 1.8))


def draw_parcels(ax, parcels):
    """Numbered dots in the colour of the parcel class."""
    for p in parcels:
        ax.plot(p.dest[1], p.dest[0], "o", ms=11, color=CLASS_COLOURS[p.cls], mec="white", mew=1, zorder=10)
        ax.text(p.dest[1], p.dest[0] + .04, str(p.pid), fontsize=6.5, weight="bold", color="white", ha="center", va="center", zorder=11)


def parcel_handles(classes=("standard", "fragile", "cold_chain")):
    return [Line2D([], [], marker="o", ls="", ms=8, color=CLASS_COLOURS[c], mec="white", label=f"{CLASS_NAMES[c]} parcel") for c in classes]


def legend_below(ax, handles, columns=3):
    ax.legend(handles=handles, loc="upper center", bbox_to_anchor=(.5, -.045), ncol=columns, fontsize=8, frameon=False, handletextpad=.5, columnspacing=1.4)

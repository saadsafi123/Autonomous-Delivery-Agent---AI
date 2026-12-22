"""Shared map drawing for the project figures and the dashboard (same colours as the OEL UI)."""
from __future__ import annotations

from matplotlib.colors import ListedColormap
from matplotlib.lines import Line2D

from src import config as C
from src.project import api, city
from src.ui_backend import BLOCKED_COLOUR, TERRAIN_COLOURS

CLASS_STYLE = {"standard": ("o", "#34495e"), "fragile": ("D", "#e74c3c"), "cold_chain": ("^", "#2980b9"), "hazmat": ("s", "#d35400")}
VEHICLE_COLOURS = ("#1f77b4", "#ff7f0e", "#2ca02c", "#9467bd", "#8c564b")


def base_map(ax, oel_cfg: C.Config = C.DEFAULT, show_segments=True, show_service=False, closed=frozenset()):
    """Terrain, blocked cells, depot, stations, road segments; optionally grey out cells outside the fuel network."""
    g = C.INSTANCE.grid
    n = g.shape[0]
    ax.imshow(g + 1, cmap=ListedColormap([BLOCKED_COLOUR] + [TERRAIN_COLOURS[i] for i in range(4)]), vmin=0, vmax=4,
              interpolation="nearest")
    ct = api.city(oel_cfg)
    if show_service:
        ok = api.serviceable_cells(api.PLAIN, oel_cfg)
        out = [c for c in ct.cells if c not in ok]
        ax.scatter([c[1] for c in out], [c[0] for c in out], marker="s", s=38, c="white", alpha=0.55, linewidths=0, zorder=2)
    if show_segments:
        for s in city.segments(oel_cfg):
            col = "#000000" if set(s.cells) & set(closed) else "#c0392b"
            ax.plot([c[1] for c in s.cells], [c[0] for c in s.cells], "-", color=col, lw=4, alpha=0.85, zorder=3)
            ax.text(s.cells[0][1] + 0.4, s.cells[0][0] + 0.9, f"S{s.index}", fontsize=7, weight="bold", color=col, zorder=9)
    st = [c for c in ct.stations if c != ct.depot]
    ax.scatter([c[1] for c in st], [c[0] for c in st], marker="P", s=110, c="#f1c40f", edgecolors="black", zorder=4)
    ax.scatter([ct.depot[1]], [ct.depot[0]], marker="s", s=170, c="#2ecc71", edgecolors="black", zorder=7)
    mid = (n - 1) / 2                                           # district borders = the two diagonals
    ax.plot([-0.5, n - 0.5], [-0.5, n - 0.5], ":", color="#555555", lw=0.8, zorder=2)
    ax.plot([-0.5, n - 0.5], [n - 0.5, -0.5], ":", color="#555555", lw=0.8, zorder=2)
    for name, (r, c) in {"north": (1.5, mid), "south": (n - 2, mid), "west": (mid, 1.2), "east": (mid, n - 3)}.items():
        ax.text(c, r, name, fontsize=8, ha="center", color="#333333", alpha=0.8, zorder=2,
                bbox={"fc": "white", "ec": "none", "alpha": 0.6, "pad": 0.3})
    ax.set_xticks(range(0, n, 4))
    ax.set_yticks(range(0, n, 4))
    ax.tick_params(labelsize=7)
    ax.set_xlim(-0.5, n - 0.5)
    ax.set_ylim(n - 0.5, -0.5)


def draw_parcels(ax, parcels, label_ids=False):
    for cls, (marker, colour) in CLASS_STYLE.items():
        ps = [p for p in parcels if p.cls == cls]
        if ps:
            ax.scatter([p.dest[1] for p in ps], [p.dest[0] for p in ps], marker=marker, s=55, c=colour, edgecolors="white",
                       linewidths=0.8, zorder=8)
    if label_ids:
        for p in parcels:
            ax.text(p.dest[1] + 0.35, p.dest[0] - 0.35, str(p.pid), fontsize=6, zorder=9)


def legend_handles(classes=("standard", "fragile", "cold_chain"), extra=()):
    h = [Line2D([], [], marker="s", ls="", color="#2ecc71", mec="black", label="depot (1 bay)"),
         Line2D([], [], marker="P", ls="", color="#f1c40f", mec="black", label="charging station"),
         Line2D([], [], color="#c0392b", lw=4, label="road segment S0-S3"),
         Line2D([], [], color="#555555", ls=":", label="district border")]
    for c in classes:
        m, col = CLASS_STYLE[c]
        h.append(Line2D([], [], marker=m, ls="", color=col, mec="white", label=f"parcel: {c}"))
    return h + list(extra)

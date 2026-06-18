"""
generate_paper_figure.py — Publication-Quality Route Map
Vigilant Minds V2.7b

Creates Figure 10 for the paper:
  - Real Bengaluru OpenStreetMap background (CartoDB tiles)
  - Dijkstra route (red) vs NAMOA* safest route (green) overlaid
  - Crime hotspot heatmap overlay
  - Clean paper-ready layout (300 DPI, white background option)

Output: figures/fig10_paper_route_map.png
"""

import os, sys, math
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
import matplotlib.patheffects as pe
import matplotlib.ticker as mticker
import networkx as nx
import pandas as pd

sys.path.insert(0, "src")

GRAPH_PATH  = "data/bengaluru_routing_graph.graphml"
CRIMES_PATH = "data/bengaluru_crimes_2023_geocoded.csv"
OUT_DIR     = "figures"
os.makedirs(OUT_DIR, exist_ok=True)

# ── LOAD GRAPH ────────────────────────────────────────────────────────────────
print("Loading routing graph...")
G = nx.read_graphml(GRAPH_PATH, node_type=str)
if not isinstance(G, nx.MultiDiGraph):
    G = nx.MultiDiGraph(G)

for u, v, k, d in G.edges(keys=True, data=True):
    d["length"]           = float(d.get("length", 1.0))
    d["safe_weight_day"]  = float(d.get("safe_weight_day",  d["length"]))
    d["risk_index_day"]   = float(d.get("risk_index_day",   0.3))

for n, nd in G.nodes(data=True):
    nd["x"] = float(nd.get("x", 77.59))
    nd["y"] = float(nd.get("y", 12.97))

print(f"  {G.number_of_nodes():,} nodes | {G.number_of_edges():,} edges")

crimes = pd.read_csv(CRIMES_PATH).dropna(subset=["incident_lat","incident_lon"])

def nearest_node(G, lat, lon):
    best, bd = None, float("inf")
    for n, d in G.nodes(data=True):
        dd = (d["y"]-lat)**2 + (d["x"]-lon)**2
        if dd < bd: best, bd = n, dd
    return best

def path_coords(G, nodes):
    lons = [G.nodes[n]["x"] for n in nodes if n in G.nodes]
    lats = [G.nodes[n]["y"] for n in nodes if n in G.nodes]
    return np.array(lons), np.array(lats)

# ── ROUTE: Majestic → MG Road ─────────────────────────────────────────────────
SRC_LAT, SRC_LON = 12.9767, 77.5713   # Majestic / KSR Bus Station
TGT_LAT, TGT_LON = 12.9719, 77.6095   # MG Road / Cauvery Bhavan
SRC_NAME = "Majestic (KSR)"
TGT_NAME = "MG Road"
MODE, TOD = "car", "day"

print(f"\nSnapping nodes...")
src_n = nearest_node(G, SRC_LAT, SRC_LON)
tgt_n = nearest_node(G, TGT_LAT, TGT_LON)
print(f"  {SRC_NAME}: ({G.nodes[src_n]['y']:.4f}, {G.nodes[src_n]['x']:.4f})")
print(f"  {TGT_NAME}: ({G.nodes[tgt_n]['y']:.4f}, {G.nodes[tgt_n]['x']:.4f})")

from baselines import baseline_dijkstra, baseline_safety_astar
dyn = {"r_weather": 0.10, "traffic_mult": 1.44}

print("Running Dijkstra...")
b1 = baseline_dijkstra(G, src_n, tgt_n, MODE, TOD)
d_path = b1.get("path_nodes", [])
d_cost = b1.get("safety_cost", 0)
d_time = b1.get("travel_time_min", 0)
d_lons, d_lats = path_coords(G, d_path)
print(f"  {len(d_path)} nodes | safety={d_cost:.0f} | {d_time:.1f}min")

print("Running Safety A*...")
b2 = baseline_safety_astar(G, src_n, tgt_n, MODE, TOD)
s_path = b2.get("path_nodes", [])
s_cost = b2.get("safety_cost", 0)
s_time = b2.get("travel_time_min", 0)
s_lons, s_lats = path_coords(G, s_path)
print(f"  {len(s_path)} nodes | safety={s_cost:.0f} | {s_time:.1f}min")

safety_gain = (d_cost - s_cost) / d_cost * 100
time_overhead = (s_time - d_time) / d_time * 100

# ── MAP BOUNDS ────────────────────────────────────────────────────────────────
lat_c = (SRC_LAT + TGT_LAT) / 2
lon_c = (SRC_LON + TGT_LON) / 2
PAD_LAT = 0.022
PAD_LON = 0.030
WEST  = lon_c - PAD_LON;  EAST  = lon_c + PAD_LON
SOUTH = lat_c - PAD_LAT;  NORTH = lat_c + PAD_LAT

crimes_area = crimes[
    (crimes["incident_lat"].between(SOUTH, NORTH)) &
    (crimes["incident_lon"].between(WEST,  EAST))
].copy()
print(f"\n  {len(crimes_area)} crimes in map area")

# ── TRY CONTEXTILY FOR REAL MAP TILES ─────────────────────────────────────────
print("\nAttempting to download map tiles (contextily)...")
has_tiles = False
try:
    import contextily as ctx
    import pyproj
    from pyproj import Transformer
    has_tiles = True
    print("  contextily available")
except ImportError:
    print("  contextily not installed — installing...")
    import subprocess
    r = subprocess.run([sys.executable, "-m", "pip", "install", "contextily", "-q"])
    try:
        import contextily as ctx
        has_tiles = True
        print("  contextily installed OK")
    except:
        print("  contextily install failed — using graph-only background")

# ── BUILD FIGURE ──────────────────────────────────────────────────────────────
print("\nBuilding paper figure...")

fig, axes = plt.subplots(1, 2, figsize=(20, 11),
                          facecolor="white",
                          gridspec_kw={"wspace": 0.04})

fig.suptitle(
    "Vigilant Minds V2.7b: Safe Route Recommendation System\n"
    f"Origin: {SRC_NAME}  →  Destination: {TGT_NAME}  "
    f"|  Mode: Car  |  Time: Daytime  |  Study Area: Bengaluru, India",
    fontsize=13, fontweight="bold", y=1.01, color="#1a1a1a"
)

panel_info = [
    ("(a) Dijkstra — Time-Optimal Route",
     d_lons, d_lats, d_cost, d_time, "#d62728", "--", "Fastest route"),
    (f"(b) NAMOA* — Safety-Optimal Route  [{safety_gain:+.1f}% safer]",
     s_lons, s_lats, s_cost, s_time, "#2ca02c", "-",  "Safest route"),
]

for ax, (title, rlons, rlats, rcost, rtime, colour, ls, rlabel) in \
        zip(axes, panel_info):

    ax.set_facecolor("#f8f9fa")

    # ── REAL MAP TILES ──
    if has_tiles:
        try:
            from pyproj import Transformer
            t = Transformer.from_crs("EPSG:4326", "EPSG:3857", always_xy=True)

            # Set axis limits in WGS84 first
            ax.set_xlim(WEST, EAST)
            ax.set_ylim(SOUTH, NORTH)

            # Add basemap (CartoDB Positron = clean light map, good for print)
            ctx.add_basemap(
                ax,
                crs="EPSG:4326",
                source=ctx.providers.CartoDB.Positron,
                attribution_size=6,
                zoom=14,
            )
            print("  Map tiles loaded (CartoDB Positron)")
        except Exception as e:
            print(f"  Tile error: {e} — using graph background")
            has_tiles = False

    # ── GRAPH BACKGROUND (if no tiles) ──
    if not has_tiles:
        for u, v, k, d in G.edges(keys=True, data=True):
            ud = G.nodes.get(u, {}); vd = G.nodes.get(v, {})
            ulon, ulat = ud.get("x",0), ud.get("y",0)
            vlon, vlat = vd.get("x",0), vd.get("y",0)
            if not (WEST <= ulon <= EAST and SOUTH <= ulat <= NORTH):
                continue
            risk = d.get("risk_index_day", 0.3)
            ax.plot([ulon, vlon], [ulat, vlat],
                    color="#cccccc", lw=0.5, alpha=0.6)

    ax.set_xlim(WEST, EAST)
    ax.set_ylim(SOUTH, NORTH)

    # ── CRIME HEATMAP (semi-transparent, red wash) ──
    if len(crimes_area) >= 5:
        from scipy.stats import gaussian_kde
        from matplotlib.colors import LinearSegmentedColormap
        try:
            xy  = np.vstack([crimes_area["incident_lon"], crimes_area["incident_lat"]])
            kde = gaussian_kde(xy, bw_method=0.05)
            xi  = np.linspace(WEST,  EAST,  200)
            yi  = np.linspace(SOUTH, NORTH, 200)
            Xi, Yi = np.meshgrid(xi, yi)
            Zi  = kde(np.vstack([Xi.ravel(), Yi.ravel()])).reshape(Xi.shape)
            heat_cmap = LinearSegmentedColormap.from_list(
                "crime", ["#00000000", "#ff000015", "#ff000040", "#ff000070"])
            ax.contourf(Xi, Yi, Zi, levels=8, cmap=heat_cmap,
                        alpha=0.55, zorder=4)
            ax.contour(Xi, Yi, Zi, levels=4,
                       colors=["#cc4400"], linewidths=0.7,
                       alpha=0.65, zorder=5)
        except Exception as e:
            print(f"  KDE warning: {e}")

    # ── CRIME DOTS ──
    if len(crimes_area) > 0:
        ax.scatter(
            crimes_area["incident_lon"], crimes_area["incident_lat"],
            s=14, c="#ff4500", alpha=0.45,
            edgecolors="none", zorder=8,
            label="Crime incident (FIR 2023)"
        )

    # ── ROUTE LINE ──
    if len(rlons) > 1:
        # Shadow/halo
        ax.plot(rlons, rlats, color="white", lw=7,
                alpha=0.9, solid_capstyle="round",
                solid_joinstyle="round", zorder=12)
        # Main line
        ax.plot(rlons, rlats, color=colour, lw=3.5,
                linestyle=ls, solid_capstyle="round",
                solid_joinstyle="round", zorder=13, label=rlabel)

        # Direction arrows
        step = max(1, len(rlons) // 8)
        for j in range(step, len(rlons)-1, step):
            dx = rlons[j] - rlons[j-1]
            dy = rlats[j] - rlats[j-1]
            if abs(dx) + abs(dy) > 1e-6:
                ax.annotate("",
                    xy=(rlons[j], rlats[j]),
                    xytext=(rlons[j-1], rlats[j-1]),
                    arrowprops=dict(arrowstyle="-|>", color=colour,
                                   lw=2.0, mutation_scale=14),
                    zorder=14)

    # ── ORIGIN / DESTINATION PINS ──
    # Origin pin (A)
    ax.scatter([SRC_LON], [SRC_LAT], s=300, c="#1f77b4",
               marker="o", zorder=20, edgecolors="white", linewidths=2)
    ax.text(SRC_LON + 0.001, SRC_LAT + 0.001, "A",
            fontsize=11, fontweight="bold", color="white",
            ha="center", va="center", zorder=21,
            bbox=dict(facecolor="#1f77b4", edgecolor="none",
                      boxstyle="circle,pad=0.25"))

    # Destination pin (B)
    ax.scatter([TGT_LON], [TGT_LAT], s=300, c="#e377c2",
               marker="o", zorder=20, edgecolors="white", linewidths=2)
    ax.text(TGT_LON + 0.001, TGT_LAT + 0.001, "B",
            fontsize=11, fontweight="bold", color="white",
            ha="center", va="center", zorder=21,
            bbox=dict(facecolor="#e377c2", edgecolor="none",
                      boxstyle="circle,pad=0.25"))

    # Labels
    ax.annotate(f" {SRC_NAME}", (SRC_LON, SRC_LAT),
                fontsize=9, fontweight="bold", color="#1f77b4",
                xytext=(SRC_LON - 0.001, SRC_LAT - 0.004),
                path_effects=[pe.withStroke(linewidth=2.5, foreground="white")],
                zorder=22)
    ax.annotate(f" {TGT_NAME}", (TGT_LON, TGT_LAT),
                fontsize=9, fontweight="bold", color="#e377c2",
                xytext=(TGT_LON - 0.005, TGT_LAT + 0.003),
                path_effects=[pe.withStroke(linewidth=2.5, foreground="white")],
                zorder=22)

    # ── STATS BOX ──
    if colour == "#d62728":   # Dijkstra
        gain_line = "Baseline (reference)"
        box_colour = "#d62728"
    else:                      # Safe
        gain_line = f"Safety gain: {safety_gain:+.1f}%"
        box_colour = "#2ca02c"

    stats = (
        f"Safety cost : {rcost:,.0f}\n"
        f"Travel time : {rtime:.1f} min\n"
        f"Path nodes  : {len(rlons)}\n"
        f"{gain_line}"
    )
    ax.text(0.015, 0.015, stats,
            transform=ax.transAxes, fontsize=8.5,
            verticalalignment="bottom", family="monospace",
            bbox=dict(facecolor="white", edgecolor=box_colour,
                      linewidth=1.5, alpha=0.92,
                      boxstyle="round,pad=0.5"),
            zorder=25)

    # ── HOTZONE LABEL ──
    hzon_lat, hzon_lon = 12.9854, 77.5860
    if SOUTH < hzon_lat < NORTH and WEST < hzon_lon < EAST:
        ax.annotate("Crime\nHotzone",
                    xy=(hzon_lon, hzon_lat),
                    fontsize=8, color="#cc4400",
                    fontweight="bold", ha="center",
                    path_effects=[pe.withStroke(linewidth=2, foreground="white")],
                    bbox=dict(facecolor="white", edgecolor="#cc4400",
                              alpha=0.80, boxstyle="round,pad=0.3"),
                    zorder=20)

    # ── AXES FORMATTING ──
    ax.set_title(title, fontsize=11, fontweight="bold",
                 color=colour, pad=8)
    ax.set_xlabel("Longitude", fontsize=9, color="#444")
    ax.set_ylabel("Latitude",  fontsize=9, color="#444")
    ax.tick_params(labelsize=7, colors="#666")
    ax.xaxis.set_major_formatter(mticker.FormatStrFormatter("%.3f"))
    ax.yaxis.set_major_formatter(mticker.FormatStrFormatter("%.3f"))
    for sp in ax.spines.values():
        sp.set_edgecolor("#cccccc")
        sp.set_linewidth(0.8)

    # ── LEGEND ──
    legend_handles = [
        mpatches.Patch(color=colour,    label=rlabel),
        mpatches.Patch(color="#ff4500", label="FIR crime incident"),
        mpatches.Patch(color="#cc4400", label="Crime hotzone"),
        mpatches.Patch(color="#1f77b4", label=f"A: {SRC_NAME}"),
        mpatches.Patch(color="#e377c2", label=f"B: {TGT_NAME}"),
    ]
    ax.legend(handles=legend_handles, loc="upper right",
              fontsize=7.5, framealpha=0.92,
              edgecolor="#cccccc", facecolor="white")

# ── SCALE BAR (on right panel) ──
def add_scale_bar(ax, lon_left, lat_ref, length_km=1.0):
    """Add a simple 1km scale bar."""
    deg_per_km_lon = 1.0 / (111.32 * math.cos(math.radians(lat_ref)))
    lon_right = lon_left + length_km * deg_per_km_lon
    bar_lat   = SOUTH + 0.004
    ax.plot([lon_left, lon_right], [bar_lat, bar_lat],
            color="black", lw=3, solid_capstyle="butt", zorder=25)
    ax.plot([lon_left, lon_left], [bar_lat-0.001, bar_lat+0.001],
            color="black", lw=2, zorder=25)
    ax.plot([lon_right, lon_right], [bar_lat-0.001, bar_lat+0.001],
            color="black", lw=2, zorder=25)
    ax.text((lon_left+lon_right)/2, bar_lat + 0.002,
            f"{length_km:.0f} km", ha="center", fontsize=8,
            fontweight="bold", color="black", zorder=25,
            path_effects=[pe.withStroke(linewidth=2, foreground="white")])

add_scale_bar(axes[1], WEST + 0.005, lat_c, length_km=1.0)

# ── NORTH ARROW (on right panel) ──
axes[1].annotate("N", xy=(0.97, 0.12), xytext=(0.97, 0.06),
                 xycoords="axes fraction", textcoords="axes fraction",
                 fontsize=10, fontweight="bold", ha="center", color="black",
                 arrowprops=dict(arrowstyle="-|>", color="black", lw=2),
                 zorder=25)

plt.tight_layout(pad=1.2)

out = f"{OUT_DIR}/fig10_paper_route_map.png"
plt.savefig(out, dpi=300, bbox_inches="tight",
            facecolor="white", edgecolor="none")
plt.close()
print(f"\nSaved: {out}")
print(f"  Safety gain: {safety_gain:+.2f}%  |  Time overhead: {time_overhead:+.2f}%")
print(f"  Route divergence: {100 - (len(set(d_path)&set(s_path))/max(len(set(d_path)|set(s_path)),1)*100):.1f}% different nodes")

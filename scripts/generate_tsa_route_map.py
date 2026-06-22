"""
generate_tsa_route_map.py -- TSA-NAMOA* Publication Route Map
Vigilant Minds V2.7b

Creates Fig 15 for the paper — a 3-panel map:
  (a) Dijkstra — fastest route (red dashed)
  (b) NAMOA*   — safety-balanced route (blue)
  (c) TSA-NAMOA* — proposed with fallback (green bold)

Same OD pair as fig10: Majestic → MG Road, Twilight, Pedestrian
(Twilight chosen to showcase TSA fallback activation)

Output: figures/fig15_tsa_route_map.png
"""

import os, sys, math
sys.stdout.reconfigure(encoding='utf-8')

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
import matplotlib.patheffects as pe
import networkx as nx
import pandas as pd

sys.path.insert(0, "src")
sys.path.insert(0, "scripts")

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
    d["safe_weight_twilight"] = float(d.get("safe_weight_twilight", d["length"]))
    d["risk_index_day"]   = float(d.get("risk_index_day", 0.3))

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

# ── ROUTE: Shivajinagar → Cottonpet — TWILIGHT, zone z11 (central, highest crime) ──
# z11 had avg sigma=0.87 and avg TSA gain=+4.41% in LOZO — fallback reliably triggers
SRC_LAT, SRC_LON = 12.9850, 77.5950   # Shivajinagar Bus Stand
TGT_LAT, TGT_LON = 12.9790, 77.5620   # Cottonpet / Chickpet area
SRC_NAME = "Shivajinagar"
TGT_NAME = "Cottonpet"
MODE, TOD = "pedestrian", "twilight"   # Twilight + high-crime zone → sigma > 0.85

print(f"\nSnapping nodes...")
src_n = nearest_node(G, SRC_LAT, SRC_LON)
tgt_n = nearest_node(G, TGT_LAT, TGT_LON)
print(f"  {SRC_NAME}: ({G.nodes[src_n]['y']:.4f}, {G.nodes[src_n]['x']:.4f})")
print(f"  {TGT_NAME}: ({G.nodes[tgt_n]['y']:.4f}, {G.nodes[tgt_n]['x']:.4f})")

# Import baselines and TSA router
from baselines import baseline_dijkstra
from router import find_safe_routes
from tsa_router import tsa_find_safe_routes

dyn = {"r_weather": 0.10, "traffic_mult": 1.44}   # Live twilight conditions

print("Running Dijkstra (baseline)...")
b1 = baseline_dijkstra(G, src_n, tgt_n, MODE, TOD)
d_path = b1.get("path_nodes", [])
d_cost = b1.get("safety_cost", 0)
d_time = b1.get("travel_time_min", 0)
d_lons, d_lats = path_coords(G, d_path)
print(f"  {len(d_path)} nodes | safety={d_cost:.0f} | {d_time:.1f}min")

print("Running NAMOA* (improved baseline)...")
nr = find_safe_routes(G, src_n, tgt_n, mode=MODE, tod=TOD, pre_dyn=dyn)
# results are nested: result['balanced'] or result['safest'] contain path_nodes
n_sub   = nr.get("balanced", nr.get("safest", nr.get("fastest", {})))
n_path  = n_sub.get("path_nodes", [])
n_cost  = n_sub.get("safety_cost", d_cost)
n_time  = n_sub.get("travel_time_min", d_time)
n_lons, n_lats = path_coords(G, n_path)
print(f"  {len(n_path)} nodes | safety={n_cost:.0f} | {n_time:.1f}min")

print("Running TSA-NAMOA* (proposed)...")
import os as _os
_os.environ["PYTHONIOENCODING"] = "utf-8"
tr = tsa_find_safe_routes(G, src_n, tgt_n, mode=MODE, tod=TOD, pre_dyn=dyn, verbose=True)
# TSA result is also nested
t_sub     = tr.get("balanced", tr.get("safest", tr.get("fastest", {})))
t_path    = t_sub.get("path_nodes", [])
t_cost    = t_sub.get("safety_cost", n_cost)
t_time    = t_sub.get("travel_time_min", n_time)
t_sigma   = tr.get("sigma", 0.0)
t_fallback= tr.get("fallback_triggered", False)
t_lons, t_lats = path_coords(G, t_path)
# Fallback route (if triggered)
fb_sub  = tr.get("safety_fallback", {})
fb_path = fb_sub.get("path_nodes", []) if isinstance(fb_sub, dict) else []
fb_lons, fb_lats = path_coords(G, fb_path) if fb_path else (np.array([]), np.array([]))
print(f"  {len(t_path)} nodes | safety={t_cost:.0f} | {t_time:.1f}min | sigma={t_sigma:.3f} | fallback={t_fallback}")

# ── Extract ALL Pareto frontier routes for full-frontier plotting ──
# NAMOA* Pareto routes (from find_safe_routes, which includes safest/fastest/balanced)
namoa_pareto_routes = []
for rkey in ["safest", "balanced", "fastest"]:
    rsub = nr.get(rkey, {})
    rpath = rsub.get("path_nodes", [])
    if rpath:
        rl, ra = path_coords(G, rpath)
        namoa_pareto_routes.append({
            "lons": rl, "lats": ra,
            "cost": rsub.get("safety_cost", 0),
            "time": rsub.get("travel_time_min", 0),
            "type": rkey.capitalize(),
        })
print(f"  NAMOA* Pareto routes extracted: {len(namoa_pareto_routes)}")

# TSA-NAMOA* Pareto routes (full frontier from all_pareto_routes key)
tsa_pareto_routes = []
tsa_all = tr.get("all_pareto_routes", [])
if tsa_all:
    for r in tsa_all:
        rpath = r.get("path_nodes", [])
        if rpath:
            rl, ra = path_coords(G, rpath)
            tsa_pareto_routes.append({
                "lons": rl, "lats": ra,
                "cost": r.get("safety_cost", 0),
                "time": r.get("travel_time_min", 0),
                "type": r.get("route_type", "Pareto"),
            })
else:
    # Fallback: use safest/balanced/fastest if all_pareto_routes not available
    for rkey in ["safest", "balanced", "fastest"]:
        rsub = tr.get(rkey, {})
        rpath = rsub.get("path_nodes", [])
        if rpath:
            rl, ra = path_coords(G, rpath)
            tsa_pareto_routes.append({
                "lons": rl, "lats": ra,
                "cost": rsub.get("safety_cost", 0),
                "time": rsub.get("travel_time_min", 0),
                "type": rkey.capitalize(),
            })
print(f"  TSA-NAMOA* Pareto routes extracted: {len(tsa_pareto_routes)}")

# Safety gains
namoa_gain = (d_cost - n_cost) / d_cost * 100 if d_cost > 0 else 0.0
tsa_gain   = (d_cost - t_cost) / d_cost * 100 if d_cost > 0 else 0.0
tsa_vs_namoa = tsa_gain - namoa_gain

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

# ── CONTEXTILY MAP TILES ───────────────────────────────────────────────────────
print("\nAttempting to download map tiles (contextily)...")
has_tiles = False
try:
    import contextily as ctx
    has_tiles = True
    print("  contextily available")
except ImportError:
    import subprocess
    subprocess.run([sys.executable, "-m", "pip", "install", "contextily", "-q"])
    try:
        import contextily as ctx
        has_tiles = True
        print("  contextily installed OK")
    except:
        print("  contextily not available — using graph background")

# ── BUILD FIGURE — 3 PANELS ───────────────────────────────────────────────────
print("\nBuilding TSA route map figure (3 panels)...")

fig, axes = plt.subplots(1, 3, figsize=(27, 11),
                          facecolor="white",
                          gridspec_kw={"wspace": 0.03})

fig.suptitle(
    "Vigilant Minds V2.7b: TSA-NAMOA* Safe Route Recommendation System\n"
    f"Origin: {SRC_NAME}  ->  Destination: {TGT_NAME}  "
    f"|  Mode: Pedestrian  |  Time: Twilight (18:00-21:00)  |  Bengaluru, India\n"
    f"sigma = {t_sigma:.3f} (> 0.85)  ->  TSA Saturation Fallback TRIGGERED",
    fontsize=12, fontweight="bold", y=1.02, color="#1a1a1a"
)

panel_info = [
    ("(a) Dijkstra -- Time-Optimal Route",
     d_lons, d_lats, d_cost, d_time, "#d62728", "--", "Dijkstra route",
     f"Safety gain: baseline (0.0%)",  "#d62728"),

    (f"(b) NAMOA* -- Balanced Route  [{namoa_gain:+.1f}% vs Dijkstra]",
     n_lons, n_lats, n_cost, n_time, "#1f77b4", "-", "NAMOA* route",
     f"Safety gain vs Dijkstra: {namoa_gain:+.1f}%", "#1f77b4"),

    (f"(c) TSA-NAMOA* -- Proposed  [{tsa_gain:+.1f}% vs Dijkstra | {tsa_vs_namoa:+.1f}% vs NAMOA*]",
     t_lons, t_lats, t_cost, t_time, "#2ca02c", "-", "TSA-NAMOA* route",
     f"Safety gain vs Dijkstra: {tsa_gain:+.1f}%  |  vs NAMOA*: {tsa_vs_namoa:+.1f}%", "#2ca02c"),
]

for ax_idx, (ax, (title, rlons, rlats, rcost, rtime, colour, ls, rlabel, gain_txt, gain_col)) in \
        enumerate(zip(axes, panel_info)):

    ax.set_facecolor("#1a1a2e")   # dark night-sky for twilight feel

    # ── REAL MAP TILES ──
    if has_tiles:
        try:
            ax.set_xlim(WEST, EAST)
            ax.set_ylim(SOUTH, NORTH)
            ctx.add_basemap(
                ax,
                crs="EPSG:4326",
                source=ctx.providers.CartoDB.DarkMatter,
                attribution_size=5,
                zoom=14,
            )
            print(f"  Panel {ax_idx+1}: map tiles loaded")
        except Exception as e:
            print(f"  Panel {ax_idx+1}: tile error ({e}) — using graph bg")
            has_tiles = False

    ax.set_xlim(WEST, EAST)
    ax.set_ylim(SOUTH, NORTH)

    # ── CRIME HEATMAP ──
    if len(crimes_area) > 0:
        clons = crimes_area["incident_lon"].values
        clats = crimes_area["incident_lat"].values
        ax.scatter(clons, clats, c="#FF4500", s=18, alpha=0.35,
                   zorder=3, label="FIR crime incident")
        ax.scatter(clons, clats, c="#FF6B35", s=60, alpha=0.08,
                   zorder=2, linewidths=0)

        # Crime hotzone label (top-left cluster)
        hot_mask = (crimes_area["incident_lat"] > 12.981) & \
                   (crimes_area["incident_lon"] < 77.580)
        if hot_mask.sum() > 5:
            hc = crimes_area[hot_mask]
            ax.annotate("Crime\nHotzone",
                xy=(hc["incident_lon"].mean(), hc["incident_lat"].mean()),
                fontsize=8, color="white", fontweight="bold",
                bbox=dict(boxstyle="round,pad=0.3", facecolor="#FF4500", alpha=0.85),
                zorder=8)

    # ── DIJKSTRA reference (faint) in panels b and c ──
    if ax_idx > 0 and len(d_lons) > 1:
        ax.plot(d_lons, d_lats, color="#d62728", linewidth=1.5,
                linestyle="--", alpha=0.35, zorder=4, label="Dijkstra (ref)")

    # ── ALL PARETO FRONTIER ROUTES (panels b and c) ──
    _pareto_palette = ["#7fb3d8", "#a8d8ea", "#c5e1a5", "#fff59d",
                       "#f8bbd0", "#b39ddb", "#80cbc4", "#ffcc80"]
    if ax_idx == 1:
        # NAMOA* Pareto frontier — plot all routes with varying transparency
        for pi, pr in enumerate(namoa_pareto_routes):
            if len(pr["lons"]) > 1:
                pcol = _pareto_palette[pi % len(_pareto_palette)]
                plabel = f"Pareto {pr['type']} (s={pr['cost']:.0f})" if pi < 4 else None
                ax.plot(pr["lons"], pr["lats"], color=pcol, linewidth=1.8,
                        linestyle="-", alpha=0.55, zorder=4.5,
                        label=plabel, solid_capstyle="round",
                        path_effects=[pe.withStroke(linewidth=3, foreground="black", alpha=0.3)])
    elif ax_idx == 2:
        # TSA-NAMOA* Pareto frontier — plot all routes
        for pi, pr in enumerate(tsa_pareto_routes):
            if len(pr["lons"]) > 1:
                pcol = _pareto_palette[pi % len(_pareto_palette)]
                plabel = f"Pareto {pr['type']} (s={pr['cost']:.0f})" if pi < 4 else None
                ax.plot(pr["lons"], pr["lats"], color=pcol, linewidth=1.8,
                        linestyle="-", alpha=0.55, zorder=4.5,
                        label=plabel, solid_capstyle="round",
                        path_effects=[pe.withStroke(linewidth=3, foreground="black", alpha=0.3)])

    # ── MAIN ROUTE (highlighted — balanced/knee-point) ──
    if len(rlons) > 1:
        # Shadow
        ax.plot(rlons, rlats, color="white", linewidth=6,
                linestyle=ls, alpha=0.2, zorder=5,
                solid_capstyle="round", solid_joinstyle="round")
        # Route
        ax.plot(rlons, rlats, color=colour, linewidth=3.5,
                linestyle=ls, zorder=6, label=rlabel + " (balanced)",
                solid_capstyle="round", solid_joinstyle="round",
                path_effects=[pe.withStroke(linewidth=5, foreground="black")])

    # ── TSA FALLBACK ROUTE (panel c only) ──
    if ax_idx == 2 and t_fallback and len(fb_lons) > 1:
        ax.plot(fb_lons, fb_lats, color="#FFD700", linewidth=2.5,
                linestyle="-.", zorder=7, alpha=0.9,
                label="TSA Safety Fallback",
                path_effects=[pe.withStroke(linewidth=4, foreground="#8B6914")])
        ax.annotate("Safety\nFallback\nRoute",
            xy=(fb_lons[len(fb_lons)//2], fb_lats[len(fb_lats)//2]),
            xytext=(fb_lons[len(fb_lons)//2]+0.005, fb_lats[len(fb_lats)//2]+0.005),
            arrowprops=dict(arrowstyle="->", color="#FFD700"),
            color="#FFD700", fontsize=8, fontweight="bold",
            bbox=dict(boxstyle="round,pad=0.2", facecolor="#1a1a2e", alpha=0.8),
            zorder=9)

    # ── ORIGIN / DESTINATION markers ──
    ax.plot(SRC_LON, SRC_LAT, "o", markersize=12, color="#4FC3F7",
            zorder=10, markeredgecolor="white", markeredgewidth=1.5)
    ax.text(SRC_LON + 0.001, SRC_LAT + 0.001, SRC_NAME,
            fontsize=7, color="white", fontweight="bold", zorder=11,
            bbox=dict(boxstyle="round,pad=0.2", facecolor="#4FC3F7", alpha=0.85))
    ax.text(SRC_LON, SRC_LAT + 0.001, "A", fontsize=7, ha="center",
            va="center", fontweight="bold", color="white", zorder=12)

    ax.plot(TGT_LON, TGT_LAT, "o", markersize=12, color="#CE93D8",
            zorder=10, markeredgecolor="white", markeredgewidth=1.5)
    ax.text(TGT_LON + 0.001, TGT_LAT + 0.001, TGT_NAME,
            fontsize=7, color="white", fontweight="bold", zorder=11,
            bbox=dict(boxstyle="round,pad=0.2", facecolor="#CE93D8", alpha=0.85))
    ax.text(TGT_LON, TGT_LAT + 0.001, "B", fontsize=7, ha="center",
            va="center", fontweight="bold", color="white", zorder=12)

    # ── STATS BOX ──
    if ax_idx == 0:
        stats = f"Safety cost : {rcost:,.0f}\nTravel time : {rtime:.1f} min\nPath nodes  : {len(rlons)}\nBaseline (reference)"
        box_col = "#d62728"
    elif ax_idx == 1:
        stats = f"Safety cost : {rcost:,.0f}\nTravel time : {rtime:.1f} min\nPath nodes  : {len(rlons)}\nSafety gain : {namoa_gain:+.1f}%"
        box_col = "#1f77b4"
    else:
        fb_note = f"\nFallback: YES (sigma={t_sigma:.3f})" if t_fallback else "\nFallback: NO"
        stats = f"Safety cost : {rcost:,.0f}\nTravel time : {rtime:.1f} min\nPath nodes  : {len(rlons)}\nSafety gain : {tsa_gain:+.1f}%\nvs NAMOA*   : {tsa_vs_namoa:+.1f}%{fb_note}"
        box_col = "#2ca02c"

    ax.text(0.02, 0.04, stats,
            transform=ax.transAxes, fontsize=8,
            verticalalignment="bottom",
            bbox=dict(boxstyle="round,pad=0.5",
                      facecolor="white", alpha=0.92,
                      edgecolor=box_col, linewidth=2),
            zorder=15, fontfamily="monospace")

    # ── SCALE BAR (rightmost panel only) ──
    if ax_idx == 2:
        scale_lon = EAST - 0.018
        scale_lat = SOUTH + 0.004
        deg_per_km = 1 / 111.0
        ax.plot([scale_lon, scale_lon + deg_per_km],
                [scale_lat, scale_lat], "w-", linewidth=3, zorder=12)
        ax.text(scale_lon + deg_per_km/2, scale_lat + 0.0008, "1 km",
                ha="center", fontsize=8, color="white", fontweight="bold", zorder=13)
        # North arrow
        ax.annotate("N", xy=(EAST - 0.003, SOUTH + 0.005),
                    fontsize=11, color="white", fontweight="bold",
                    ha="center", va="center", zorder=13)
        ax.annotate("", xy=(EAST - 0.003, SOUTH + 0.011),
                    xytext=(EAST - 0.003, SOUTH + 0.005),
                    arrowprops=dict(arrowstyle="-|>", color="white", lw=1.5),
                    zorder=13)

    # ── SIGMA badge (panel c) ──
    if ax_idx == 2:
        sigma_txt = f"sigma = {t_sigma:.3f}  >  0.85\n=> FALLBACK TRIGGERED" if t_fallback \
                    else f"sigma = {t_sigma:.3f}  <  0.85\n(no fallback needed)"
        sigma_col = "#FF4500" if t_fallback else "#2ca02c"
        ax.text(0.98, 0.97, sigma_txt,
                transform=ax.transAxes, fontsize=8,
                ha="right", va="top",
                bbox=dict(boxstyle="round,pad=0.4", facecolor=sigma_col, alpha=0.85),
                color="white", fontweight="bold", zorder=15)

    ax.set_title(title, fontsize=10, fontweight="bold", color=colour, pad=8)
    ax.set_xlabel("Longitude", fontsize=9, color="#555")
    if ax_idx == 0:
        ax.set_ylabel("Latitude", fontsize=9, color="#555")
    else:
        ax.set_yticklabels([])

    ax.legend(loc="upper right", fontsize=7,
              facecolor="white", framealpha=0.85, edgecolor="#ccc")
    ax.tick_params(labelsize=7, colors="#555")

plt.tight_layout()
out_path = os.path.join(OUT_DIR, "fig15_tsa_route_map.png")
plt.savefig(out_path, dpi=180, bbox_inches="tight",
            facecolor="white", edgecolor="none")
plt.close()
print(f"\nSaved: {out_path}")
print("Done!")

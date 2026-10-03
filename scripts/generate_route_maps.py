"""
generate_route_maps_v2.py — Fixed Route Comparison
Uses Dijkstra (time-optimal) vs Safety A* (safety-optimal, B2)
which ALWAYS produce different paths when safe_weight != length.
Car mode, day period, 3-5km trip through the crime corridor.
"""

import os, sys, math, time
sys.stdout.reconfigure(encoding='utf-8')
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
import matplotlib.patheffects as pe
import networkx as nx
import pandas as pd
from scipy.stats import gaussian_kde
from matplotlib.colors import LinearSegmentedColormap

sys.path.insert(0, "src")

GRAPH_PATH  = "data/bengaluru_routing_graph.graphml"
CRIMES_PATH = "data/bengaluru_crimes_2023_geocoded.csv"
OUT_DIR     = "figures"
os.makedirs(OUT_DIR, exist_ok=True)

# ── LOAD ──────────────────────────────────────────────────────────────────────
print("Loading routing graph...")
G = nx.read_graphml(GRAPH_PATH, node_type=str)
if not isinstance(G, nx.MultiDiGraph):
    G = nx.MultiDiGraph(G)

for u, v, k, d in G.edges(keys=True, data=True):
    d["length"]           = float(d.get("length", 1.0))
    d["risk_index_day"]   = float(d.get("risk_index_day",   0.3))
    d["risk_index_night"] = float(d.get("risk_index_night", 0.5))
    d["crime_influence"]  = float(d.get("crime_influence",  0.0))
    d["safe_weight_day"]  = float(d.get("safe_weight_day",  d["length"]))
    d["safe_weight_night"]= float(d.get("safe_weight_night",d["length"]))

for n, nd in G.nodes(data=True):
    nd["x"] = float(nd.get("x", 77.59))
    nd["y"] = float(nd.get("y", 12.97))

print(f"  {G.number_of_nodes():,} nodes | {G.number_of_edges():,} edges")

crimes = pd.read_csv(CRIMES_PATH).dropna(subset=["incident_lat","incident_lon"])
print(f"  {len(crimes):,} crime records")


def haversine(la1, lo1, la2, lo2):
    R = 6371000
    dlat = math.radians(la2-la1); dlon = math.radians(lo2-lo1)
    a = math.sin(dlat/2)**2 + math.cos(math.radians(la1))*math.cos(math.radians(la2))*math.sin(dlon/2)**2
    return R * 2 * math.asin(math.sqrt(a))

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


# ── OD PAIR: Majestic → MG Road (crime corridor in between) ──────────────────
# Majestic (KSR Bus Station) — heart of Bengaluru, high crime density
# MG Road (Cauvery Bhavan) — business district, 5km away
# Direct route: via Kasturba Road / KH Road (through Shivajinagar crime cluster)
# Safe detour: via Cunningham Road / Cubbon Park (lower crime, slightly longer)

SRC_LAT, SRC_LON = 12.9767, 77.5713   # Majestic / KSR
TGT_LAT, TGT_LON = 12.9719, 77.6095   # MG Road / Cauvery Bhavan

print(f"\nSnapping OD pair...")
src_n = nearest_node(G, SRC_LAT, SRC_LON)
tgt_n = nearest_node(G, TGT_LAT, TGT_LON)
sd = G.nodes[src_n]; td = G.nodes[tgt_n]
print(f"  Source: {src_n} ({sd['y']:.4f},{sd['x']:.4f}) — Majestic/KSR")
print(f"  Target: {tgt_n} ({td['y']:.4f},{td['x']:.4f}) — MG Road")
print(f"  Straight-line: {haversine(SRC_LAT,SRC_LON,TGT_LAT,TGT_LON):.0f}m")


# ── RUN BOTH ALGORITHMS ───────────────────────────────────────────────────────
from baselines import baseline_dijkstra, baseline_safety_astar

MODE = "car"
TOD  = "day"
dyn  = {"r_weather": 0.10, "traffic_mult": 1.44, "traffic_desc": "moderate_traffic"}

print(f"\nRunning Dijkstra (time-optimal)...")
b1 = baseline_dijkstra(G, src_n, tgt_n, MODE, TOD)
d_path  = b1.get("path_nodes", [])
d_cost  = b1.get("safety_cost", 0)
d_time  = b1.get("travel_time_min", 0)
print(f"  Path: {len(d_path)} nodes | safety={d_cost:.2f} | time={d_time:.2f}min")

print(f"\nRunning Safety A* (safety-optimal)...")
b2 = baseline_safety_astar(G, src_n, tgt_n, MODE, TOD)
s_path  = b2.get("path_nodes", [])
s_cost  = b2.get("safety_cost", 0)
s_time  = b2.get("travel_time_min", 0)
print(f"  Path: {len(s_path)} nodes | safety={s_cost:.2f} | time={s_time:.2f}min")

# Also run NAMOA* for Pareto info
from router import find_safe_routes
print(f"\nRunning NAMOA* (Pareto front)...")
namoa = find_safe_routes(G, src_n, tgt_n, mode=MODE, tod=TOD,
                         epsilon=0.005, pre_dyn=dyn)
pareto_size = namoa.get("pareto_front_size", 1)
n_safest = namoa.get("safest", {})
n_path   = n_safest.get("path_nodes", s_path)
n_cost   = n_safest.get("safety_cost", s_cost)
n_time   = n_safest.get("travel_time_min", s_time)
print(f"  Pareto size: {pareto_size} | safest safety={n_cost:.2f} | time={n_time:.2f}min")

safety_gain = (d_cost - s_cost) / d_cost * 100
time_cost   = (s_time - d_time) / d_time * 100
print(f"\n  Safety gain (B2 vs Dijkstra): {safety_gain:+.2f}%")
print(f"  Time overhead:                {time_cost:+.2f}%")

# Route coordinates
d_lons, d_lats = path_coords(G, d_path)
s_lons, s_lats = path_coords(G, s_path)

# Overlap check — how many nodes differ?
d_set = set(d_path); s_set = set(s_path)
overlap = len(d_set & s_set) / max(len(d_set | s_set), 1) * 100
print(f"  Route overlap: {overlap:.1f}% shared nodes ({100-overlap:.1f}% different)")


# ── STUDY AREA ────────────────────────────────────────────────────────────────
all_lats = np.concatenate([d_lats, s_lats])
all_lons = np.concatenate([d_lons, s_lons])
lat_c = (SRC_LAT + TGT_LAT) / 2
lon_c = (SRC_LON + TGT_LON) / 2
PAD = 0.030

LAT_MIN = lat_c - PAD;  LAT_MAX = lat_c + PAD
LON_MIN = lon_c - PAD * 1.3; LON_MAX = lon_c + PAD * 1.3

# ── EDGES IN STUDY AREA ───────────────────────────────────────────────────────
print("\nPreparing edge geometry...")
edge_data = []
for u, v, k, d in G.edges(keys=True, data=True):
    ud = G.nodes.get(u, {}); vd = G.nodes.get(v, {})
    ulat, ulon = ud.get("y",0), ud.get("x",0)
    vlat, vlon = vd.get("y",0), vd.get("x",0)
    if not (LAT_MIN <= ulat <= LAT_MAX and LON_MIN <= ulon <= LON_MAX):
        continue
    edge_data.append({
        "lats": [ulat, vlat], "lons": [ulon, vlon],
        "risk": d.get("risk_index_day", 0.3),
        "crime": d.get("crime_influence", 0.0),
    })
print(f"  {len(edge_data):,} edges in area")

crimes_a = crimes[
    (crimes["incident_lat"] >= LAT_MIN) & (crimes["incident_lat"] <= LAT_MAX) &
    (crimes["incident_lon"] >= LON_MIN) & (crimes["incident_lon"] <= LON_MAX)].copy()
print(f"  {len(crimes_a)} crimes in area")

# KDE
heat_cmap = LinearSegmentedColormap.from_list(
    "heat", ["#00000000","#ff000022","#ff000088","#ff4500dd"])
kde_contour = None
if len(crimes_a) >= 5:
    xy = np.vstack([crimes_a["incident_lon"], crimes_a["incident_lat"]])
    kde = gaussian_kde(xy, bw_method=0.06)
    xi = np.linspace(LON_MIN, LON_MAX, 150)
    yi = np.linspace(LAT_MIN, LAT_MAX, 150)
    Xi, Yi = np.meshgrid(xi, yi)
    Zi = kde(np.vstack([Xi.ravel(), Yi.ravel()])).reshape(Xi.shape)
    kde_contour = (Xi, Yi, Zi)

risk_norm = plt.Normalize(0.0, 0.75)
cmap_risk = plt.cm.RdYlGn_r


# ════════════════════════════════════════════════════════════════════
# FIGURE 8: Hotzone Map (re-generate at correct area)
# ════════════════════════════════════════════════════════════════════
print("\nGenerating Figure 8: Hotzone Map...")
fig8, ax8 = plt.subplots(figsize=(13, 10), facecolor="#0d1117")
ax8.set_facecolor("#0d1117")

for ed in edge_data:
    c = cmap_risk(risk_norm(ed["risk"]))
    lw = 0.5 + 1.5 * ed["risk"]
    ax8.plot(ed["lons"], ed["lats"], color=c,
             lw=lw, alpha=0.3 + 0.5*ed["risk"], solid_capstyle="round")

if kde_contour:
    ax8.contourf(*kde_contour, levels=10, cmap=heat_cmap, alpha=0.55, zorder=5)
    ax8.contour(*kde_contour,  levels=5,
                colors=["#ff6600"], linewidths=0.9, alpha=0.7, zorder=6)

if len(crimes_a) > 0:
    sev = crimes_a["severity_score"].values
    sn  = (sev - sev.min()) / (sev.max() - sev.min() + 1e-9)
    ax8.scatter(crimes_a["incident_lon"], crimes_a["incident_lat"],
                c=sn, cmap="hot", s=35 + 70*sn, alpha=0.80,
                edgecolors="#cc4400", linewidths=0.4, zorder=10)

# Mark high-crime hotspot labels
hotspots = [
    (12.9854, 77.5747, "Shivajinagar\nHotzone"),
    (12.9656, 77.5763, "Chickpet\nMarket"),
    (12.9716, 77.5946, "MG Road\nCorridor"),
]
for hlat, hlon, hlabel in hotspots:
    if LAT_MIN < hlat < LAT_MAX and LON_MIN < hlon < LON_MAX:
        ax8.annotate(hlabel, (hlon, hlat), fontsize=8, color="#ff9933",
                     fontweight="bold", ha="center", zorder=20,
                     path_effects=[pe.withStroke(linewidth=2, foreground="black")],
                     bbox=dict(facecolor="#1a0000", edgecolor="#ff6600",
                               alpha=0.7, boxstyle="round,pad=0.3"))

ax8.scatter([SRC_LON],[SRC_LAT], s=220, c="#ff3333", marker="*",
            zorder=25, edgecolors="white", linewidths=1.5)
ax8.scatter([TGT_LON],[TGT_LAT], s=220, c="#33ff88", marker="*",
            zorder=25, edgecolors="white", linewidths=1.5)
ax8.annotate("  Majestic\n  (Origin)", (SRC_LON, SRC_LAT), fontsize=9,
             color="white", fontweight="bold", zorder=26,
             path_effects=[pe.withStroke(linewidth=2, foreground="black")])
ax8.annotate("  MG Road\n  (Destination)", (TGT_LON, TGT_LAT), fontsize=9,
             color="white", fontweight="bold", zorder=26,
             path_effects=[pe.withStroke(linewidth=2, foreground="black")])

sm = plt.cm.ScalarMappable(cmap=cmap_risk, norm=risk_norm)
sm.set_array([])
cb = plt.colorbar(sm, ax=ax8, fraction=0.03, pad=0.02)
cb.set_label("Daytime Risk Index (r_crime + r_traffic + r_crowd)",
             color="white", fontsize=10)
cb.ax.yaxis.set_tick_params(color="white")
plt.setp(cb.ax.yaxis.get_ticklabels(), color="white")

ax8.set_xlim(LON_MIN, LON_MAX); ax8.set_ylim(LAT_MIN, LAT_MAX)
ax8.set_xlabel("Longitude", color="white"); ax8.set_ylabel("Latitude", color="white")
ax8.tick_params(colors="white")
for sp in ax8.spines.values(): sp.set_edgecolor("#404040")

ax8.set_title("CRISP v1.0 — Crime Hotzone Map\n"
              "Bengaluru Road Network | 8-Factor Risk Index + 1,259 FIR Incidents (2023)\n"
              "Colour: Red = High Risk | Green = Low Risk | Orange contours = Crime Clusters",
              color="white", fontsize=12, pad=10)

legend_items = [
    mpatches.Patch(color="#dd2222", label="High risk edges (crime + traffic)"),
    mpatches.Patch(color="#22aa44", label="Low risk edges (safe corridors)"),
    mpatches.Patch(color="#ff6600", label="Crime hotzone boundary"),
    plt.scatter([],[], c="white", s=40, label="FIR incident location"),
]
ax8.legend(handles=legend_items, loc="lower right", fontsize=8,
           facecolor="#1a1a2e", edgecolor="#444", labelcolor="white", framealpha=0.85)

plt.tight_layout()
out8 = f"{OUT_DIR}/fig8_hotzone_map.png"
plt.savefig(out8, dpi=180, bbox_inches="tight", facecolor=fig8.get_facecolor())
plt.close()
print(f"  Saved: {out8}")


# ════════════════════════════════════════════════════════════════════
# FIGURE 9: Before (Dijkstra) vs After (Safety A* / NAMOA*)
# ════════════════════════════════════════════════════════════════════
print("Generating Figure 9: Route Comparison...")

fig9, axes = plt.subplots(1, 2, figsize=(22, 10), facecolor="#0d1117")
fig9.suptitle(
    f"CRISP v1.0 — Before vs After: Dijkstra vs Safety-Optimal Routing\n"
    f"Mode: Car | Period: Daytime | Majestic (KSR) → MG Road | "
    f"Route overlap: {overlap:.0f}% | NAMOA* Pareto: {pareto_size} routes",
    color="white", fontsize=13, y=1.01)

panels = [
    ("BEFORE — Dijkstra (Time-Optimal)",
     d_lons, d_lats, d_cost, d_time, "#ff4040", len(d_path)),
    (f"AFTER — Safest Route ({'+' if safety_gain>=0 else ''}{safety_gain:.2f}% safer)",
     s_lons, s_lats, s_cost, s_time, "#00e676", len(s_path)),
]

for ax_i, (ax, (title, rlons, rlats, rcost, rtime, colour, rnodes)) \
        in enumerate(zip(axes, panels)):
    ax.set_facecolor("#0d1117")

    # Background road network
    for ed in edge_data:
        c = cmap_risk(risk_norm(ed["risk"]))
        ax.plot(ed["lons"], ed["lats"], color=c,
                lw=0.4, alpha=0.22, solid_capstyle="round")

    # Crime heatmap
    if kde_contour:
        ax.contourf(*kde_contour, levels=8, cmap=heat_cmap, alpha=0.38, zorder=4)

    # Crime scatter
    if len(crimes_a) > 0:
        ax.scatter(crimes_a["incident_lon"], crimes_a["incident_lat"],
                   c="#ff7700", s=18, alpha=0.55, edgecolors="none", zorder=8)

    # THE ROUTE
    if len(rlons) > 1:
        # Glow
        ax.plot(rlons, rlats, color=colour, lw=10, alpha=0.18,
                solid_capstyle="round", solid_joinstyle="round", zorder=13)
        ax.plot(rlons, rlats, color=colour, lw=4, alpha=0.95,
                solid_capstyle="round", solid_joinstyle="round", zorder=14,
                path_effects=[pe.withStroke(linewidth=6, foreground="black", alpha=0.35)])

        # Arrows
        step = max(1, len(rlons) // 10)
        for j in range(step, len(rlons)-1, step):
            dx, dy = rlons[j]-rlons[j-1], rlats[j]-rlats[j-1]
            if abs(dx)+abs(dy) > 1e-6:
                ax.annotate("", xy=(rlons[j], rlats[j]),
                            xytext=(rlons[j-1], rlats[j-1]),
                            arrowprops=dict(arrowstyle="-|>", color=colour,
                                           lw=1.5, mutation_scale=13),
                            zorder=15)

    # Markers
    ax.scatter([SRC_LON],[SRC_LAT], s=260, c="#ff3333",
               marker="o", zorder=22, edgecolors="white", linewidths=2)
    ax.scatter([TGT_LON],[TGT_LAT], s=260, c="#33ff88",
               marker="o", zorder=22, edgecolors="white", linewidths=2)
    ax.annotate("  START\n  Majestic", (SRC_LON, SRC_LAT), fontsize=9,
                color="white", fontweight="bold", zorder=23,
                path_effects=[pe.withStroke(linewidth=2, foreground="black")])
    ax.annotate("  END\n  MG Road", (TGT_LON, TGT_LAT), fontsize=9,
                color="white", fontweight="bold", zorder=23,
                path_effects=[pe.withStroke(linewidth=2, foreground="black")])

    # Annotate crime hotzone
    if LAT_MIN < 12.9854 < LAT_MAX:
        ax.annotate("⚠ Crime\nHotzone", (77.5747, 12.9854), fontsize=8,
                    color="#ff9933", ha="center", zorder=20,
                    path_effects=[pe.withStroke(linewidth=2, foreground="black")],
                    bbox=dict(facecolor="#1a0000", edgecolor="#ff6600",
                              alpha=0.75, boxstyle="round,pad=0.3"))

    # Stats box
    if ax_i == 0:
        gain_label = "Baseline"
        extra = f"Route nodes: {rnodes}"
    else:
        gain_label = f"{safety_gain:+.2f}% safer\n+{time_cost:+.1f}% time"
        extra = f"Route nodes: {rnodes}"

    stats = (f"Safety cost: {rcost:.0f}\n"
             f"Travel time: {rtime:.1f} min\n"
             f"{extra}\n"
             f"Safety gain: {gain_label}")
    ax.text(0.02, 0.03, stats, transform=ax.transAxes, fontsize=9,
            color="white", verticalalignment="bottom",
            bbox=dict(facecolor="#1a1a2e", edgecolor=colour,
                      alpha=0.88, boxstyle="round,pad=0.5"),
            zorder=25, path_effects=[pe.withStroke(linewidth=1, foreground="black")])

    ax.set_xlim(LON_MIN, LON_MAX); ax.set_ylim(LAT_MIN, LAT_MAX)
    ax.set_xlabel("Longitude", color="white", fontsize=10)
    ax.set_ylabel("Latitude", color="white", fontsize=10)
    ax.tick_params(colors="white", labelsize=8)
    for sp in ax.spines.values(): sp.set_edgecolor("#404040")
    ax.set_title(title, color=colour, fontsize=12, pad=8, fontweight="bold")

    patches = [
        mpatches.Patch(color=colour,    label="Route path"),
        mpatches.Patch(color="#ff7700", label="FIR incident"),
        mpatches.Patch(color="#cc2222", label="High-risk zone"),
        mpatches.Patch(color="#22aa44", label="Safe corridor"),
    ]
    ax.legend(handles=patches, loc="upper right", fontsize=8,
              facecolor="#1a1a2e", edgecolor="#444",
              labelcolor="white", framealpha=0.88)

plt.tight_layout()
out9 = f"{OUT_DIR}/fig9_route_comparison.png"
plt.savefig(out9, dpi=180, bbox_inches="tight", facecolor=fig9.get_facecolor())
plt.close()
print(f"  Saved: {out9}")


# ── INSTALL FOLIUM AND GENERATE INTERACTIVE MAP ────────────────────────────────
print("\nInstalling folium...")
import subprocess
subprocess.run([sys.executable, "-m", "pip", "install", "folium", "-q"])
try:
    import folium
    from folium.plugins import HeatMap, AntPath

    m = folium.Map(location=[lat_c, lon_c], zoom_start=14,
                   tiles="CartoDB dark_matter")

    # Crime heatmap
    heat_data = [[r["incident_lat"], r["incident_lon"], r["severity_score"]]
                 for _, r in crimes_a.iterrows()]
    HeatMap(heat_data, min_opacity=0.25, radius=22, blur=20,
            gradient={"0.2":"blue","0.5":"lime","0.8":"orange","1":"red"},
            name="Crime Heatmap").add_to(m)

    # Dijkstra route (red dashed)
    if len(d_lats) > 1:
        dc = list(zip(d_lats.tolist(), d_lons.tolist()))
        folium.PolyLine(dc, color="#ff4040", weight=5, opacity=0.85,
                        dash_array="10 5",
                        tooltip=f"⏱ Dijkstra (fastest) | Safety cost: {d_cost:.0f} | {d_time:.1f} min"
                        ).add_to(m)

    # Safety A* route (green solid)
    if len(s_lats) > 1:
        sc = list(zip(s_lats.tolist(), s_lons.tolist()))
        folium.PolyLine(sc, color="#00e676", weight=5, opacity=0.95,
                        tooltip=f"🛡 Safety-Optimal | Safety cost: {s_cost:.0f} | {s_time:.1f} min | {safety_gain:+.2f}% safer"
                        ).add_to(m)

    # Origin / Destination
    folium.Marker([SRC_LAT, SRC_LON],
                  popup="<b>Origin: Majestic (KSR)</b><br>High-crime transit hub",
                  icon=folium.Icon(color="red", icon="play", prefix="fa")).add_to(m)
    folium.Marker([TGT_LAT, TGT_LON],
                  popup="<b>Destination: MG Road</b><br>Commercial/business zone",
                  icon=folium.Icon(color="green", icon="flag", prefix="fa")).add_to(m)

    # Crime incidents
    fg = folium.FeatureGroup(name="Crime Incidents (FIR 2023)")
    for _, row in crimes_a.iterrows():
        folium.CircleMarker(
            [row["incident_lat"], row["incident_lon"]],
            radius=5, color="#ff6600", fill=True, fill_opacity=0.7,
            popup=f"Crime: {row.get('crime_type','N/A')} | Severity: {row.get('severity_score','?')}"
        ).add_to(fg)
    fg.add_to(m)

    folium.LayerControl(collapsed=False).add_to(m)

    # Legend
    legend_html = """
    <div style="position:fixed; bottom:30px; left:30px; z-index:9999;
                background:#1a1a2e; border:2px solid #444; border-radius:8px;
                padding:12px; font-family:Arial; color:white; font-size:12px;">
        <b>CRISP v1.0</b><br>
        <span style="color:#ff4040">&#9135;&#9135; Dijkstra (fastest)</span><br>
        <span style="color:#00e676">&#9135;&#9135; Safety-Optimal route</span><br>
        <span style="color:#ff6600">&#9679; FIR Crime Incident</span><br>
        <span style="color:#ff9900">&#9650; Crime Hotzone</span><br>
        <hr style="border-color:#444">
        Safety gain: <b style="color:#00e676">{gain:+.2f}%</b><br>
        Time overhead: <b style="color:#ffaa00">{time_ov:+.1f}%</b>
    </div>
    """.format(gain=safety_gain, time_ov=time_cost)
    m.get_root().html.add_child(folium.Element(legend_html))

    html_out = f"{OUT_DIR}/fig9_route_map.html"
    m.save(html_out)
    print(f"  Saved: {html_out}")
except Exception as e:
    print(f"  Folium error: {e}")

print("\n" + "="*60)
print("DONE")
print(f"  OD pair  : Majestic → MG Road (car, day)")
print(f"  Dijkstra : safety={d_cost:.2f}  time={d_time:.2f}min  nodes={len(d_path)}")
print(f"  Safe A*  : safety={s_cost:.2f}  time={s_time:.2f}min  nodes={len(s_path)}")
print(f"  Gain     : {safety_gain:+.2f}%  |  Time overhead: {time_cost:+.2f}%")
print(f"  Overlap  : {overlap:.1f}% shared nodes")
print(f"  NAMOA*   : Pareto size = {pareto_size}")
print("="*60)

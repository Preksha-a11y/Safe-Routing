"""Find best short OD pair inside crime cluster with multiple route alternatives."""
import sys, math
import pandas as pd
import networkx as nx
import numpy as np

sys.path.insert(0, "src")

print("Loading graph...")
G = nx.read_graphml("data/bengaluru_routing_graph.graphml", node_type=str)
if not isinstance(G, nx.MultiDiGraph):
    G = nx.MultiDiGraph(G)

for u, v, k, d in G.edges(keys=True, data=True):
    d["length"] = float(d.get("length", 1.0))
    d["safe_weight_night"] = float(d.get("safe_weight_night", d["length"]))
for n, nd in G.nodes(data=True):
    nd["x"] = float(nd.get("x", 77.59))
    nd["y"] = float(nd.get("y", 12.97))

crimes = pd.read_csv("data/bengaluru_crimes_2023_geocoded.csv").dropna(
    subset=["incident_lat","incident_lon"])

# Find top crime cluster centroid (highest density zone)
from scipy.stats import gaussian_kde
xy = np.vstack([crimes["incident_lon"], crimes["incident_lat"]])
kde = gaussian_kde(xy, bw_method=0.04)
xi = np.linspace(77.53, 77.65, 60)
yi = np.linspace(12.90, 13.02, 60)
Xi, Yi = np.meshgrid(xi, yi)
Zi = kde(np.vstack([Xi.ravel(), Yi.ravel()])).reshape(Xi.shape)
peak_idx = np.unravel_index(Zi.argmax(), Zi.shape)
peak_lon, peak_lat = Xi[peak_idx], Yi[peak_idx]
print(f"Crime cluster peak: {peak_lat:.4f}, {peak_lon:.4f}")

# Find nodes within 500m of the peak (source candidates)
def haversine(lat1, lon1, lat2, lon2):
    R = 6371000
    dlat = math.radians(lat2-lat1)
    dlon = math.radians(lon2-lon1)
    a = math.sin(dlat/2)**2 + math.cos(math.radians(lat1))*math.cos(math.radians(lat2))*math.sin(dlon/2)**2
    return R * 2 * math.asin(math.sqrt(a))

# Collect nodes near crime peak
near_nodes = []
for n, nd in G.nodes(data=True):
    d = haversine(peak_lat, peak_lon, nd["y"], nd["x"])
    if d < 400:
        near_nodes.append((n, nd["y"], nd["x"], d))

near_nodes.sort(key=lambda x: x[3])
print(f"Nodes within 400m of peak: {len(near_nodes)}")

# Try pairs: src near peak, tgt 800m-1800m away in lower-crime area
from baselines import baseline_dijkstra

best_pairs = []
for src_n, src_lat, src_lon, _ in near_nodes[:8]:
    for tgt_n, tgt_data in list(G.nodes(data=True))[:]:
        tgt_lat, tgt_lon = tgt_data["y"], tgt_data["x"]
        d = haversine(src_lat, src_lon, tgt_lat, tgt_lon)
        if not (800 <= d <= 1800):
            continue
        # Check tgt is in lower-crime area (crime density < 0.3 at tgt)
        tgt_density = float(kde([[tgt_lon], [tgt_lat]])[0])
        peak_density = float(Zi.max())
        if tgt_density > 0.4 * peak_density:
            continue
        best_pairs.append((src_n, tgt_n, src_lat, src_lon, tgt_lat, tgt_lon, round(d)))

print(f"Candidate pairs: {len(best_pairs)}")

# Test top candidates for actual Pareto diversity
from router import find_safe_routes
dyn = {"r_weather": 0.10, "traffic_mult": 0.90, "traffic_desc": "night"}

tested = 0
results = []
for src_n, tgt_n, slat, slon, tlat, tlon, dist in best_pairs[:60]:
    if tested >= 15:
        break
    try:
        r = find_safe_routes(G, src_n, tgt_n, mode="pedestrian", tod="night",
                             epsilon=0.003, pre_dyn=dyn)
        if "error" in r:
            continue
        pareto = r.get("pareto_front_size", 1)
        b1 = baseline_dijkstra(G, src_n, tgt_n, "pedestrian", "night")
        gain = (b1["safety_cost"] - r["safest"]["safety_cost"]) / b1["safety_cost"] * 100
        results.append((pareto, gain, src_n, tgt_n, slat, slon, tlat, tlon, dist,
                        b1["safety_cost"], r["safest"]["safety_cost"],
                        b1["travel_time_min"], r["safest"]["travel_time_min"]))
        tested += 1
        if pareto >= 2:
            print(f"  GOOD: pareto={pareto} gain={gain:+.2f}% dist={dist}m src={src_n} tgt={tgt_n}")
    except Exception as e:
        pass

results.sort(key=lambda x: (-x[0], -x[1]))
print("\nTop 5 OD pairs:")
for i, r in enumerate(results[:5]):
    pareto, gain, src_n, tgt_n, slat, slon, tlat, tlon, dist, b1c, safc, b1t, saft = r
    print(f"  [{i+1}] pareto={pareto} gain={gain:+.2f}% dist={dist}m time={b1t:.1f}min")
    print(f"       src={src_n} ({slat:.4f},{slon:.4f})")
    print(f"       tgt={tgt_n} ({tlat:.4f},{tlon:.4f})")

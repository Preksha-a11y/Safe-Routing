"""
apply_opencellid.py -- Update graph r_coverage using OpenCelliD towers
Vigilant Minds V2.7b

Reads the existing routing graph, replaces OSM-mast-based r_coverage
with OpenCelliD-based r_coverage (10,000+ real Bengaluru cell towers),
then recomputes safe_weight_day and safe_weight_night.

Run ONCE after:
  1. scripts/process_opencellid.py  (download towers -> data/blr_cell_towers.json)
  2. python scripts/apply_opencellid.py

Output: data/bengaluru_routing_graph.graphml (overwritten in-place)
"""

import sys, os, json, math, time
import networkx as nx

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

# \u2500\u2500 CONFIG \u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500
TOWER_FILE   = "data/blr_cell_towers.json"
GRAPH_IN     = "data/bengaluru_routing_graph.graphml"
GRAPH_OUT    = "data/bengaluru_routing_graph.graphml"   # overwrite in-place

# Coverage scoring thresholds
# If edge midpoint is within tower range_m: excellent signal -> r=0
# Beyond range: signal degrades linearly, capped at 1.0 (no signal)
COVERAGE_MAX_DIST = 1500   # beyond this metres -> r_coverage = 1.0
PENALTY_MULTIPLIER = 4.0   # must match risk_engine.py

# Weight profiles for safe_weight recomputation
# (must match router.py WEIGHT_PROFILES)
WEIGHT_PROFILES = {
    "pedestrian": dict(crime=0.25, light=0.20, traffic=0.05, weather=0.05,
                       coverage=0.15, police=0.10, hospital=0.05, crowd=0.15),
    "cyclist":    dict(crime=0.20, light=0.15, traffic=0.15, weather=0.10,
                       coverage=0.10, police=0.10, hospital=0.05, crowd=0.15),
    "auto":       dict(crime=0.20, light=0.10, traffic=0.20, weather=0.10,
                       coverage=0.10, police=0.10, hospital=0.05, crowd=0.15),
    "car":        dict(crime=0.15, light=0.05, traffic=0.30, weather=0.15,
                       coverage=0.10, police=0.10, hospital=0.05, crowd=0.10),
}
# Use pedestrian weights as primary (most safety-critical)
W = WEIGHT_PROFILES["pedestrian"]


def haversine_m(lat1, lon1, lat2, lon2):
    """Fast haversine distance in metres."""
    R = 6371000
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = (math.sin(dlat/2)**2 +
         math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) *
         math.sin(dlon/2)**2)
    return R * 2 * math.asin(math.sqrt(a))


def build_kdtree(towers):
    """Build simple flat list sorted for nearest-neighbour queries."""
    # Convert to radians for fast lookup
    pts = []
    for t in towers:
        pts.append((
            math.radians(t["lat"]),
            math.radians(t["lon"]),
            t["lat"], t["lon"],
            t.get("range_m", 300),
        ))
    return pts


def nearest_tower(pts, lat, lon):
    """Find nearest tower using brute-force (fast enough for ~10k towers)."""
    rlat = math.radians(lat)
    rlon = math.radians(lon)
    best_dist = float("inf")
    best_range = 300

    for plat, plon, tlat, tlon, trange in pts:
        # Approximate distance using lat/lon differences (fast, good enough)
        dlat = rlat - plat
        dlon = (rlon - plon) * math.cos(rlat)
        dist2 = dlat*dlat + dlon*dlon
        if dist2 < best_dist:
            best_dist = dist2
            best_range = trange
            best_tlat, best_tlon = tlat, tlon

    # Exact haversine for winner only
    exact_dist = haversine_m(lat, lon, best_tlat, best_tlon)
    return exact_dist, best_range


def coverage_risk(dist_m, tower_range_m):
    """
    Compute r_coverage from distance to nearest tower and its signal range.

    Within tower range:          r = 0.0  (excellent signal)
    At 1.5x range:               r = 0.5  (marginal signal)
    Beyond 2x range or >1500m:  r = 1.0  (dead zone / no signal)
    """
    if dist_m <= tower_range_m:
        return 0.0
    elif dist_m >= COVERAGE_MAX_DIST:
        return 1.0
    else:
        # Linear interpolation from range_m to COVERAGE_MAX_DIST
        return min(1.0, (dist_m - tower_range_m) / max(COVERAGE_MAX_DIST - tower_range_m, 1))


def recompute_safe_weight(data, tod):
    """Recompute safe_weight for an edge using updated r_coverage."""
    length = float(data.get("length", 1.0))

    r_crime    = float(data.get("r_crime",    0.3))
    r_light    = float(data.get("r_light",    0.5))
    r_traffic  = float(data.get("r_traffic",  0.3))
    r_weather  = 0.0   # static build: assume clear
    r_coverage = float(data.get("r_coverage", 0.5))
    r_police   = float(data.get("r_police",   0.5))
    r_medical  = float(data.get("r_medical",  0.5))
    r_crowd    = float(data.get("crowd_density_norm", 0.3))

    # Night: lighting risk fully applies; day: lighting ignored
    r_light_eff = r_light if tod == "night" else 0.0

    total_risk = (W["crime"]    * r_crime   +
                  W["light"]    * r_light_eff +
                  W["traffic"]  * r_traffic  +
                  W["weather"]  * r_weather  +
                  W["coverage"] * r_coverage +
                  W["police"]   * r_police   +
                  W["hospital"] * r_medical  +
                  W["crowd"]    * r_crowd)

    return length * (1.0 + PENALTY_MULTIPLIER * total_risk)


def main():
    print("=" * 60)
    print("OpenCelliD Graph Updater -- Vigilant Minds V2.7b")
    print("=" * 60)

    # Load towers
    if not os.path.exists(TOWER_FILE):
        print(f"ERROR: {TOWER_FILE} not found.")
        print("Run: python scripts/process_opencellid.py --token YOUR_TOKEN")
        sys.exit(1)

    with open(TOWER_FILE) as f:
        tower_data = json.load(f)
    towers = tower_data["towers"]
    print(f"Loaded {len(towers):,} cell towers from {TOWER_FILE}")

    # Build spatial index
    print("Building spatial index...")
    pts = build_kdtree(towers)

    # Load graph
    print(f"Loading graph: {GRAPH_IN}")
    t0 = time.time()
    G = nx.read_graphml(GRAPH_IN, node_type=str)
    if not isinstance(G, nx.MultiDiGraph):
        G = nx.MultiDiGraph(G)
    print(f"Graph loaded in {time.time()-t0:.1f}s | "
          f"{G.number_of_nodes():,} nodes | {G.number_of_edges():,} edges")

    # Pre-compute node coordinates
    node_coords = {}
    for n, d in G.nodes(data=True):
        try:
            node_coords[n] = (float(d["y"]), float(d["x"]))
        except (KeyError, ValueError):
            node_coords[n] = (12.97, 77.59)  # fallback: BLR centre

    # Update r_coverage for every edge
    print("Updating r_coverage using OpenCelliD data...")
    t0 = time.time()
    total_edges = G.number_of_edges()
    updated = 0
    old_cov_sum = 0.0
    new_cov_sum = 0.0

    for i, (u, v, k, data) in enumerate(G.edges(keys=True, data=True)):
        if i % 10000 == 0:
            pct = i / total_edges * 100
            print(f"  Progress: {i:,}/{total_edges:,} ({pct:.0f}%)", end="\r")

        # Midpoint of edge
        ulat, ulon = node_coords.get(str(u), (12.97, 77.59))
        vlat, vlon = node_coords.get(str(v), (12.97, 77.59))
        mid_lat = (ulat + vlat) / 2
        mid_lon = (ulon + vlon) / 2

        # Nearest tower
        dist_m, range_m = nearest_tower(pts, mid_lat, mid_lon)
        new_r_cov = coverage_risk(dist_m, range_m)

        old_cov_sum += float(data.get("r_coverage", 0.5))
        new_cov_sum += new_r_cov

        # Update graph
        data["r_coverage"]        = round(new_r_cov, 4)
        data["dist_to_cell_tower"] = round(dist_m, 1)
        data["safe_weight_day"]    = round(recompute_safe_weight(data, "day"),   4)
        data["safe_weight_night"]  = round(recompute_safe_weight(data, "night"), 4)
        updated += 1

    elapsed = time.time() - t0
    print(f"\n  Updated {updated:,} edges in {elapsed:.1f}s")
    print(f"  Avg r_coverage:  OSM={old_cov_sum/updated:.3f}  ->  OpenCelliD={new_cov_sum/updated:.3f}")

    # Save
    print(f"\nSaving updated graph -> {GRAPH_OUT}")
    t0 = time.time()
    nx.write_graphml(G, GRAPH_OUT)
    print(f"Saved in {time.time()-t0:.1f}s")
    print("\nDone! Re-run evaluation to see improved coverage scores.")


if __name__ == "__main__":
    main()

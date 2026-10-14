"""
apply_temporal_decay.py -- Upgrade crime influence with temporal decay
CRISP v1.0

Previously: crime_influence was computed using raw severity only (no date weighting)
            => old FIRs had same weight as recent ones.

Now: effective_severity = severity_score * exp(-lambda * age_days)
     lambda = 0.01 / day  (half-life ~69 days)

Pipeline:
  1. Load bengaluru_crimes_2023_geocoded.csv (has incident_lat, incident_lon, date_reported)
  2. Compute temporal weight per crime
  3. Snap incidents to nearest routing-graph node via KDTree
  4. For each crime node: Dijkstra on routing graph (road network distance, 2km radius)
  5. crime_influence += eff_severity * spatial_decay(road_dist, sigma=500m)
  6. Re-normalise: r_crime = log1p(influence) / log1p(max_influence)
  7. Re-compute safe_weight_day / safe_weight_night using existing risk factors
  8. Save updated bengaluru_routing_graph.graphml

Usage:
  python scripts/apply_temporal_decay.py
  python scripts/apply_temporal_decay.py --lambda 0.005 --sigma 400
  python scripts/apply_temporal_decay.py --dry-run   (compute but don't save)
"""

import os
import sys
import math
import time
import json
import argparse
import numpy as np
import pandas as pd
import networkx as nx
from datetime import datetime

# ── PARAMETERS ────────────────────────────────────────────────────────────────
LAMBDA_DEFAULT  = 0.0231    # temporal decay per day (half-life ~30 days)
SIGMA_DEFAULT   = 500.0     # spatial decay radius in metres (road network)
MAX_RADIUS      = 2000.0    # max road distance to propagate influence (m)
PENALTY_MULT    = 4.0       # must match risk_engine.py PENALTY_MULTIPLIER

GRAPH_PATH      = "data/bengaluru_routing_graph.graphml"
CRIMES_PATH     = "data/bengaluru_crimes_2023_geocoded.csv"
RESULTS_PATH    = "data/temporal_decay_results.json"


# ── SPATIAL DECAY ─────────────────────────────────────────────────────────────
def spatial_decay(road_dist_m: float, sigma: float) -> float:
    """Gaussian decay on road network distance."""
    if road_dist_m > MAX_RADIUS:
        return 0.0
    return math.exp(-(road_dist_m ** 2) / (2 * sigma ** 2))


# ── LOAD & VALIDATE CRIMES ────────────────────────────────────────────────────
def load_crimes(path: str, lambda_t: float) -> pd.DataFrame:
    """Load geocoded crimes and compute temporal-weighted severity."""
    print(f"Loading crimes from {path}...")
    df = pd.read_csv(path)

    # Require lat/lon and date
    lat_col = next((c for c in df.columns
                    if c.lower() in ["incident_lat", "lat", "latitude"]), None)
    lon_col = next((c for c in df.columns
                    if c.lower() in ["incident_lon", "lon", "longitude"]), None)
    date_col = next((c for c in df.columns
                     if "date" in c.lower()), None)
    sev_col  = next((c for c in df.columns
                     if "severity" in c.lower()), None)

    missing = [n for n, c in [("lat", lat_col), ("lon", lon_col),
                               ("date", date_col), ("severity", sev_col)]
               if c is None]
    if missing:
        raise ValueError(f"Crime CSV missing columns: {missing}. "
                         f"Available: {df.columns.tolist()}")

    df = df.rename(columns={lat_col: "lat", lon_col: "lon",
                             date_col: "date_reported", sev_col: "severity"})
    df = df.dropna(subset=["lat", "lon", "date_reported", "severity"])

    # Parse dates
    df["date_reported"] = pd.to_datetime(df["date_reported"], errors="coerce")
    df = df.dropna(subset=["date_reported"])

    # Reference date: day after latest crime (simulates "analysis day")
    ref_date = df["date_reported"].max() + pd.Timedelta(days=1)
    print(f"  Reference date: {ref_date.date()}  "
          f"(day after latest crime: {df['date_reported'].max().date()})")

    df["age_days"] = (ref_date - df["date_reported"]).dt.days.clip(lower=0)
    df["temporal_w"] = np.exp(-lambda_t * df["age_days"])
    df["eff_severity"] = df["severity"].astype(float) * df["temporal_w"]

    print(f"  Loaded {len(df)} crime records")
    print(f"  Temporal weight range: "
          f"{df['temporal_w'].min():.4f} (oldest) "
          f"to {df['temporal_w'].max():.4f} (newest)")
    print(f"  Age range: {df['age_days'].min()} to {df['age_days'].max()} days")

    return df, ref_date


# ── BUILD KDTree FOR FAST NODE SNAPPING ───────────────────────────────────────
def build_node_index(G: nx.MultiDiGraph):
    """Build a KD-tree from graph node lat/lon for fast nearest-node lookup."""
    try:
        from scipy.spatial import KDTree
        _kdtree = True
    except ImportError:
        _kdtree = False
        print("  WARNING: scipy not found — using brute-force node snapping (slow)")

    nodes = list(G.nodes(data=True))
    node_ids  = []
    node_lats = []
    node_lons = []

    for nid, ndata in nodes:
        lat = float(ndata.get("y", ndata.get("lat", 0)))
        lon = float(ndata.get("x", ndata.get("lon", 0)))
        if lat != 0 or lon != 0:
            node_ids.append(nid)
            node_lats.append(lat)
            node_lons.append(lon)

    coords = np.array(list(zip(node_lats, node_lons)))

    if _kdtree and len(coords) > 0:
        from scipy.spatial import KDTree
        tree = KDTree(coords)
        print(f"  KDTree built: {len(node_ids):,} nodes indexed")

        def snap(lat, lon):
            _, idx = tree.query([lat, lon], k=1)
            return node_ids[idx]
    else:
        lats_arr = np.array(node_lats)
        lons_arr = np.array(node_lons)

        def snap(lat, lon):
            dists = (lats_arr - lat) ** 2 + (lons_arr - lon) ** 2
            idx = np.argmin(dists)
            return node_ids[idx]

    return snap


# ── MAIN RECOMPUTATION ────────────────────────────────────────────────────────
def recompute_crime_influence(G: nx.MultiDiGraph,
                               crimes_df: pd.DataFrame,
                               snap_fn,
                               sigma: float) -> dict:
    """Recompute crime_influence for every edge using temporal + spatial decay."""
    print(f"\nRecomputing crime influence "
          f"(sigma={sigma}m, max_radius={MAX_RADIUS}m)...")

    # Reset all edges
    for u, v, k, data in G.edges(keys=True, data=True):
        data["crime_influence"] = 0.0

    # Aggregate effective severity per snapped node
    print(f"  Snapping {len(crimes_df)} crimes to nearest road nodes...")
    node_severity: dict = {}
    snap_failures = 0

    for _, row in crimes_df.iterrows():
        try:
            node = snap_fn(float(row["lat"]), float(row["lon"]))
            node_severity[node] = node_severity.get(node, 0.0) + float(row["eff_severity"])
        except Exception:
            snap_failures += 1

    if snap_failures:
        print(f"  WARNING: {snap_failures} crimes failed to snap (skipped)")

    print(f"  Crimes snapped to {len(node_severity):,} unique nodes")

    # For each crime node: Dijkstra within 2km, propagate influence
    print(f"  Running road-network Dijkstra for each crime hotspot...")
    t0 = time.time()
    processed = 0
    total_influence_added = 0.0

    for i, (source_node, eff_sev) in enumerate(node_severity.items()):
        if source_node not in G.nodes:
            continue

        # Road-network ego graph (2km radius by edge length)
        try:
            subgraph = nx.ego_graph(G, source_node,
                                    radius=MAX_RADIUS, distance="length")
        except Exception:
            continue

        # Shortest path distances from crime node (road network metres)
        try:
            lengths = nx.single_source_dijkstra_path_length(
                subgraph, source_node, weight="length"
            )
        except Exception:
            continue

        # Propagate to all reachable edges
        for nearby_node, road_dist in lengths.items():
            decay = spatial_decay(road_dist, sigma)
            if decay < 1e-6:
                continue
            influence = eff_sev * decay
            total_influence_added += influence

            for u, v, k, data in G.out_edges(nearby_node, keys=True, data=True):
                data["crime_influence"] += influence

        processed += 1
        if (processed % 50 == 0) or processed == len(node_severity):
            elapsed = time.time() - t0
            rate = processed / elapsed if elapsed > 0 else 0
            eta  = (len(node_severity) - processed) / rate if rate > 0 else 0
            print(f"  [{processed:4d}/{len(node_severity)}] "
                  f"Elapsed {elapsed:.0f}s | ETA {eta:.0f}s")

    stats = {
        "crimes_processed":   len(crimes_df),
        "unique_nodes":       len(node_severity),
        "snap_failures":      snap_failures,
        "total_influence":    round(total_influence_added, 2),
        "elapsed_s":          round(time.time() - t0, 1),
    }
    print(f"\n  Done in {stats['elapsed_s']:.1f}s | "
          f"Total influence injected: {stats['total_influence']:.2f}")
    return stats


# ── RE-NORMALISE R_CRIME AND SAFE_WEIGHT ──────────────────────────────────────
def renormalize_graph(G: nx.MultiDiGraph) -> dict:
    """
    Re-normalise crime influence -> r_crime -> safe_weight.
    Preserves all other risk factors (r_light, r_traffic, etc.) unchanged.
    Uses same log-normalisation as risk_engine.py.
    """
    print("\nRe-normalising r_crime and safe_weight...")

    # Find new max crime influence
    max_crime = max(
        (float(d.get("crime_influence", 0.0))
         for u, v, k, d in G.edges(keys=True, data=True)),
        default=1.0
    )
    max_crime = max(max_crime, 1e-9)
    print(f"  New max crime influence: {max_crime:.4f}")

    updated = 0
    for u, v, k, data in G.edges(keys=True, data=True):
        raw_crime = float(data.get("crime_influence", 0.0))

        # Log-normalise (same as risk_engine.py)
        r_crime = math.log1p(raw_crime) / math.log1p(max_crime)
        r_crime = max(0.0, min(1.0, r_crime))
        data["r_crime_normalized"] = r_crime

        # Retrieve unchanged factors
        r_light_night = float(data.get("r_light_night",
                              data.get("r_light", 0.5)))
        r_traffic    = float(data.get("r_traffic",  0.3))
        r_weather    = float(data.get("r_weather",  0.0))
        r_coverage   = float(data.get("r_coverage", 0.5))
        r_police     = float(data.get("r_police",   0.5))
        r_medical    = float(data.get("r_medical",
                             data.get("r_hospital", 0.5)))
        r_crowd_day  = float(data.get("r_crowd_day",   0.5))
        r_crowd_night= float(data.get("r_crowd_night", 0.8))

        length = float(data.get("length", 1.0))

        # Pedestrian profile weights (Table 2 / router.py WEIGHT_PROFILES)
        W = dict(crime=0.28, light=0.22, traffic=0.12, weather=0.04,
                 coverage=0.12, police=0.10, hospital=0.04, crowd=0.08)

        risk_day = (
            W["crime"]    * r_crime      +
            W["light"]    * 0.0          +   # r_light_day = 0 (daytime)
            W["traffic"]  * r_traffic    +
            W["weather"]  * r_weather    +
            W["coverage"] * r_coverage   +
            W["police"]   * r_police     +
            W["hospital"] * r_medical    +
            W["crowd"]    * r_crowd_day
        )
        risk_night = (
            W["crime"]    * r_crime      +
            W["light"]    * r_light_night +
            W["traffic"]  * r_traffic    +
            W["weather"]  * r_weather    +
            W["coverage"] * r_coverage   +
            W["police"]   * r_police     +
            W["hospital"] * r_medical    +
            W["crowd"]    * r_crowd_night
        )

        risk_day   = max(0.0, min(1.0, risk_day))
        risk_night = max(0.0, min(1.0, risk_night))

        data["risk_index_day"]    = risk_day
        data["risk_index_night"]  = risk_night
        data["safe_weight_day"]   = length * (1.0 + risk_day   * PENALTY_MULT)
        data["safe_weight_night"] = length * (1.0 + risk_night * PENALTY_MULT)

        # Recompute twilight (50% lighting penalty)
        w_day   = data["safe_weight_day"]
        w_night = data["safe_weight_night"]
        data["safe_weight_twilight"] = w_day + 0.5 * (w_night - w_day)

        updated += 1

    print(f"  Updated {updated:,} edges")
    return {"max_crime_influence": round(max_crime, 4), "edges_updated": updated}


# ── MAIN ──────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Apply temporal + spatial decay to crime influence"
    )
    parser.add_argument("--lambda", dest="lambda_t",
                        type=float, default=LAMBDA_DEFAULT,
                        help=f"Temporal decay per day (default: {LAMBDA_DEFAULT})")
    parser.add_argument("--sigma",  type=float, default=SIGMA_DEFAULT,
                        help=f"Spatial decay radius m (default: {SIGMA_DEFAULT})")
    parser.add_argument("--graph",  default=GRAPH_PATH)
    parser.add_argument("--crimes", default=CRIMES_PATH)
    parser.add_argument("--dry-run", action="store_true",
                        help="Compute but do not save updated graph")
    args = parser.parse_args()

    print("=" * 65)
    print("Temporal + Spatial Crime Decay -- CRISP v1.0")
    print(f"  lambda = {args.lambda_t}/day  "
          f"(half-life = {math.log(2)/args.lambda_t:.0f} days)")
    print(f"  sigma  = {args.sigma}m (road network Gaussian)")
    print(f"  decay  = spatial (road network Dijkstra) x temporal (exp(-lambda*age))")
    print("=" * 65)

    t_start = time.time()

    # 1. Load crimes with temporal weights
    crimes_df, ref_date = load_crimes(args.crimes, args.lambda_t)

    # 2. Load routing graph
    print(f"\nLoading routing graph from {args.graph}...")
    G = nx.read_graphml(args.graph, node_type=str)
    if not isinstance(G, nx.MultiDiGraph):
        G = nx.MultiDiGraph(G)
    print(f"  Graph: {G.number_of_nodes():,} nodes, {G.number_of_edges():,} edges")

    # 3. Build node snapper
    snap_fn = build_node_index(G)

    # 4. Recompute crime influence (temporal x spatial)
    influence_stats = recompute_crime_influence(
        G, crimes_df, snap_fn, sigma=args.sigma
    )

    # 5. Re-normalise r_crime and safe_weight
    norm_stats = renormalize_graph(G)

    # 6. Save results
    results = {
        "lambda_per_day":   args.lambda_t,
        "half_life_days":   round(math.log(2) / args.lambda_t, 1),
        "sigma_m":          args.sigma,
        "reference_date":   str(ref_date.date()),
        "decay_type":       "road_network_gaussian_x_exponential_temporal",
        **influence_stats,
        **norm_stats,
        "total_elapsed_s":  round(time.time() - t_start, 1),
    }

    os.makedirs("data", exist_ok=True)
    with open(RESULTS_PATH, "w") as f:
        json.dump(results, f, indent=2)
    print(f"\nResults summary saved: {RESULTS_PATH}")

    if args.dry_run:
        print("\n[DRY RUN] Graph NOT saved (--dry-run specified)")
    else:
        print(f"\nSaving updated graph to {args.graph}...")
        nx.write_graphml(G, args.graph)
        print(f"  Saved. Graph updated with temporal + spatial crime decay.")

    print("\n" + "=" * 65)
    print("SUMMARY")
    print("=" * 65)
    print(f"  Decay model   : exp(-{args.lambda_t}/day x age) x Gaussian(sigma={args.sigma}m)")
    print(f"  Half-life     : {round(math.log(2)/args.lambda_t, 1)} days")
    print(f"  Crimes loaded : {results['crimes_processed']}")
    print(f"  Unique nodes  : {results['unique_nodes']}")
    print(f"  Edges updated : {results['edges_updated']:,}")
    print(f"  Total time    : {results['total_elapsed_s']:.1f}s")
    print("=" * 65)
    print("\nNext steps:")
    print("  1. python src/evaluation.py  (re-run 600 queries with updated graph)")
    print("  2. python scripts/generate_figures.py  (regenerate paper figures)")

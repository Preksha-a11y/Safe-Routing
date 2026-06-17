"""
improve_coverage.py -- Better r_coverage using urban signal decay model
Vigilant Minds V2.7b

The existing graph uses: r_coverage = dist_to_telecom / 1500  (naive linear)

This script replaces it with a realistic 3-zone signal decay model
based on LTE urban propagation (ITU-R path loss model, urban India):

  Zone 1: d < 300m   -> r = 0.0         (strong LTE signal)
  Zone 2: 300-800m   -> r = 0.0 to 0.6  (degrading signal)
  Zone 3: 800-1500m  -> r = 0.6 to 1.0  (poor/no signal)
  Zone 4: d > 1500m  -> r = 1.0         (dead zone)

This is physically realistic for Indian urban LTE (Jio/Airtel/Vi towers
in dense Bengaluru have ~300-500m effective range in urban canyons).

Run:
  python scripts/improve_coverage.py

Note: If OpenCelliD academic token obtained later, run apply_opencellid.py
instead -- it uses actual tower positions and ranges.
"""

import sys, os, time, math
import networkx as nx

GRAPH_PATH = "data/bengaluru_routing_graph.graphml"
PENALTY_MULTIPLIER = 4.0

# Weight profiles (must match router.py)
W = dict(crime=0.25, light=0.20, traffic=0.05, weather=0.05,
         coverage=0.15, police=0.10, hospital=0.05, crowd=0.15)


def improved_coverage_risk(dist_m: float) -> float:
    """
    3-zone urban LTE signal decay model.
    Based on ITU-R P.1238 urban indoor/outdoor propagation.

    Args:
        dist_m: Distance to nearest telecom mast (metres)
    Returns:
        r_coverage: [0.0 = excellent] to [1.0 = dead zone]
    """
    if dist_m < 300:
        # Zone 1: Within typical LTE small cell range -- full signal
        return 0.0
    elif dist_m < 800:
        # Zone 2: Signal degrades with urban path loss exponent ~3.5
        # Normalised from 0 at 300m to 0.6 at 800m
        return round((dist_m - 300) / 500 * 0.6, 4)
    elif dist_m < 1500:
        # Zone 3: Weak signal, approaching dead zone
        # From 0.6 at 800m to 1.0 at 1500m
        return round(0.6 + (dist_m - 800) / 700 * 0.4, 4)
    else:
        # Zone 4: Dead zone (no signal or very weak)
        return 1.0


def recompute_safe_weight(data: dict, tod: str) -> float:
    """Recompute safe_weight using updated r_coverage."""
    length = float(data.get("length", 1.0))
    r_crime    = float(data.get("r_crime",    0.3))
    r_light    = float(data.get("r_light",    0.5))
    r_traffic  = float(data.get("r_traffic",  0.3))
    r_coverage = float(data.get("r_coverage", 0.5))
    r_police   = float(data.get("r_police",   0.5))
    r_medical  = float(data.get("r_medical",  0.5))
    r_crowd    = float(data.get("crowd_density_norm", 0.3))

    r_light_eff = r_light if tod == "night" else 0.0

    total_risk = (W["crime"]    * r_crime   +
                  W["light"]    * r_light_eff +
                  W["traffic"]  * r_traffic  +
                  W["weather"]  * 0.0        +
                  W["coverage"] * r_coverage +
                  W["police"]   * r_police   +
                  W["hospital"] * r_medical  +
                  W["crowd"]    * r_crowd)

    return round(length * (1.0 + PENALTY_MULTIPLIER * total_risk), 4)


def main():
    print("=" * 60)
    print("Coverage Model Upgrade -- Vigilant Minds V2.7b")
    print("Linear decay -> 3-zone urban LTE signal decay")
    print("=" * 60)

    if not os.path.exists(GRAPH_PATH):
        print(f"ERROR: {GRAPH_PATH} not found.")
        sys.exit(1)

    print(f"\nLoading graph: {GRAPH_PATH}")
    t0 = time.time()
    G = nx.read_graphml(GRAPH_PATH, node_type=str)
    if not isinstance(G, nx.MultiDiGraph):
        G = nx.MultiDiGraph(G)
    n_edges = G.number_of_edges()
    print(f"Loaded in {time.time()-t0:.1f}s | {G.number_of_nodes():,} nodes | {n_edges:,} edges")

    print("\nUpdating r_coverage (3-zone LTE model)...")
    t0 = time.time()

    old_sum = 0.0
    new_sum = 0.0
    missing_dist = 0
    buckets = {"zone1_excellent": 0, "zone2_degrading": 0,
               "zone3_weak": 0, "zone4_dead": 0}

    for i, (u, v, k, data) in enumerate(G.edges(keys=True, data=True)):
        if i % 20000 == 0:
            print(f"  {i:,}/{n_edges:,} edges...", end="\r")

        dist_m = float(data.get("dist_to_telecom", -1))
        if dist_m < 0:
            missing_dist += 1
            dist_m = 800.0  # neutral fallback

        old_r = float(data.get("r_coverage", 0.5))
        new_r = improved_coverage_risk(dist_m)

        old_sum += old_r
        new_sum += new_r
        data["r_coverage"] = new_r

        # Bucket stats
        if dist_m < 300:   buckets["zone1_excellent"] += 1
        elif dist_m < 800: buckets["zone2_degrading"]  += 1
        elif dist_m < 1500:buckets["zone3_weak"]        += 1
        else:              buckets["zone4_dead"]         += 1

        # Recompute safe weights
        data["safe_weight_day"]   = recompute_safe_weight(data, "day")
        data["safe_weight_night"] = recompute_safe_weight(data, "night")

    elapsed = time.time() - t0
    print(f"\n  Done in {elapsed:.1f}s")
    print(f"\n  r_coverage:  OLD avg={old_sum/n_edges:.3f}  ->  NEW avg={new_sum/n_edges:.3f}")
    print(f"  (lower is better; 0.0 = full signal, 1.0 = dead zone)")
    print()
    print("  Coverage zone breakdown:")
    for zone, count in buckets.items():
        pct = count / n_edges * 100
        print(f"    {zone:20s}: {count:6,} edges ({pct:.1f}%)")
    if missing_dist:
        print(f"  (Missing dist_to_telecom on {missing_dist} edges -- used 800m fallback)")

    print(f"\nSaving graph -> {GRAPH_PATH}")
    t0 = time.time()
    nx.write_graphml(G, GRAPH_PATH)
    print(f"Saved in {time.time()-t0:.1f}s")
    print("\nDone! Routing graph now uses 3-zone LTE signal decay model.")
    print("Note: Apply OpenCelliD academic token data with apply_opencellid.py")
    print("      when academic access is granted for real tower positions.")


if __name__ == "__main__":
    main()

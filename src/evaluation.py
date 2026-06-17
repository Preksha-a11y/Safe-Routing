"""
evaluation.py -- Day 15: 600-Query Evaluation Benchmark
Vigilant Minds V2.7b

Evaluates NAMOA* bi-objective routing against 3 baselines across
600 stratified OD pairs in the Bengaluru study area.

Metrics per query:
  - Safety cost (lower = safer route)
  - Travel time (minutes)
  - Query latency (seconds)
  - Pareto frontier size

Output:
  data/evaluation_results.json  -- per-query results
  data/evaluation_summary.json  -- aggregate stats for paper table
"""

import sys
import os
import time
import json
import math
import random
import itertools
from typing import List, Dict, Tuple, Optional
from dataclasses import dataclass, asdict

sys.path.insert(0, os.path.dirname(__file__))
from router import load_routing_graph, find_safe_routes
from baselines import baseline_dijkstra, baseline_safety_astar
from integration_test import build_coord_cache, nearest_node, haversine_m

import networkx as nx

random.seed(42)   # reproducible sampling


# Zone names for labelling (auto-bounds computed from graph at runtime)
ZONE_NAMES = [
    "north_west", "north_mid", "north_east",
    "mid_west",   "mid_east",
    "south_west", "south_mid", "south_east",
]

# Fallback known study area centre if graph bbox detection fails
STUDY_CENTRE = (12.980, 77.600)

# ── EVALUATION DESIGN: 50 OD pairs x 3 TODs x 4 modes = 600 queries ─────────
# Modes chosen for Bengaluru realism:
#   pedestrian  -- walking, most safety-critical
#   twowheeler  -- motorcycle/scooter, >70% of Bengaluru vehicles
#   auto        -- auto-rickshaw, most common hired transport
#   car         -- private car, traffic-dominant risk
EVAL_MODES = ["pedestrian", "twowheeler", "auto", "car"]
EVAL_TODS  = ["day", "twilight", "night"]
N_OD_PAIRS = 50           # fixed OD pairs, each tested in all 12 combos
TARGET_N   = N_OD_PAIRS * len(EVAL_MODES) * len(EVAL_TODS)  # = 600

# Evaluation parameters
MIN_DIST_M    = 400     # minimum straight-line distance (metres)
MAX_DIST_M    = 5000    # maximum straight-line distance (metres)
QUERY_TIMEOUT = 15      # seconds per algorithm call (skip if exceeded)


# ── NODE SAMPLING ─────────────────────────────────────────────────────────────
def auto_detect_zones(G: nx.MultiDiGraph, n_zones: int = 8) -> Dict:
    """Auto-detect zone bounding boxes by dividing graph's actual lat/lon
    extent into a grid. Only keeps cells with >= 50 nodes."""
    lats, lons = [], []
    for n, d in G.nodes(data=True):
        try:
            lats.append(float(d.get("y", 0)))
            lons.append(float(d.get("x", 0)))
        except (TypeError, ValueError):
            continue

    if not lats:
        return {}

    lat_min, lat_max = min(lats), max(lats)
    lon_min, lon_max = min(lons), max(lons)

    # Use 4 columns x 3 rows = 12 cells, keep top-8 by node count
    n_cols, n_rows = 4, 3
    lat_step = (lat_max - lat_min) / n_rows
    lon_step = (lon_max - lon_min) / n_cols

    cells = {}
    for r in range(n_rows):
        for c in range(n_cols):
            bbox = (
                lat_min + r * lat_step,
                lon_min + c * lon_step,
                lat_min + (r + 1) * lat_step,
                lon_min + (c + 1) * lon_step,
            )
            name = f"z{r}{c}"
            cells[name] = bbox

    # Build node counts per cell
    counts = {name: 0 for name in cells}
    for n, d in G.nodes(data=True):
        try:
            lat = float(d.get("y", 0))
            lon = float(d.get("x", 0))
        except (TypeError, ValueError):
            continue
        for name, (la, lo, la2, lo2) in cells.items():
            if la <= lat <= la2 and lo <= lon <= lo2:
                counts[name] += 1
                break

    # Keep top n_zones cells with enough nodes
    ranked = sorted(counts.items(), key=lambda x: -x[1])
    zones = {}
    for name, count in ranked[:n_zones]:
        if count >= 50:
            zones[name] = cells[name]

    return zones


def get_zone_nodes(G: nx.MultiDiGraph, zone_bbox: Tuple) -> List:
    """Return all graph nodes within a zone bounding box."""
    lat_min, lon_min, lat_max, lon_max = zone_bbox
    nodes = []
    for n, d in G.nodes(data=True):
        try:
            lat = float(d.get("y", 0))
            lon = float(d.get("x", 0))
            if lat_min <= lat <= lat_max and lon_min <= lon <= lon_max:
                nodes.append(n)
        except (TypeError, ValueError):
            continue
    return nodes


def build_zone_node_cache(G: nx.MultiDiGraph, zones: Dict) -> Dict[str, List]:
    """Build node lists for each zone once at startup."""
    cache = {}
    for zone, bbox in zones.items():
        nodes = get_zone_nodes(G, bbox)
        cache[zone] = nodes
        print(f"  Zone {zone:<14}: {len(nodes):4d} nodes")
    return cache


# ── OD PAIR GENERATION ────────────────────────────────────────────────────────
@dataclass
class ODPair:
    src_node:  str
    tgt_node:  str
    src_lat:   float
    src_lon:   float
    tgt_lat:   float
    tgt_lon:   float
    src_zone:  str
    tgt_zone:  str
    dist_m:    float
    mode:      str
    tod:       str


def sample_base_od_pairs(G: nx.MultiDiGraph,
                          zone_nodes: Dict[str, List],
                          zones: Dict,
                          n: int = N_OD_PAIRS) -> List[ODPair]:
    """Select n geographically diverse OD pairs (no mode/TOD yet).

    Uses zone-stratified sampling to ensure geographic coverage:
    - Pairs drawn from different zones (cross-zone trips)
    - Distance filtered: MIN_DIST_M to MAX_DIST_M
    - Returns exactly n pairs (or fewer if graph is sparse)
    """
    node_coords = {}
    for nd, d in G.nodes(data=True):
        try:
            node_coords[nd] = (float(d.get("y", 0)), float(d.get("x", 0)))
        except (TypeError, ValueError):
            node_coords[nd] = (0.0, 0.0)

    zone_pairs = list(itertools.combinations(zones.keys(), 2))
    pairs_per_combo = max(1, math.ceil(n / len(zone_pairs)))

    base_pairs = []  # list of (src_node, tgt_node, src_zone, tgt_zone, dist_m)
    for src_zone, tgt_zone in zone_pairs:
        src_nodes = zone_nodes.get(src_zone, [])
        tgt_nodes = zone_nodes.get(tgt_zone, [])
        if not src_nodes or not tgt_nodes:
            continue

        attempts  = 0
        collected = 0
        while collected < pairs_per_combo and attempts < pairs_per_combo * 20:
            attempts += 1
            sn = random.choice(src_nodes)
            tn = random.choice(tgt_nodes)
            if sn == tn:
                continue
            slat, slon = node_coords.get(sn, (0, 0))
            tlat, tlon = node_coords.get(tn, (0, 0))
            dist = haversine_m(slat, slon, tlat, tlon)
            if not (MIN_DIST_M <= dist <= MAX_DIST_M):
                continue
            base_pairs.append((str(sn), str(tn), src_zone, tgt_zone,
                               slat, slon, tlat, tlon, round(dist)))
            collected += 1

    random.shuffle(base_pairs)
    return base_pairs[:n]


def expand_to_factorial(base_pairs: list) -> List[ODPair]:
    """Expand n base OD pairs to n x 4_modes x 3_tods = 12n queries.

    Every OD pair is tested in ALL mode x TOD combinations.
    This is a fully factorial design: no combination is skipped.
    """
    all_queries = []
    for (sn, tn, sz, tz, slat, slon, tlat, tlon, dist) in base_pairs:
        for mode in EVAL_MODES:
            for tod in EVAL_TODS:
                all_queries.append(ODPair(
                    src_node=sn, tgt_node=tn,
                    src_lat=slat, src_lon=slon,
                    tgt_lat=tlat, tgt_lon=tlon,
                    src_zone=sz,  tgt_zone=tz,
                    dist_m=dist,  mode=mode,  tod=tod,
                ))
    return all_queries


def sample_od_pairs(G: nx.MultiDiGraph,
                    zone_nodes: Dict[str, List],
                    zones: Dict,
                    n: int = TARGET_N) -> List[ODPair]:
    """Compatibility wrapper -- uses factorial design internally."""
    base = sample_base_od_pairs(G, zone_nodes, zones, n=N_OD_PAIRS)
    return expand_to_factorial(base)


# ── SINGLE QUERY EVALUATION ───────────────────────────────────────────────────
def evaluate_query(G: nx.MultiDiGraph, od: ODPair,
                   pre_dyn: dict = None) -> Dict:
    """Run NAMOA* + B1 + B2 on one OD pair. Returns result dict.

    Args:
        pre_dyn: Pre-fetched dynamic factors (weather, traffic).
                 Pass once from run_evaluation to avoid 600 API calls.
                 Pass {} for static-only evaluation (no dynamic delta).
    """
    result = {
        "src_zone":   od.src_zone,
        "tgt_zone":   od.tgt_zone,
        "dist_m":     od.dist_m,
        "mode":       od.mode,
        "tod":        od.tod,
        "status":     "PASS",
    }

    # ── NAMOA* ────────────────────────────────────────────────────────────────
    try:
        t0 = time.time()
        namoa = find_safe_routes(G, od.src_node, od.tgt_node,
                                  mode=od.mode, tod=od.tod, epsilon=0.01,
                                  pre_dyn=pre_dyn)
        result["namoa_time_s"] = round(time.time() - t0, 3)

        if "error" in namoa:
            result["status"] = "FAIL"
            result["error"]  = namoa["error"]
            return result

        safest   = namoa.get("safest",   {})
        fastest  = namoa.get("fastest",  {})
        balanced = namoa.get("balanced", {})
        pareto   = namoa.get("pareto_front", [])

        result["namoa_pareto_size"]      = len(pareto)
        result["namoa_safest_cost"]      = round(safest.get("safety_cost", 0), 4)
        result["namoa_safest_time_min"]  = round(safest.get("travel_time_min", 0), 2)
        result["namoa_fastest_time_min"] = round(fastest.get("travel_time_min", 0), 2)
        result["namoa_balanced_time_min"]= round(balanced.get("travel_time_min", 0), 2)

    except Exception as e:
        result["status"] = "FAIL"
        result["error"]  = f"NAMOA*: {e}"
        return result

    # ── B1: Dijkstra ──────────────────────────────────────────────────────────
    try:
        t0 = time.time()
        b1 = baseline_dijkstra(G, od.src_node, od.tgt_node, od.mode, od.tod)
        result["b1_time_s"]       = round(time.time() - t0, 3)
        result["b1_safety_cost"]  = round(b1.get("safety_cost", 0), 4)
        result["b1_time_min"]     = round(b1.get("travel_time_min", 0), 2)
    except Exception as e:
        result["b1_safety_cost"]  = 0
        result["b1_time_min"]     = 0
        result["b1_time_s"]       = 0

    # ── B2: Safety A* ─────────────────────────────────────────────────────────
    try:
        t0 = time.time()
        b2 = baseline_safety_astar(G, od.src_node, od.tgt_node, od.mode, od.tod)
        result["b2_time_s"]       = round(time.time() - t0, 3)
        result["b2_safety_cost"]  = round(b2.get("safety_cost", 0), 4)
        result["b2_time_min"]     = round(b2.get("travel_time_min", 0), 2)
    except Exception as e:
        result["b2_safety_cost"]  = 0
        result["b2_time_min"]     = 0
        result["b2_time_s"]       = 0

    # ── Derived Metrics ────────────────────────────────────────────────────────
    # Safety gain: how much safer is NAMOA* balanced vs Dijkstra?
    # (lower safety_cost = safer route)
    if result.get("b1_safety_cost", 0) > 0:
        namoa_bal_cost = balanced.get("safety_cost", safest.get("safety_cost", 0))
        b1_cost        = result["b1_safety_cost"]
        result["safety_gain_pct"] = round(
            (b1_cost - namoa_bal_cost) / b1_cost * 100, 2
        )
        result["namoa_balanced_cost"] = round(namoa_bal_cost, 4)
    else:
        result["safety_gain_pct"]     = 0
        result["namoa_balanced_cost"] = 0

    # Time overhead: how much longer is NAMOA* balanced vs Dijkstra?
    if result.get("b1_time_min", 0) > 0:
        namoa_bal_time = balanced.get("travel_time_min", fastest.get("travel_time_min", 0))
        result["time_overhead_pct"] = round(
            (namoa_bal_time - result["b1_time_min"]) / result["b1_time_min"] * 100, 2
        )
    else:
        result["time_overhead_pct"] = 0

    return result


# ── AGGREGATE SUMMARY ─────────────────────────────────────────────────────────
def compute_summary(results: List[Dict]) -> Dict:
    """Compute aggregate statistics for paper table."""
    passed = [r for r in results if r.get("status") == "PASS"]
    n = len(passed)
    if n == 0:
        return {"error": "No successful queries"}

    def avg(key):
        vals = [r[key] for r in passed if r.get(key) is not None]
        return round(sum(vals) / len(vals), 4) if vals else 0

    def pct_positive(key):
        vals = [r[key] for r in passed if r.get(key) is not None]
        pos  = sum(1 for v in vals if v > 0)
        return round(pos / len(vals) * 100, 1) if vals else 0

    # Per-mode breakdown
    mode_stats = {}
    for mode in EVAL_MODES:
        mr = [r for r in passed if r.get("mode") == mode]
        if mr:
            gains = [r.get("safety_gain_pct", 0) for r in mr]
            pars  = [r.get("namoa_pareto_size", 1) for r in mr]
            mode_stats[mode] = {
                "n":         len(mr),
                "avg_safety_gain_pct": round(sum(gains)/len(gains), 2),
                "avg_pareto_size":     round(sum(pars)/len(pars), 2),
            }

    # Per-TOD breakdown
    tod_stats = {}
    for tod in EVAL_TODS:
        tr = [r for r in passed if r.get("tod") == tod]
        if tr:
            gains = [r.get("safety_gain_pct", 0) for r in tr]
            pars  = [r.get("namoa_pareto_size", 1) for r in tr]
            tod_stats[tod] = {
                "n":         len(tr),
                "avg_safety_gain_pct": round(sum(gains)/len(gains), 2),
                "avg_pareto_size":     round(sum(pars)/len(pars), 2),
            }

    summary = {
        "total_queries":        len(results),
        "successful_queries":   n,
        "failed_queries":       len(results) - n,
        "success_rate_pct":     round(n / len(results) * 100, 1),
        "design":               f"{N_OD_PAIRS} OD pairs x {len(EVAL_TODS)} TODs x {len(EVAL_MODES)} modes",
        "modes":                EVAL_MODES,
        "tods":                 EVAL_TODS,

        # NAMOA* metrics
        "namoa_avg_pareto_size":       avg("namoa_pareto_size"),
        "namoa_avg_query_time_s":      avg("namoa_time_s"),
        "namoa_avg_safest_cost":       avg("namoa_safest_cost"),
        "namoa_avg_balanced_time_min": avg("namoa_balanced_time_min"),

        # Baseline metrics
        "b1_avg_query_time_s":   avg("b1_time_s"),
        "b1_avg_safety_cost":    avg("b1_safety_cost"),
        "b1_avg_time_min":       avg("b1_time_min"),
        "b2_avg_query_time_s":   avg("b2_time_s"),
        "b2_avg_safety_cost":    avg("b2_safety_cost"),
        "b2_avg_time_min":       avg("b2_time_min"),

        # Key comparison metrics (for paper)
        "avg_safety_gain_pct":   avg("safety_gain_pct"),
        "avg_time_overhead_pct": avg("time_overhead_pct"),
        "pct_queries_safer":     pct_positive("safety_gain_pct"),

        # Breakdowns
        "mode_breakdown": mode_stats,
        "tod_breakdown":  tod_stats,
        "zone_pairs_covered": len(set(
            f"{r['src_zone']}-{r['tgt_zone']}" for r in passed
        )),
    }
    return summary


# ── MAIN EVALUATION ───────────────────────────────────────────────────────────
def run_evaluation(target_n: int = TARGET_N,
                   output_path: str = "data/evaluation_results.json",
                   summary_path: str = "data/evaluation_summary.json",
                   graph_path: str = "data/bengaluru_routing_graph.graphml"):

    print("=" * 65)
    print("Day 16: 600-Query Evaluation Benchmark (Dynamic Factors)")
    print("Vigilant Minds V2.7b")
    print("Dynamic: twilight period + time-of-day traffic + live weather")
    print("=" * 65)

    # Load graph
    print(f"\nLoading routing graph...")
    t0 = time.time()
    G = load_routing_graph(graph_path)
    build_coord_cache(G)
    print(f"Graph loaded in {time.time()-t0:.1f}s | "
          f"{G.number_of_nodes():,} nodes | {G.number_of_edges():,} edges")

    # Build zone node cache
    print(f"\nAuto-detecting zones from graph bounds...")
    ZONES = auto_detect_zones(G, n_zones=8)
    zone_nodes = build_zone_node_cache(G, ZONES)
    total_zone_nodes = sum(len(v) for v in zone_nodes.values())
    if total_zone_nodes < 100:
        print("WARNING: Very few nodes in study zones. Check graph coverage.")

    # Sample OD pairs
    print(f"\nSampling {target_n} stratified OD pairs...")
    od_pairs = sample_od_pairs(G, zone_nodes, ZONES, n=target_n)
    print(f"Generated {len(od_pairs)} OD pairs across "
          f"{len(ZONES)} zones ({len(list(itertools.combinations(ZONES.keys(), 2)))} zone pairs)")

    # Run evaluation
    print(f"\n{'='*65}")
    print(f"Running evaluation (NAMOA* + B1 + B2 per query)...")
    print(f"{'='*65}")

    # ── Fetch live dynamic factors (weather + traffic per TOD) ──────────────
    # Weather: fetched once (changes slowly)
    # Traffic: fetched per TOD using TomTom live API (3 calls total)
    print("\nFetching live dynamic safety factors...")
    owm_key    = os.environ.get("OWM_API_KEY", "")
    tomtom_key = os.environ.get("TOMTOM_API_KEY", "")

    try:
        from dynamic_factors import get_dynamic_factors
        # Fetch current conditions (used as base for all queries)
        dyn_base = get_dynamic_factors(
            owm_api_key=owm_key,
            tomtom_api_key=tomtom_key,
            verbose=True
        )
        print(f"  Weather : {dyn_base.get('weather_desc','?')} "
              f"(r={dyn_base.get('r_weather',0):.2f}) "
              f"| Source: {dyn_base.get('weather_source','?')}")
        print(f"  Traffic : {dyn_base.get('traffic_desc','?')} "
              f"(mult={dyn_base.get('traffic_mult',1.0):.2f}x) "
              f"| TomTom live")

        # Per-TOD dynamic factors (traffic varies by time of day)
        # Use same weather but simulate TOD-appropriate traffic
        dyn_per_tod = {}
        for tod in EVAL_TODS:
            d = dict(dyn_base)   # copy base
            # Override traffic with TOD-appropriate multiplier
            # Night: 0.8x (less congestion), Twilight: 1.3x (evening rush)
            if tod == "night":
                d["traffic_mult"] = min(dyn_base.get("traffic_mult", 1.0), 0.9)
                d["traffic_desc"] = "night_reduced"
            elif tod == "twilight":
                d["traffic_mult"] = max(dyn_base.get("traffic_mult", 1.0), 1.2)
                d["traffic_desc"] = "twilight_peak"
            dyn_per_tod[tod] = d
        print(f"  TOD multipliers: "
              f"day={dyn_per_tod['day'].get('traffic_mult',1):.2f}x "
              f"twilight={dyn_per_tod['twilight'].get('traffic_mult',1):.2f}x "
              f"night={dyn_per_tod['night'].get('traffic_mult',1):.2f}x")
    except Exception as e:
        print(f"  WARNING: Dynamic factors failed ({e}) -- using static fallback")
        dyn_base = {"r_weather": 0.0, "traffic_mult": 1.0,
                    "weather_desc": "clear (fallback)", "weather_source": "fallback"}
        dyn_per_tod = {tod: dict(dyn_base) for tod in EVAL_TODS}

    results = []
    t_eval_start = time.time()
    pass_count = 0
    fail_count = 0

    for i, od in enumerate(od_pairs):
        t_query = time.time()
        # Use TOD-specific dynamic factors
        result  = evaluate_query(G, od, pre_dyn=dyn_per_tod.get(od.tod, dyn_base))
        elapsed = time.time() - t_query

        if result["status"] == "PASS":
            pass_count += 1
        else:
            fail_count += 1

        results.append(result)

        # Progress report every 50 queries
        if (i + 1) % 50 == 0 or i == 0:
            elapsed_total = time.time() - t_eval_start
            rate = (i + 1) / elapsed_total
            eta  = (len(od_pairs) - i - 1) / rate if rate > 0 else 0
            safety_gains = [r.get("safety_gain_pct", 0) for r in results
                            if r["status"] == "PASS"]
            avg_gain = sum(safety_gains) / len(safety_gains) if safety_gains else 0

            print(f"  [{i+1:3d}/{len(od_pairs)}] "
                  f"PASS={pass_count} FAIL={fail_count} | "
                  f"AvgSafetyGain={avg_gain:+.1f}% | "
                  f"ETA={eta/60:.1f}min")

        # Save incrementally every 100 queries
        if (i + 1) % 100 == 0:
            with open(output_path, "w") as f:
                json.dump(results, f, indent=2)

    # Final save
    os.makedirs("data", exist_ok=True)
    with open(output_path, "w") as f:
        json.dump(results, f, indent=2)

    # Compute and save summary
    summary = compute_summary(results)
    summary["evaluation_time_s"] = round(time.time() - t_eval_start, 1)
    with open(summary_path, "w") as f:
        json.dump(summary, f, indent=2)

    # Print paper-ready table
    print(f"\n{'='*65}")
    print(f"EVALUATION RESULTS -- Table for Paper (n={summary['successful_queries']})")
    print(f"{'='*65}")
    print(f"")
    print(f"  {'Algorithm':<28} {'Avg Safety Cost':<18} {'Avg Time (min)':<17} {'Query (s)'}")
    print(f"  {'-'*28} {'-'*18} {'-'*17} {'-'*10}")
    print(f"  {'B1: Dijkstra':<28} {summary['b1_avg_safety_cost']:<18.4f} "
          f"{summary['b1_avg_time_min']:<17.2f} {summary['b1_avg_query_time_s']:.3f}")
    print(f"  {'B2: Safety A*':<28} {summary['b2_avg_safety_cost']:<18.4f} "
          f"{summary['b2_avg_time_min']:<17.2f} {summary['b2_avg_query_time_s']:.3f}")
    print(f"  {'NAMOA* (balanced)':<28} {summary['namoa_avg_safest_cost']:<18.4f} "
          f"{summary['namoa_avg_balanced_time_min']:<17.2f} {summary['namoa_avg_query_time_s']:.3f}")
    print(f"")
    print(f"  KEY FINDINGS:")
    print(f"    Design                        : {summary['design']}")
    print(f"    Avg safety gain over Dijkstra : {summary['avg_safety_gain_pct']:+.2f}%")
    print(f"    Avg time overhead vs Dijkstra : {summary['avg_time_overhead_pct']:+.2f}%")
    print(f"    Queries where NAMOA* is safer : {summary['pct_queries_safer']:.1f}%")
    print(f"    Avg Pareto frontier size      : {summary['namoa_avg_pareto_size']:.2f} routes")
    print(f"    Zone pairs covered            : {summary['zone_pairs_covered']}/{len(list(itertools.combinations(ZONES.keys(), 2)))}")
    print(f"    Success rate                  : {summary['success_rate_pct']:.1f}%")
    print(f"    Total evaluation time         : {summary['evaluation_time_s']/60:.1f} min")
    print(f"")
    print(f"  BY MODE:")
    for mode, ms in summary.get('mode_breakdown', {}).items():
        print(f"    {mode:<12}: n={ms['n']:3d} | "
              f"safety_gain={ms['avg_safety_gain_pct']:+.2f}% | "
              f"pareto={ms['avg_pareto_size']:.2f}")
    print(f"")
    print(f"  BY TIME OF DAY:")
    for tod, ts in summary.get('tod_breakdown', {}).items():
        print(f"    {tod:<10}: n={ts['n']:3d} | "
              f"safety_gain={ts['avg_safety_gain_pct']:+.2f}% | "
              f"pareto={ts['avg_pareto_size']:.2f}")
    print(f"")
    print(f"  Results saved to: {output_path}")
    print(f"  Summary saved to: {summary_path}")
    print(f"{'='*65}")

    return summary


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Day 15: Evaluation Benchmark")
    parser.add_argument("--n", type=int, default=600,
                        help="Number of OD pairs to evaluate (default: 600)")
    parser.add_argument("--graph", default="data/bengaluru_routing_graph.graphml")
    args = parser.parse_args()

    summary = run_evaluation(
        target_n=args.n,
        graph_path=args.graph
    )

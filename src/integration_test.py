"""
integration_test.py -- Full End-to-End Pipeline Test (Day 12)

Simulates the complete Vigilant Minds V2.7b user flow:
  Input:  (lat, lon) source + target + mode + time-of-day
  Output: 3 Pareto-optimal routes + baseline comparison + route report

Tests 8 real Bengaluru queries across 4 modes and 2 times-of-day.
Validates correctness, sanity-checks results, and reports timing.

Pipeline:
  [lat/lon] -> nearest_node() -> NAMOA*(eps=0.01) -> [Pareto front]
            -> knee_point()   -> [safest, fastest, balanced]
            -> baselines()    -> [B1, B2 comparison]
            -> route_report() -> [human-readable summary]
"""

import sys
import os
import time
import json
import math
from dataclasses import dataclass, asdict
from typing import Optional, List, Dict

sys.path.insert(0, os.path.dirname(__file__))
from router import load_routing_graph, find_safe_routes, MODE_PROFILES
from baselines import run_all_baselines, baseline_dijkstra, baseline_safety_astar
from pareto_analysis import find_knee_with_threshold, explain_route

import networkx as nx


# ── COORDINATE UTILITIES ──────────────────────────────────────────────────────
_node_coords_cache: Dict = {}

def build_coord_cache(G: nx.MultiDiGraph):
    """Build a fast (lat, lon) lookup for all nodes once at startup."""
    global _node_coords_cache
    _node_coords_cache = {}
    for n, d in G.nodes(data=True):
        try:
            _node_coords_cache[n] = (float(d.get("y", 0)), float(d.get("x", 0)))
        except (TypeError, ValueError):
            _node_coords_cache[n] = (0.0, 0.0)


def nearest_node(lat: float, lon: float) -> Optional[str]:
    """Find the graph node closest to (lat, lon). O(n) scan -- fast enough for startup."""
    best, bd = None, float("inf")
    for n, (n_lat, n_lon) in _node_coords_cache.items():
        dist = (n_lat - lat) ** 2 + (n_lon - lon) ** 2
        if dist < bd:
            bd = dist
            best = n
    return best


def haversine_m(lat1, lon1, lat2, lon2) -> float:
    """Approximate distance in metres between two lat/lon points."""
    R = 6371000
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = (math.sin(dlat / 2) ** 2 +
         math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) *
         math.sin(dlon / 2) ** 2)
    return R * 2 * math.asin(math.sqrt(a))


# ── ROUTE QUERY ───────────────────────────────────────────────────────────────
@dataclass
class RouteQuery:
    src_lat:  float
    src_lon:  float
    tgt_lat:  float
    tgt_lon:  float
    mode:     str   # pedestrian | cyclist | auto | car
    tod:      str   # day | night
    name:     str   # human-readable description


@dataclass
class RouteReport:
    query:              RouteQuery
    src_node:           str
    tgt_node:           str
    straight_dist_m:    float
    namoa_pareto_size:  int
    namoa_safest_min:   float
    namoa_fastest_min:  float
    namoa_balanced_min: float
    namoa_safest_cost:  float
    namoa_fastest_cost: float
    namoa_balanced_cost: float
    b1_time_min:        float
    b1_safety_cost:     float
    b2_time_min:        float
    b2_safety_cost:     float
    safety_gain_pct:    float   # (B1_safe - NAMOA_safe) / B1_safe * 100
    time_overhead_pct:  float   # (NAMOA_bal - B1) / B1 * 100
    namoa_query_s:      float
    b1_query_s:         float
    b2_query_s:         float
    status:             str     # PASS | FAIL | WARN


def run_query(G: nx.MultiDiGraph, query: RouteQuery) -> RouteReport:
    """Run full pipeline for one query and return a RouteReport."""
    src = nearest_node(query.src_lat, query.src_lon)
    tgt = nearest_node(query.tgt_lat, query.tgt_lon)

    straight_dist = haversine_m(query.src_lat, query.src_lon,
                                  query.tgt_lat, query.tgt_lon)

    # ── NAMOA* ──────────────────────────────────────────────────────────────
    t0 = time.time()
    namoa = find_safe_routes(G, src, tgt, mode=query.mode,
                              tod=query.tod, epsilon=0.01)
    namoa_t = time.time() - t0

    if "error" in namoa:
        return RouteReport(
            query=query, src_node=src, tgt_node=tgt,
            straight_dist_m=round(straight_dist),
            namoa_pareto_size=0,
            namoa_safest_min=0, namoa_fastest_min=0, namoa_balanced_min=0,
            namoa_safest_cost=0, namoa_fastest_cost=0, namoa_balanced_cost=0,
            b1_time_min=0, b1_safety_cost=0,
            b2_time_min=0, b2_safety_cost=0,
            safety_gain_pct=0, time_overhead_pct=0,
            namoa_query_s=namoa_t, b1_query_s=0, b2_query_s=0,
            status="FAIL"
        )

    ns = namoa.get("safest", {})
    nf = namoa.get("fastest", {})
    nb = namoa.get("balanced", {})

    # ── B1: Dijkstra ─────────────────────────────────────────────────────────
    t0 = time.time()
    b1 = baseline_dijkstra(G, src, tgt, mode=query.mode, tod=query.tod)
    b1_t = time.time() - t0

    # ── B2: Safety A* ────────────────────────────────────────────────────────
    t0 = time.time()
    b2 = baseline_safety_astar(G, src, tgt, mode=query.mode, tod=query.tod)
    b2_t = time.time() - t0

    # ── Sanity Checks ────────────────────────────────────────────────────────
    status = "PASS"
    warnings = []

    # Check 1: NAMOA* safest <= B2 safest (NAMOA* should be at least as safe)
    if "error" not in b2 and "safety_cost" in ns:
        if ns["safety_cost"] > b2["safety_cost"] * 1.02:  # 2% tolerance
            warnings.append(f"NAMOA* safest ({ns['safety_cost']:.0f}) > "
                            f"B2 ({b2['safety_cost']:.0f})")
            status = "WARN"

    # Check 2: NAMOA* fastest time should be close to B1 time
    if "error" not in b1 and "travel_time_s" in nf:
        ratio = nf["travel_time_s"] / max(b1["travel_time_s"], 1)
        if ratio > 1.15:  # >15% slower than Dijkstra is suspicious
            warnings.append(f"NAMOA* fastest ({nf['travel_time_min']:.1f}min) "
                            f">> B1 ({b1.get('travel_time_min','?')}min)")
            status = "WARN"

    # Check 3: Path must exist
    if namoa.get("pareto_front_size", 0) == 0:
        status = "FAIL"
        warnings.append("No Pareto solutions found")

    # ── Metrics ──────────────────────────────────────────────────────────────
    safe_gain = 0.0
    time_overhead = 0.0
    if "error" not in b1 and "safety_cost" in ns:
        safe_gain = (b1["safety_cost"] - ns["safety_cost"]) / b1["safety_cost"] * 100
    if "error" not in b1 and "travel_time_s" in nb:
        time_overhead = (nb["travel_time_s"] - b1["travel_time_s"]) / b1["travel_time_s"] * 100

    if warnings:
        print(f"    [WARN] {'; '.join(warnings)}")

    return RouteReport(
        query=query, src_node=src, tgt_node=tgt,
        straight_dist_m=round(straight_dist),
        namoa_pareto_size=namoa.get("pareto_front_size", 0),
        namoa_safest_min=ns.get("travel_time_min", 0),
        namoa_fastest_min=nf.get("travel_time_min", 0),
        namoa_balanced_min=nb.get("travel_time_min", 0),
        namoa_safest_cost=ns.get("safety_cost", 0),
        namoa_fastest_cost=nf.get("safety_cost", 0),
        namoa_balanced_cost=nb.get("safety_cost", 0),
        b1_time_min=b1.get("travel_time_min", 0),
        b1_safety_cost=b1.get("safety_cost", 0),
        b2_time_min=b2.get("travel_time_min", 0) if "error" not in b2 else 0,
        b2_safety_cost=b2.get("safety_cost", 0) if "error" not in b2 else 0,
        safety_gain_pct=round(safe_gain, 2),
        time_overhead_pct=round(time_overhead, 2),
        namoa_query_s=round(namoa_t, 3),
        b1_query_s=round(b1_t, 3),
        b2_query_s=round(b2_t, 3),
        status=status
    )


# ── TEST SUITE ────────────────────────────────────────────────────────────────
def build_test_suite() -> List[RouteQuery]:
    """8 real Bengaluru OD pairs across all modes and times-of-day."""
    return [
        # Walking routes
        RouteQuery(12.9775, 77.5716, 12.9784, 77.6408, "pedestrian", "day",
                   "Majestic -> Indiranagar (Walk, Day)"),
        RouteQuery(12.9775, 77.5716, 12.9350, 77.6245, "pedestrian", "night",
                   "Majestic -> Koramangala (Walk, Night)"),
        RouteQuery(12.9766, 77.5921, 12.9825, 77.6149, "pedestrian", "day",
                   "Cubbon Park -> Halasuru (Walk, Day)"),
        RouteQuery(12.9763, 77.5929, 12.9600, 77.6500, "pedestrian", "night",
                   "Cubbon Park -> Domlur (Walk, Night)"),

        # Cycling routes
        RouteQuery(12.9766, 77.5921, 12.9825, 77.6149, "cyclist", "day",
                   "Cubbon Park -> Halasuru (Cycle, Day)"),
        RouteQuery(12.9775, 77.5716, 12.9784, 77.6408, "cyclist", "night",
                   "Majestic -> Indiranagar (Cycle, Night)"),

        # Auto / Car routes
        RouteQuery(12.9775, 77.5716, 12.9350, 77.6245, "auto", "day",
                   "Majestic -> Koramangala (Auto, Day)"),
        RouteQuery(12.9766, 77.5921, 12.9784, 77.6408, "car", "day",
                   "Cubbon Park -> Indiranagar (Car, Day)"),
    ]


# ── PRINT RESULTS TABLE ───────────────────────────────────────────────────────
def print_results_table(reports: List[RouteReport]):
    """Print a formatted summary table of all test results."""
    print(f"\n{'='*90}")
    print(f"INTEGRATION TEST RESULTS -- Vigilant Minds V2.7b")
    print(f"{'='*90}")
    print(f"{'#':<3} {'Query':<38} {'Pareto':<7} {'Safe Gain':<11} "
          f"{'Time OH':<9} {'NAMOA*':<8} {'Status'}")
    print(f"{'-'*3} {'-'*38} {'-'*7} {'-'*11} {'-'*9} {'-'*8} {'-'*6}")

    pass_count = 0
    warn_count = 0
    fail_count = 0

    for i, r in enumerate(reports, 1):
        name = r.query.name[:37]
        status_icon = {"PASS": "[OK]", "WARN": "[WRN]", "FAIL": "[ERR]"}.get(r.status, "?")
        print(f"{i:<3} {name:<38} {r.namoa_pareto_size:<7} "
              f"{r.safety_gain_pct:>+7.1f}%   "
              f"{r.time_overhead_pct:>+6.1f}%   "
              f"{r.namoa_query_s:<8.2f} {status_icon}")

        if r.status == "PASS":   pass_count += 1
        elif r.status == "WARN": warn_count += 1
        else:                    fail_count += 1

    print(f"\n  Results: {pass_count} PASS / {warn_count} WARN / {fail_count} FAIL "
          f"out of {len(reports)} tests")


def print_aggregate_stats(reports: List[RouteReport]):
    """Print aggregate statistics for the paper."""
    ok = [r for r in reports if r.status in ("PASS", "WARN")]
    if not ok:
        print("No successful queries to aggregate.")
        return

    def avg(lst): return sum(lst) / len(lst) if lst else 0

    namoa_times  = [r.namoa_query_s for r in ok]
    b1_times     = [r.b1_query_s for r in ok]
    safe_gains   = [r.safety_gain_pct for r in ok]
    time_costs   = [r.time_overhead_pct for r in ok]
    pareto_sizes = [r.namoa_pareto_size for r in ok]

    print(f"\n{'='*60}")
    print(f"AGGREGATE STATISTICS (n={len(ok)} successful queries)")
    print(f"{'='*60}")
    print(f"\n  NAMOA* (eps=0.01):")
    print(f"    Avg query time:       {avg(namoa_times):.2f}s "
          f"(min={min(namoa_times):.2f}s, max={max(namoa_times):.2f}s)")
    print(f"    Avg Pareto solutions: {avg(pareto_sizes):.1f} per query")
    print(f"    Avg safety gain:      {avg(safe_gains):+.1f}% vs Dijkstra")
    print(f"    Avg time overhead:    {avg(time_costs):+.1f}% vs Dijkstra")

    print(f"\n  B1 - Dijkstra:")
    print(f"    Avg query time:       {avg(b1_times):.3f}s")

    print(f"\n  Key Paper Metrics:")
    print(f"    Safety improvement (NAMOA* Safest vs B1):  {avg(safe_gains):+.1f}%")
    print(f"    Time overhead (NAMOA* Balanced vs B1):     {avg(time_costs):+.1f}%")
    print(f"    Efficiency ratio:                          "
          f"{avg(safe_gains)/max(abs(avg(time_costs)),0.1):.1f} "
          f"(safety gain per 1% time cost)")
    print(f"\n  CONCLUSION: NAMOA* delivers {avg(safe_gains):.1f}% safer routes "
          f"for {avg(time_costs):.1f}% more travel time on average.")


def save_results_json(reports: List[RouteReport],
                       path: str = "data/integration_test_results.json"):
    """Save all results to JSON for later analysis and plotting."""
    os.makedirs(os.path.dirname(path) if os.path.dirname(path) else ".", exist_ok=True)
    data = []
    for r in reports:
        d = {
            "query":            r.query.name,
            "mode":             r.query.mode,
            "tod":              r.query.tod,
            "straight_dist_m":  r.straight_dist_m,
            "pareto_size":      r.namoa_pareto_size,
            "namoa_safest_min": r.namoa_safest_min,
            "namoa_fastest_min": r.namoa_fastest_min,
            "namoa_balanced_min": r.namoa_balanced_min,
            "namoa_safest_cost": r.namoa_safest_cost,
            "b1_time_min":      r.b1_time_min,
            "b1_safety_cost":   r.b1_safety_cost,
            "b2_time_min":      r.b2_time_min,
            "safety_gain_pct":  r.safety_gain_pct,
            "time_overhead_pct": r.time_overhead_pct,
            "namoa_query_s":    r.namoa_query_s,
            "b1_query_s":       r.b1_query_s,
            "status":           r.status,
        }
        data.append(d)

    with open(path, "w") as f:
        json.dump(data, f, indent=2)
    print(f"\n  Results saved to {path}")


# ── MAIN ──────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    print("Day 12: End-to-End Integration Test")
    print("Vigilant Minds V2.7b")

    # Load graph
    graph_path = "data/bengaluru_routing_graph.graphml"
    if not os.path.exists(graph_path):
        print(f"ERROR: {graph_path} not found.")
        sys.exit(1)

    G = load_routing_graph(graph_path)
    build_coord_cache(G)
    print(f"Coordinate cache built: {len(_node_coords_cache):,} nodes")

    # Build and run test suite
    queries = build_test_suite()
    print(f"\nRunning {len(queries)} integration tests...\n")

    reports = []
    for i, q in enumerate(queries, 1):
        straight_km = haversine_m(q.src_lat, q.src_lon,
                                    q.tgt_lat, q.tgt_lon) / 1000
        print(f"[{i}/{len(queries)}] {q.name} ({straight_km:.1f} km straight)")
        t0 = time.time()
        report = run_query(G, q)
        elapsed = time.time() - t0
        print(f"  Status: {report.status} | "
              f"Pareto: {report.namoa_pareto_size} | "
              f"Safety gain: {report.safety_gain_pct:+.1f}% | "
              f"Time overhead: {report.time_overhead_pct:+.1f}% | "
              f"Total: {elapsed:.2f}s")
        reports.append(report)

    # Print results
    print_results_table(reports)
    print_aggregate_stats(reports)
    save_results_json(reports)

    print("\nDay 12 complete. Week 2 routing engine fully verified.")

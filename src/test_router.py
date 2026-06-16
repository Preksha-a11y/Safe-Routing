"""
test_router.py -- Day 8 Verification Suite for NAMOA* Router

Tests:
  1. Toy graph (10 nodes) - verify correctness manually
  2. Real Bengaluru graph - 3 sample routes (Majestic -> Indiranagar)
  3. Performance benchmark
"""

import sys
import os
import time
import networkx as nx

sys.path.insert(0, os.path.dirname(__file__))
from router import (
    namoa_star, find_safe_routes, load_routing_graph,
    find_knee_point, Label
)

# ─────────────────────────────────────────────────────────────
# TEST 1: TOY GRAPH - Manual correctness check
# ─────────────────────────────────────────────────────────────
def test_toy_graph():
    print("\n" + "="*60)
    print("TEST 1: Toy Graph (10 nodes) - Correctness Check")
    print("="*60)

    # Build a simple 5-node graph with known optimal paths
    #
    #   S --[short,dangerous]--> A --[safe]--> T
    #   S --[long,safe]--------> B --[fast]--> T
    #
    # Expected Pareto front: 2 solutions
    #   Path S->A->T: fast but unsafe
    #   Path S->B->T: slow but safe

    G = nx.MultiDiGraph()
    G.graph["crs"] = "EPSG:4326"

    # Add nodes with dummy coords
    for node, lat, lon in [
        ("S", 12.97, 77.57),
        ("A", 12.97, 77.58),
        ("B", 12.96, 77.57),
        ("T", 12.97, 77.59),
        ("C", 12.96, 77.58),  # extra nodes
    ]:
        G.add_node(node, y=lat, x=lon)

    def add_edge(u, v, length, safe_day, safe_night, poi=0):
        G.add_edge(u, v, key=0,
                   length=length,
                   safe_weight_day=safe_day,
                   safe_weight_night=safe_night,
                   poi_count=poi,
                   crowd_density_norm=poi/100.0,
                   risk_index_day=safe_day/length - 1.0,
                   risk_index_night=safe_night/length - 1.0)

    # Fast but risky path: S->A->T (total length=200m, safe_weight=900)
    add_edge("S", "A", length=100, safe_day=400, safe_night=500, poi=50)
    add_edge("A", "T", length=100, safe_day=500, safe_night=600, poi=60)

    # Slow but safe path: S->B->C->T (total length=400m, safe_weight=450)
    add_edge("S", "B", length=200, safe_day=210, safe_night=250, poi=5)
    add_edge("B", "C", length=100, safe_day=110, safe_night=130, poi=3)
    add_edge("C", "T", length=100, safe_day=130, safe_night=150, poi=2)

    # Run NAMOA*
    result = find_safe_routes(G, "S", "T", mode="pedestrian", tod="day", epsilon=0.0)

    print(f"\nPareto front size: {result['pareto_front_size']}")
    print(f"Pareto front: {result['pareto_front']}")
    print(f"\nSafest route:  {result['safest']}")
    print(f"Fastest route: {result['fastest']}")
    print(f"Balanced route:{result['balanced']}")

    # Assertions
    assert result["pareto_front_size"] >= 2, \
        f"Expected at least 2 Pareto solutions, got {result['pareto_front_size']}"

    safest = result["safest"]
    fastest = result["fastest"]

    assert safest["safety_cost"] <= fastest["safety_cost"], \
        "Safest route should have lower safety cost than fastest"
    assert fastest["travel_time_s"] <= safest["travel_time_s"], \
        "Fastest route should take less time than safest"

    print("\n[PASS] Toy graph test passed!")
    return True


# ─────────────────────────────────────────────────────────────
# TEST 2: REAL BENGALURU GRAPH - 3 Sample Routes
# ─────────────────────────────────────────────────────────────
def test_real_graph():
    print("\n" + "="*60)
    print("TEST 2: Real Bengaluru Graph - Sample Routes")
    print("="*60)

    graph_path = "data/bengaluru_routing_graph.graphml"
    if not os.path.exists(graph_path):
        print(f"[SKIP] {graph_path} not found.")
        return False

    G = load_routing_graph(graph_path)

    # Get all nodes as list for sampling
    all_nodes = list(G.nodes())
    print(f"Total nodes available: {len(all_nodes):,}")

    # Find nodes near real Bengaluru landmarks using coordinates
    def find_nearest_node(G, lat, lon):
        """Find graph node nearest to (lat, lon)."""
        best_node = None
        best_dist = float("inf")
        for node, data in G.nodes(data=True):
            try:
                dy = float(data.get("y", 0)) - lat
                dx = float(data.get("x", 0)) - lon
                dist = (dy**2 + dx**2) ** 0.5
                if dist < best_dist:
                    best_dist = dist
                    best_node = node
            except (TypeError, ValueError):
                continue
        return best_node

    # Landmark coordinates
    landmarks = {
        "Majestic_KSR":     (12.9775, 77.5716),  # KSR Railway Station
        "Koramangala_80ft":  (12.9350, 77.6245),  # 80ft Road Koramangala
        "Indiranagar_100ft": (12.9784, 77.6408),  # 100ft Road Indiranagar
        "Cubbon_Park":       (12.9763, 77.5929),  # Cubbon Park
        "Halasuru":          (12.9820, 77.6150),  # Halasuru
    }

    print("\nFinding nearest nodes to landmarks...")
    nodes = {}
    for name, (lat, lon) in landmarks.items():
        node = find_nearest_node(G, lat, lon)
        nodes[name] = node
        if node:
            ndata = G.nodes[node]
            lat_val = float(ndata.get('y', 0))
            lon_val = float(ndata.get('x', 0))
            print(f"  {name}: node={node} at ({lat_val:.4f}, {lon_val:.4f})")

    # Define 3 test routes
    test_routes = [
        ("Majestic_KSR", "Indiranagar_100ft", "pedestrian", "day",   "Majestic -> Indiranagar (Walking, Day)"),
        ("Majestic_KSR", "Koramangala_80ft",  "pedestrian", "night", "Majestic -> Koramangala (Walking, Night)"),
        ("Cubbon_Park",  "Halasuru",           "cyclist",    "day",   "Cubbon Park -> Halasuru (Cycling, Day)"),
    ]

    results = []
    for src_name, tgt_name, mode, tod, desc in test_routes:
        src = nodes.get(src_name)
        tgt = nodes.get(tgt_name)
        if not src or not tgt:
            print(f"\n[SKIP] Could not find nodes for {desc}")
            continue

        print(f"\n" + "-"*50)
        print(f"Route: {desc}")
        print("-"*50)
        t0 = time.time()
        result = find_safe_routes(G, src, tgt, mode=mode, tod=tod, epsilon=0.01)
        elapsed = time.time() - t0

        if "error" in result:
            print(f"  ERROR: {result['error']}")
            continue

        print(f"\n  Pareto front: {result['pareto_front_size']} solutions | Query time: {elapsed:.2f}s")
        print(f"\n  SAFEST route:")
        r = result["safest"]
        print(f"    Time: {r['travel_time_min']} min | Safety cost: {r['safety_cost']} | Edges: {r['num_edges']}")

        print(f"\n  FASTEST route:")
        r = result["fastest"]
        print(f"    Time: {r['travel_time_min']} min | Safety cost: {r['safety_cost']} | Edges: {r['num_edges']}")

        print(f"\n  BALANCED route (knee-point):")
        r = result["balanced"]
        print(f"    Time: {r['travel_time_min']} min | Safety cost: {r['safety_cost']} | Edges: {r['num_edges']}")

        results.append((desc, result, elapsed))

    return results


# ─────────────────────────────────────────────────────────────
# TEST 3: PERFORMANCE BENCHMARK
# ─────────────────────────────────────────────────────────────
def test_performance(G=None):
    print("\n" + "="*60)
    print("TEST 3: Performance Benchmark (5 random long-distance routes)")
    print("="*60)

    if G is None:
        graph_path = "data/bengaluru_routing_graph.graphml"
        if not os.path.exists(graph_path):
            print("[SKIP] Graph not found.")
            return
        G = load_routing_graph(graph_path)

    import random
    random.seed(42)
    all_nodes = list(G.nodes())

    # Pick 5 random pairs (geographically spread using node degree)
    high_degree_nodes = [n for n in all_nodes if G.degree(n) >= 3]
    if len(high_degree_nodes) < 10:
        high_degree_nodes = all_nodes

    times = []
    for i in range(5):
        src = random.choice(high_degree_nodes)
        tgt = random.choice(high_degree_nodes)
        while tgt == src:
            tgt = random.choice(high_degree_nodes)

        print(f"\n  Benchmark {i+1}: {src[:8]}... -> {tgt[:8]}...")
        t0 = time.time()
        try:
            pareto = namoa_star(G, src, tgt, mode="pedestrian", tod="day",
                                epsilon=0.01, time_limit_s=20.0, max_labels=200000)
            elapsed = time.time() - t0
            times.append(elapsed)
            print(f"    Time: {elapsed:.2f}s | Pareto solutions: {len(pareto)}")
        except Exception as e:
            elapsed = time.time() - t0
            print(f"    ERROR after {elapsed:.2f}s: {e}")

    if times:
        print(f"\n  Average query time: {sum(times)/len(times):.2f}s")
        print(f"  Min: {min(times):.2f}s | Max: {max(times):.2f}s")
        print(f"\n  Target for Day 10 (with landmark heuristic): < 2s average")


# ─────────────────────────────────────────────────────────────
# MAIN
# ─────────────────────────────────────────────────────────────
if __name__ == "__main__":
    print("NAMOA* Router Test Suite - Day 8")
    print("Vigilant Minds V2.7b")

    # Test 1: Always run
    try:
        test_toy_graph()
    except AssertionError as e:
        print(f"\n[FAIL] Toy graph test: {e}")
    except Exception as e:
        print(f"\n[ERROR] Toy graph test: {e}")
        import traceback; traceback.print_exc()

    # Test 2: Real graph (if available)
    try:
        results = test_real_graph()
    except Exception as e:
        print(f"\n[ERROR] Real graph test: {e}")
        import traceback; traceback.print_exc()

    # Test 3: Performance
    try:
        test_performance()
    except Exception as e:
        print(f"\n[ERROR] Performance test: {e}")
        import traceback; traceback.print_exc()

    print("\n" + "="*60)
    print("Day 8 Tests Complete")
    print("="*60)

"""
investigate_parallel_edges.py — Issue F Investigation
=====================================================
Quantifies how many node-pairs in the evaluation results have parallel
edges, and whether the min-TIME edge (used by the evaluator) differs
from the min-SAFE edge (which NAMOA* may have chosen).

This is critical because:
  - NAMOA* explores ALL parallel edges (router.py L346: out_edges with keys)
  - But the evaluator reconstructs using min-TIME edge only (evaluate_tsa_live.py L304)
  - If a different edge was actually chosen, the recorded cost is wrong.

Output:
  - Total transitions in all evaluated routes
  - Transitions with parallel edges (>1 edge between same node pair)
  - Transitions where min-TIME ≠ min-SAFE edge (potential measurement error)
  - Safety cost delta from using wrong edge
"""

import os, sys, json, glob

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(_ROOT, "src"))
sys.path.insert(0, os.path.join(_ROOT, "scripts"))

from router import load_routing_graph, edge_time_cost, edge_safe_cost

# Load the 8-factor graph
graph_path = os.path.join(_ROOT, "data", "bengaluru_routing_graph.graphml")
if not os.path.exists(graph_path):
    print(f"ERROR: Graph not found at {graph_path}")
    sys.exit(1)

print("Loading graph...")
G = load_routing_graph(graph_path)
print(f"  {G.number_of_nodes()} nodes, {G.number_of_edges()} edges")

# Count parallel edges in the full graph
parallel_pairs = 0
total_pairs = 0
multi_edge_counts = []

for u in G.nodes():
    for v in G[u]:
        n_edges = len(G[u][v])
        total_pairs += 1
        if n_edges > 1:
            parallel_pairs += 1
            multi_edge_counts.append(n_edges)

print(f"\n=== Graph-Wide Parallel Edge Statistics ===")
print(f"  Total node pairs with edges:  {total_pairs:,}")
print(f"  Pairs with parallel edges:    {parallel_pairs:,} ({100*parallel_pairs/max(total_pairs,1):.2f}%)")
if multi_edge_counts:
    print(f"  Max parallel edges per pair:  {max(multi_edge_counts)}")
    print(f"  Mean parallel edges (where >1): {sum(multi_edge_counts)/len(multi_edge_counts):.2f}")

# Now check evaluation result files for affected transitions
result_files = glob.glob(os.path.join(_ROOT, "data", "tsa_live_results_*.json"))
result_files += glob.glob(os.path.join(_ROOT, "data_trisp", "tsa_live_results_*.json"))

if not result_files:
    print("\nNo result files found — checking data_trisp/")
    result_files = glob.glob(os.path.join(_ROOT, "data_trisp", "*.json"))
    result_files = [f for f in result_files if "results" in os.path.basename(f).lower()]

print(f"\nFound {len(result_files)} result file(s)")

total_transitions = 0
transitions_with_parallel = 0
transitions_where_edges_differ = 0
cost_deltas = []

for rf in result_files:
    try:
        with open(rf) as f:
            data = json.load(f)
        if isinstance(data, dict) and "results" in data:
            rows = data["results"]
        elif isinstance(data, list):
            rows = data
        else:
            continue
    except Exception as e:
        print(f"  Skip {rf}: {e}")
        continue
    
    # We don't have path_nodes stored in the result files — so we can only
    # report the graph-level statistics. The key question is: for any
    # (u,v) pair that appears in a route, are there parallel edges with
    # meaningfully different safety costs?
    
    print(f"  {os.path.basename(rf)}: {len(rows)} rows")

# Since we can't reconstruct paths from results, let's quantify the
# graph-level risk: for parallel-edge pairs, how different are the
# min-TIME vs min-SAFE edges?
print(f"\n=== Edge Selection Divergence Analysis ===")

divergences = {"day": [], "twilight": [], "night": []}
mode = "pedestrian"

for u in G.nodes():
    for v in G[u]:
        edges = G[u][v]
        if len(edges) <= 1:
            continue
        
        for tod in ["day", "twilight", "night"]:
            edge_list = list(edges.values())
            
            # Edge the evaluator would pick (min TIME)
            min_time_edge = min(edge_list, key=lambda d: edge_time_cost(d, mode, tod))
            # Edge NAMOA* might have used (min SAFE)
            min_safe_edge = min(edge_list, key=lambda d: edge_safe_cost(d, tod, mode))
            
            time_edge_safe_cost = edge_safe_cost(min_time_edge, tod, mode)
            safe_edge_safe_cost = edge_safe_cost(min_safe_edge, tod, mode)
            
            # If they're different edges with different safety costs
            if abs(time_edge_safe_cost - safe_edge_safe_cost) > 0.01:
                delta = time_edge_safe_cost - safe_edge_safe_cost
                divergences[tod].append({
                    "u": u, "v": v,
                    "n_parallel": len(edges),
                    "evaluator_safe_cost": round(time_edge_safe_cost, 2),
                    "namoa_safe_cost": round(safe_edge_safe_cost, 2),
                    "delta": round(delta, 2),
                    "pct_error": round(100 * delta / max(safe_edge_safe_cost, 0.01), 2),
                })

for tod in ["day", "twilight", "night"]:
    divs = divergences[tod]
    print(f"\n  TOD={tod}: {len(divs)} parallel-edge pairs with safety divergence")
    if divs:
        deltas = [d["delta"] for d in divs]
        pcts = [d["pct_error"] for d in divs]
        print(f"    Mean Δ safety cost:    {sum(deltas)/len(deltas):+.2f}")
        print(f"    Max  Δ safety cost:    {max(deltas):+.2f}")
        print(f"    Mean % error:          {sum(pcts)/len(pcts):+.2f}%")
        print(f"    Max  % error:          {max(pcts):+.2f}%")
        # Show top 5 worst
        worst = sorted(divs, key=lambda d: d["delta"], reverse=True)[:5]
        print(f"    Top 5 worst divergences:")
        for w in worst:
            print(f"      {w['u'][:12]}→{w['v'][:12]}: "
                  f"eval={w['evaluator_safe_cost']:.1f} vs actual={w['namoa_safe_cost']:.1f} "
                  f"(Δ={w['delta']:+.1f}, {w['pct_error']:+.1f}%)")

print("\n=== VERDICT ===")
total_div = sum(len(v) for v in divergences.values())
if total_div == 0:
    print("No parallel-edge pairs have divergent safety costs.")
    print("Issue F impact: NONE — safe to reframe only.")
elif total_div < 100:
    print(f"Only {total_div} parallel-edge pairs have safety divergence.")
    print("Issue F impact: LOW — likely affects very few evaluated routes.")
else:
    print(f"{total_div} parallel-edge pairs have safety divergence.")
    print("Issue F impact: MEDIUM/HIGH — may affect evaluated routes. Must fix and re-evaluate.")

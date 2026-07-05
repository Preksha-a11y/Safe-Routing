import networkx as nx
import time
from src.router import load_routing_graph, probe_safety_optimal, probe_time_optimal
from src.bbox_filter import adaptive_ellipse_subgraph
import json

def get_nodes_in_path(path_nodes):
    return set(path_nodes)

def main():
    print("Loading graph...")
    G = load_routing_graph("data/bengaluru_routing_graph.graphml")
    with open("data/eval_od_pairs.json", "r") as f:
        od_pairs = json.load(f)[:5]
    
    factors_to_test = [1.5, 2.0, 2.5, 3.0, 4.0]
    
    for i, q in enumerate(od_pairs):
        src, tgt = str(q["src_node"]), str(q["tgt_node"])
        dist_m = float(q["dist_m"])
        print(f"\n======================================")
        print(f"Query {i+1}: {src} -> {tgt} (dist: {dist_m:.1f}m)")
        
        # 1. Get ground truth paths on FULL graph
        t0 = time.time()
        p_safe_full = probe_safety_optimal(G, src, tgt, mode="pedestrian", tod="day")
        p_time_full = probe_time_optimal(G, src, tgt, mode="pedestrian", tod="day")
        t_full = time.time() - t0
        
        if not p_safe_full or not p_time_full:
            print("No path found on full graph. Skipping.")
            continue
            
        nodes_safe_full = get_nodes_in_path(p_safe_full.path_nodes)
        print(f"Full Graph: Safe={p_safe_full.g_safe:.1f}, Time={p_safe_full.g_time:.1f} ({len(nodes_safe_full)} nodes) | Computed in {t_full:.2f}s")
        
        if p_safe_full.path_nodes == p_time_full.path_nodes:
            print("Time and Safety paths are identical even on full graph. Skipping to next.")
            continue

        # 2. Test different factors
        for factor in factors_to_test:
            # Temporarily hack the factor logic
            import src.bbox_filter as bbox_filter_module
            original_table = bbox_filter_module._FACTOR_TABLE
            bbox_filter_module._FACTOR_TABLE = [(0, float('inf'), factor)]
            
            G_sub = adaptive_ellipse_subgraph(G, src, tgt)
            
            p_safe_sub = probe_safety_optimal(G_sub, src, tgt, mode="pedestrian", tod="day")
            
            if not p_safe_sub:
                status = "FAILED (No path)"
            elif p_safe_sub.g_safe > p_safe_full.g_safe * 1.01:
                status = f"CLIPPED (Safe cost: {p_safe_sub.g_safe:.1f} > {p_safe_full.g_safe:.1f})"
            else:
                status = "SUCCESS (Path contained)"
                
            print(f"  Factor {factor}x -> Subgraph size: {len(G_sub.nodes)} nodes | Status: {status}")
            
            bbox_filter_module._FACTOR_TABLE = original_table

if __name__ == "__main__":
    main()

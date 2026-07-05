import networkx as nx
import json
from src.router import load_routing_graph, probe_time_optimal, probe_safety_optimal

def main():
    print("Loading graph...")
    G = load_routing_graph("data/bengaluru_routing_graph.graphml")
    
    with open("data/eval_od_pairs.json", "r") as f:
        od_pairs = json.load(f)
        
    od = od_pairs[0]
    src, tgt = str(od["src_node"]), str(od["tgt_node"])
    print(f"\nQuery 1: {src} -> {tgt}")

    print("\n--- 1. CURRENT WEIGHTS (length dominates) ---")
    p1 = probe_time_optimal(G, src, tgt, mode="pedestrian", tod="day")
    p2 = probe_safety_optimal(G, src, tgt, mode="pedestrian", tod="day")
    
    print(f"Time Probe Path:   {len(p1.path_nodes)} nodes, Time={p1.g_time:.1f}s, Safety={p1.g_safe:.2f}")
    print(f"Safety Probe Path: {len(p2.path_nodes)} nodes, Time={p2.g_time:.1f}s, Safety={p2.g_safe:.2f}")
    print(f"Paths are identical? {p1.path_nodes == p2.path_nodes}")

    print("\n--- 2. PURE RISK WEIGHTS (distance ignored) ---")
    # Temporarily monkey-patch the edge_safe_cost function to ignore length
    import src.router as router_module
    original_safe_cost = router_module.edge_safe_cost
    
    def pure_risk_cost(edge_data, tod):
        risk = edge_data.get(f'risk_index_{tod}', 0.5)
        length = float(edge_data.get('length', 1.0))
        return length * (risk ** 3) + 0.001
        
    router_module.edge_safe_cost = pure_risk_cost
    
    p3 = probe_safety_optimal(G, src, tgt, mode="pedestrian", tod="day")
    
    print(f"Time Probe Path:   {len(p1.path_nodes)} nodes (same as above)")
    print(f"Safety Probe Path: {len(p3.path_nodes)} nodes, Time={p3.g_time:.1f}s, Safety={p3.g_safe:.2f} (under original metric)")
    print(f"Paths are identical? {p1.path_nodes == p3.path_nodes}")
    
    router_module.edge_safe_cost = original_safe_cost

if __name__ == "__main__":
    main()

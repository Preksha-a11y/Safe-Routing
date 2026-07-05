import networkx as nx
import json
from src.router import _namoa_star_unidir, probe_time_optimal, probe_safety_optimal, load_routing_graph

def main():
    print("Loading graph...")
    G = load_routing_graph("data/bengaluru_routing_graph.graphml")
    
    with open("data/eval_od_pairs.json", "r") as f:
        od_pairs = json.load(f)
        
    od = od_pairs[0]
    u, v = str(od["src_node"]), str(od["tgt_node"])
    
    print(f"Query 1: {u} -> {v}")
    
    from src.bbox_filter import adaptive_ellipse_subgraph
    G_sub = adaptive_ellipse_subgraph(G, u, v)
    
    dyn = {"r_weather": 0.1, "traffic_mult": 0.73}
    
    print("Running NAMOA*...")
    front = _namoa_star_unidir(G_sub, u, v, "pedestrian", "day", 0.0)
    for i, p in enumerate(front):
        print(f"NAMOA* {i}: Time={p['time']:.2f}, Safety={p['safety']:.2f}")
        
    print("Running Probe-Time...")
    pt = probe_time_optimal(G_sub, u, v, "pedestrian", "day", _dyn=dyn)
    print(f"Probe-Time length: {len(pt)}")
    
    print("Running Probe-Safety...")
    ps = probe_safety_optimal(G_sub, u, v, "pedestrian", "day", _dyn=dyn)
    print(f"Probe-Safety length: {len(ps)}")
    
if __name__ == '__main__':
    main()

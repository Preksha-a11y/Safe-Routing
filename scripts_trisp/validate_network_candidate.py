"""
validate_network_candidate.py
=============================
Evaluates an extracted NetworkX MultiDiGraph against the historical project fingerprints:
1. Target node count (~46,428)
2. Target edge count (~93,527)
3. Historical OD node presence (all 100 unique node IDs from data/eval_od_pairs.json)
4. Routability gate: directed paths for all 50 OD pairs
5. Parallel edge key preservation (k > 0)
6. Spatial crime edge alignment (overlap with data/crime_edge_influence.csv)
"""

import json
import os
import networkx as nx
import pandas as pd

OD_PAIRS_PATH = "data/eval_od_pairs.json"
CRIME_EDGES_PATH = "data/crime_edge_influence.csv"
TARGET_NODES = 46428
TARGET_EDGES = 93527

def validate_graph(G, graph_name="Extracted Graph"):
    print(f"\n=======================================================")
    print(f" VALIDATION REPORT: {graph_name}")
    print(f"=======================================================")
    
    num_nodes = G.number_of_nodes()
    num_edges = G.number_of_edges()
    is_directed = G.is_directed()
    is_multigraph = G.is_multigraph()
    
    print(f"Graph Type:       MultiDiGraph={is_multigraph and is_directed}")
    print(f"Node Count:       {num_nodes:,}  (Target: {TARGET_NODES:,}, Diff: {num_nodes - TARGET_NODES:+d}, {abs(num_nodes - TARGET_NODES)/TARGET_NODES*100:.2f}%)")
    print(f"Edge Count:       {num_edges:,}  (Target: {TARGET_EDGES:,}, Diff: {num_edges - TARGET_EDGES:+d}, {abs(num_edges - TARGET_EDGES)/TARGET_EDGES*100:.2f}%)")
    
    # 1. Check Parallel Edges
    parallel_edges = 0
    edge_keys = set()
    for u, v, k in G.edges(keys=True):
        edge_keys.add(k)
        if k > 0:
            parallel_edges += 1
    print(f"Parallel Edges:   {parallel_edges:,} edges with key > 0 (keys observed: {sorted(list(edge_keys))[:10]})")
    
    # 2. Check Historical OD Nodes
    with open(OD_PAIRS_PATH, "r") as f:
        od_pairs = json.load(f)
        
    od_nodes = set()
    for item in od_pairs:
        od_nodes.add(str(item["src_node"]))
        od_nodes.add(str(item["tgt_node"]))
        
    found_od_nodes = [nid for nid in od_nodes if G.has_node(nid) or G.has_node(int(nid))]
    missing_od_nodes = [nid for nid in od_nodes if not (G.has_node(nid) or G.has_node(int(nid)))]
    
    print(f"OD Nodes Present: {len(found_od_nodes)} / {len(od_nodes)} ({len(found_od_nodes)/len(od_nodes)*100:.1f}%)")
    if missing_od_nodes:
        print(f"  Missing OD Nodes ({len(missing_od_nodes)}): {missing_od_nodes[:10]}")
    else:
        print("  ✓ ALL 100 HISTORICAL OD NODES ARE PRESENT IN GRAPH!")
        
    # 3. Check Directed Routability for all 50 OD Pairs
    # Unique pairs (src, tgt)
    unique_pairs = set()
    for item in od_pairs:
        unique_pairs.add((str(item["src_node"]), str(item["tgt_node"])))
        
    routable_count = 0
    unroutable = []
    
    for src, tgt in unique_pairs:
        # Check node type
        s_node = src if G.has_node(src) else int(src)
        t_node = tgt if G.has_node(tgt) else int(tgt)
        try:
            if nx.has_path(G, s_node, t_node):
                routable_count += 1
            else:
                unroutable.append((src, tgt))
        except Exception:
            unroutable.append((src, tgt))
            
    print(f"OD Routability:   {routable_count} / {len(unique_pairs)} pairs routable ({routable_count/len(unique_pairs)*100:.1f}%)")
    if unroutable:
        print(f"  Unroutable pairs ({len(unroutable)}): {unroutable[:5]}")
    else:
        print("  ✓ ALL 50 DIRECTED OD PAIRS ARE FULLY ROUTABLE!")
        
    # 4. Check Crime Edge Alignment
    if os.path.exists(CRIME_EDGES_PATH):
        df_crimes = pd.read_csv(CRIME_EDGES_PATH)
        matched_crime_edges = 0
        total_crime_edges = len(df_crimes)
        for _, row in df_crimes.iterrows():
            u, v = str(int(row["u"])), str(int(row["v"]))
            u_node = u if G.has_node(u) else int(u)
            v_node = v if G.has_node(v) else int(v)
            if G.has_edge(u_node, v_node):
                matched_crime_edges += 1
        print(f"Crime Edge Match: {matched_crime_edges} / {total_crime_edges} edges ({matched_crime_edges/total_crime_edges*100:.1f}%)")
        
    print(f"=======================================================\n")
    
    return {
        "nodes": num_nodes,
        "edges": num_edges,
        "od_nodes_matched": len(found_od_nodes),
        "od_pairs_routable": routable_count,
        "target_nodes": TARGET_NODES,
        "target_edges": TARGET_EDGES
    }

if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1:
        graph_file = sys.argv[1]
        print(f"Loading {graph_file}...")
        G = nx.read_graphml(graph_file, node_type=str)
        validate_graph(G, graph_name=graph_file)
    else:
        print("Usage: python validate_network_candidate.py <path_to_graphml>")

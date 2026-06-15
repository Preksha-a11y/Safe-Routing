import osmnx as ox
import networkx as nx
import pandas as pd
import math
import time
import os

SIGMA = 500.0  # 500m as specified in research design (Bowers & Johnson, 2003)

def compute_influence_decay(distance, max_radius=2000):
    """Gaussian decay function for crime influence over network distance.
    
    Uses sigma=500m as specified in the V2.3 research design:
    - At 500m: ~60% influence retained
    - At 1000m: ~13% influence retained
    - At 1500m: ~1% influence retained (negligible)
    Aligned with criminology literature on crime displacement distance.
    """
    if distance > max_radius:
        return 0
    return math.exp(-(distance**2) / (2 * SIGMA**2))

def main():
    graph_path = "data/bengaluru_network.graphml"
    crimes_edge_path = "data/crime_edge_influence.csv"
    
    if not os.path.exists(graph_path) or not os.path.exists(crimes_edge_path):
        print("Required files not found. Ensure network and spatial join are complete.")
        return
        
    print("Loading graph...")
    G = nx.read_graphml(graph_path, node_type=str)
    if not isinstance(G, nx.MultiDiGraph):
        G = nx.MultiDiGraph(G)
    
    # Ensure length is float for Dijkstra
    for u, v, k, data in G.edges(keys=True, data=True):
        if 'length' in data:
            data['length'] = float(data['length'])
        else:
            data['length'] = 1.0 # fallback if missing
    
    print("Loading crime to edge mappings...")
    crimes_df = pd.read_csv(crimes_edge_path)
    
    print("Pre-computing influence using Bounded Dijkstra (2km radius)...")
    start_time = time.time()
    
    # Initialize all edges with 0 influence
    for u, v, k, data in G.edges(keys=True, data=True):
        data['crime_influence'] = 0.0
        
    # We aggregate total severity at source nodes
    # For edges in crimes_df, we just add the severity to node u
    node_severity = {}
    for _, row in crimes_df.iterrows():
        # If 'u' is present, use it, otherwise fall back to first node in edge
        if 'u' in row:
            u = str(int(row['u']))
        elif 'osmid' in row:
            # approximation: not exact
            continue
        else:
            u = str(int(row.get('u', 0)))
            
        if u not in G.nodes:
            continue
            
        severity = float(row['total_severity'])
        node_severity[u] = node_severity.get(u, 0) + severity
        
    for source_u, severity in node_severity.items():
        # Run ego_graph to get all nodes within 2km (2000m)
        subgraph = nx.ego_graph(G, source_u, radius=2000, distance='length')
        
        # Compute distances from source_u to all nodes in subgraph
        lengths = nx.single_source_dijkstra_path_length(subgraph, source_u, weight='length')
        
        for node, dist in lengths.items():
            influence = severity * compute_influence_decay(dist)
            
            # Add influence to all out-edges from this node
            for u, v, k, data in G.out_edges(node, keys=True, data=True):
                data['crime_influence'] += influence
                
    elapsed = time.time() - start_time
    print(f"Pre-computation complete in {elapsed:.2f} seconds.")
    
    # Save the updated graph
    out_path = "data/bengaluru_network_with_influence.graphml"
    nx.write_graphml(G, out_path)
    print(f"Saved graph with crime influence to {out_path}")

if __name__ == "__main__":
    main()

"""
build_and_validate_base_network.py
==================================
Builds data/bengaluru_network.graphml from data/bengaluru_crop.osm.pbf
and validates against target fingerprints:
- Target nodes: ~46,428
- Target edges: ~93,527
- Historical OD nodes: 100 / 100 from data/eval_od_pairs.json
- Routability: 50 / 50 pairs
- Parallel edges preserved
- Crime edge alignment (674 edges)
"""

import os
import sys
import time
import networkx as nx
from pyrosm import OSM

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from validate_network_candidate import validate_graph

CROP_PBF = "data/bengaluru_crop.osm.pbf"
OUTPUT_GRAPHML = "data/bengaluru_network.graphml"

def main():
    print(f"=== Extracting Road Network from {CROP_PBF} ===")
    t0 = time.time()
    
    osm = OSM(CROP_PBF)
    print(f"Initialized OSM reader in {time.time()-t0:.2f}s")
    sys.stdout.flush()
    
    t1 = time.time()
    nodes, edges = osm.get_network(network_type="driving", nodes=True)
    print(f"Extracted network GeoDataFrames in {time.time()-t1:.2f}s: {len(nodes):,} nodes, {len(edges):,} edges")
    sys.stdout.flush()
    
    t2 = time.time()
    G = osm.to_graph(nodes, edges, graph_type="networkx")
    if not isinstance(G, nx.MultiDiGraph):
        G = nx.MultiDiGraph(G)
    print(f"Constructed MultiDiGraph in {time.time()-t2:.2f}s: {G.number_of_nodes():,} nodes, {G.number_of_edges():,} edges")
    sys.stdout.flush()
    
    # Sanitize attributes for GraphML
    for node, data in G.nodes(data=True):
        if 'id' in data:
            data['osmid'] = data['id']
        for k, v in list(data.items()):
            if v is None or str(v) == 'None':
                del data[k]
                
    for u, v, k, data in G.edges(keys=True, data=True):
        if 'id' in data:
            data['osmid'] = data['id']
        for key_e, v_e in list(data.items()):
            if v_e is None or str(v_e) == 'None':
                del data[key_e]
                
    G.graph['crs'] = 'EPSG:4326'
    
    # Run validation
    report = validate_graph(G, graph_name="Bengaluru Base Network")
    sys.stdout.flush()
    
    # Save GraphML
    t3 = time.time()
    print(f"Saving graph to {OUTPUT_GRAPHML}...")
    nx.write_graphml(G, OUTPUT_GRAPHML)
    print(f"Saved {OUTPUT_GRAPHML} in {time.time()-t3:.2f}s (Total pipeline time: {time.time()-t0:.1f}s)")
    sys.stdout.flush()

if __name__ == "__main__":
    main()

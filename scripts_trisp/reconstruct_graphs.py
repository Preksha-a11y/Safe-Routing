"""
reconstruct_graphs.py
=====================
Pipeline to reconstruct:
1. data/bengaluru_network.graphml (base road network)
2. data/bengaluru_network_with_influence.graphml (crime spatial decay)
3. data/bengaluru_network_fully_weighted.graphml (POIs, lighting, traffic)
4. data/bengaluru_routing_graph.graphml (8-factor multi-criteria graph)
5. data/bengaluru_routing_graph_5f.graphml (5-factor literature baseline)

Compares candidate bounding boxes against the canonical target fingerprints:
- Target Nodes: ~46,428
- Target Edges: ~93,527
- Historical OD Nodes: 100 / 100 from data/eval_od_pairs.json
- Routability: 50 / 50 pairs
"""

import os
import sys
import json
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import networkx as nx
import osmnx as ox
from pyrosm import OSM
from validate_network_candidate import validate_graph

PBF_SOURCE = "data/southern-zone-261001.osm.pbf"

CANDIDATE_BBOXES = {
    "lighting_bbox_tight": [77.48, 12.85, 77.72, 13.08],  # from scripts/enrich_lighting_overpass.py
    "study_area_bbox_broad": [77.45, 12.85, 77.75, 13.10] # from scripts/backtest.py & process_opencellid.py
}

def extract_candidate(pbf_path, bbox_coords, name="candidate"):
    print(f"\n---> Testing candidate bounding box: {name} -> {bbox_coords}")
    t0 = time.time()
    osm = OSM(pbf_path, bounding_box=bbox_coords)
    nodes, edges = osm.get_network(network_type="driving", nodes=True)
    print(f"Extracted in {time.time()-t0:.1f}s: {len(nodes):,} nodes, {len(edges):,} edges in raw GeoDataFrames")
    
    G = osm.to_graph(nodes, edges, graph_type="networkx")
    if not isinstance(G, nx.MultiDiGraph):
        G = nx.MultiDiGraph(G)
        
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
    
    report = validate_graph(G, graph_name=f"{name} ({bbox_coords})")
    return G, report

if __name__ == "__main__":
    if not os.path.exists(PBF_SOURCE):
        print(f"Source PBF {PBF_SOURCE} not found. Please download it first.")
        sys.exit(1)
        
    results = {}
    for name, bbox in CANDIDATE_BBOXES.items():
        G, rep = extract_candidate(PBF_SOURCE, bbox, name=name)
        results[name] = rep
        
    print("\n=== CANDIDATE COMPARISON SUMMARY ===")
    for name, rep in results.items():
        print(f"{name:25s}: Nodes={rep['nodes']:,} (diff {rep['nodes']-rep['target_nodes']:+d}), "
              f"Edges={rep['edges']:,} (diff {rep['edges']-rep['target_edges']:+d}), "
              f"OD Nodes={rep['od_nodes_matched']}/100, "
              f"OD Pairs Routable={rep['od_pairs_routable']}/50")

import os
import sys
import time
import networkx as nx
from pyrosm import OSM

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from validate_network_candidate import validate_graph

CROP_PBF = "data/bengaluru_crop.osm.pbf"
BBOX = [77.48, 12.85, 77.72, 13.08]

print(f"Loading clipped network from {CROP_PBF} with bbox {BBOX}...")
t0 = time.time()
osm = OSM(CROP_PBF, bounding_box=BBOX)

for net_type in ["driving", "driving+service"]:
    print(f"\n--- Testing network_type='{net_type}' ---")
    t1 = time.time()
    nodes, edges = osm.get_network(network_type=net_type, nodes=True)
    print(f"Extracted GeoDataFrames in {time.time()-t1:.1f}s: {len(nodes):,} nodes, {len(edges):,} edges")
    
    t2 = time.time()
    G = osm.to_graph(nodes, edges, graph_type="networkx")
    if not isinstance(G, nx.MultiDiGraph):
        G = nx.MultiDiGraph(G)
    print(f"MultiDiGraph in {time.time()-t2:.1f}s: {G.number_of_nodes():,} nodes, {G.number_of_edges():,} edges")
    
    # Remove shapely geometries before validation / saving
    for node, data in G.nodes(data=True):
        if 'geometry' in data:
            del data['geometry']
    for u, v, k, data in G.edges(keys=True, data=True):
        if 'geometry' in data and not isinstance(data['geometry'], str):
            data['geometry'] = str(data['geometry'])
            
    validate_graph(G, graph_name=f"Clipped {net_type}")

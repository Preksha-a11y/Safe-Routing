import os
import sys
import time
import networkx as nx
import osmnx as ox
from pyrosm import OSM

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from validate_network_candidate import validate_graph

CROP_PBF = "data/bengaluru_crop.osm.pbf"

print("Loading driving+service network from crop...")
t0 = time.time()
osm = OSM(CROP_PBF)
nodes, edges = osm.get_network(network_type="driving+service", nodes=True)
print(f"Extracted in {time.time()-t0:.1f}s: {len(nodes):,} nodes, {len(edges):,} edges")

t1 = time.time()
G = osm.to_graph(nodes, edges, graph_type="networkx")
if not isinstance(G, nx.MultiDiGraph):
    G = nx.MultiDiGraph(G)
print(f"Unsimplified MultiDiGraph: {G.number_of_nodes():,} nodes, {G.number_of_edges():,} edges")

# Let's test simplify_graph
t2 = time.time()
G_simp = ox.simplify_graph(G)
print(f"Simplified MultiDiGraph in {time.time()-t2:.1f}s: {G_simp.number_of_nodes():,} nodes, {G_simp.number_of_edges():,} edges")

validate_graph(G_simp, graph_name="Simplified driving+service Network")

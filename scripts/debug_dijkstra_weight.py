import networkx as nx
from src.router import load_routing_graph
G = load_routing_graph("data/bengaluru_routing_graph.graphml")
G_sub = G.subgraph(list(G.nodes)[:100])
for u, v, d in G_sub.edges(data=True):
    print("Sub:", type(d), d)
    break

def debug_weight(u, v, d):
    print("Dijkstra d type:", type(d), d.keys())
    return 1.0

try:
    nx.bidirectional_dijkstra(G_sub, list(G_sub.nodes)[0], list(G_sub.nodes)[1], weight=debug_weight)
except nx.NetworkXNoPath:
    pass

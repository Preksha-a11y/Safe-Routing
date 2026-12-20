"""Test Live Crime In-Memory Streaming Updates."""
import os, sys
sys.path.insert(0, 'src')
import time
import networkx as nx
import osmnx as ox

from router import load_routing_graph, update_live_crime, namoa_star
from pareto_analysis import find_knee_with_threshold

def print_path_stats(name, path_nodes, G):
    time_s = 0.0
    safe_cost = 0.0
    for u, v in zip(path_nodes[:-1], path_nodes[1:]):
        edge = min(G[u][v].values(), key=lambda d: d.get("length", 1.0))
        # Simple approx of time/safety for demo
        length = float(edge.get("length", 1.0))
        time_s += length / 1.389  # Pedestrian speed
        safe_cost += edge.get("safe_weight_day", length)
    
    print(f"[{name}] Route: {len(path_nodes)} nodes | Time: {time_s:.1f}s | Safety Cost: {safe_cost:.1f}")

def main():
    print("=" * 60)
    print("CRISP v1.0 - Live Streaming Crime Test")
    print("=" * 60)
    
    # 1. Load Graph
    G = load_routing_graph("data/bengaluru_routing_graph.graphml")
    
    # Pick a start and end near MG Road
    # Commercial Street area
    lat_start, lon_start = 12.9822, 77.6083
    lat_end, lon_end = 12.9716, 77.5946
    
    start_node = str(ox.distance.nearest_nodes(G, X=lon_start, Y=lat_start))
    end_node = str(ox.distance.nearest_nodes(G, X=lon_end, Y=lat_end))
    
    print(f"\nRouting from {start_node} to {end_node} (Pedestrian, Day)...")
    
    # 2. Base routing before crime
    front_before, _, _ = namoa_star(G, start_node, end_node, mode="pedestrian", tod="day")
    best_before = find_knee_with_threshold(front_before) if front_before else None
    
    print("\n--- BEFORE LIVE CRIME ---")
    if best_before:
        print_path_stats("Original", best_before.reconstruct_path(), G)
    
    # 3. Inject a massive crime exactly halfway along the chosen path
    path_nodes = best_before.reconstruct_path() if best_before else []
    if not path_nodes:
        return
    mid_node = path_nodes[len(path_nodes) // 2]
    # Get coords of mid_node
    mid_data = G.nodes[mid_node]
    crime_lat = mid_data['y']
    crime_lon = mid_data['x']
    
    print("\n[NEWS ALERT] Breaking: Major armed robbery reported!")
    print(f"   Injecting live crime at {crime_lat}, {crime_lon} (Right on the route).")
    
    # 4. Stream update in memory
    update_live_crime(G, lat=crime_lat, lon=crime_lon, severity=50000.0) # huge severity to force reroute
    
    # 5. Routing after crime
    front_after, _, _ = namoa_star(G, start_node, end_node, mode="pedestrian", tod="day")
    best_after = find_knee_with_threshold(front_after) if front_after else None
    
    print("\n--- AFTER LIVE CRIME ---")
    if best_after and best_before:
        print_path_stats("Original Path", best_before.reconstruct_path(), G) # recalculate cost on new graph
        print_path_stats("New Safe Path", best_after.reconstruct_path(), G)
        
        if best_before.reconstruct_path() != best_after.reconstruct_path():
            print("\n[SUCCESS] The router instantly adapted to the live crime and found a safer detour!")
        else:
            print("\n[FAIL] Path did not change. Try a higher severity.")

if __name__ == "__main__":
    main()

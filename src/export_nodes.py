"""
export_nodes.py — Extract node GeoJSON from the existing network GraphML.

The original extract_network_pyrosm.py saved edges.geojson but not nodes.geojson.
db_setup.py requires both files to populate the PostGIS database.
This script fixes that gap.
"""
import networkx as nx
import geopandas as gpd
from shapely.geometry import Point
import os

def main():
    graph_path = "data/bengaluru_network.graphml"
    out_path = "data/bengaluru_nodes.geojson"

    if not os.path.exists(graph_path):
        print("Graph not found. Run extract_network_pyrosm.py first.")
        return

    print("Loading graph...")
    G = nx.read_graphml(graph_path, node_type=str)
    if not isinstance(G, nx.MultiDiGraph):
        G = nx.MultiDiGraph(G)

    print(f"Extracting {G.number_of_nodes()} nodes...")
    records = []
    for node_id, data in G.nodes(data=True):
        try:
            lon = float(data.get('x', 0))
            lat = float(data.get('y', 0))
            records.append({
                'osmid': node_id,
                'x': lon,
                'y': lat,
                'geometry': Point(lon, lat)
            })
        except (ValueError, TypeError):
            continue

    nodes_gdf = gpd.GeoDataFrame(records, crs="EPSG:4326")
    nodes_gdf.to_file(out_path, driver="GeoJSON")
    print(f"Exported {len(nodes_gdf)} nodes to {out_path}")

if __name__ == "__main__":
    main()

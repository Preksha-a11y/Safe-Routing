import os
import requests
from pyrosm import OSM
import geopandas as gpd
import osmnx as ox
import networkx as nx

def download_pbf(url, dest_path):
    print(f"Downloading {url}...")
    headers = {'User-Agent': 'VigilantMinds/1.0 (Research Project)'}
    response = requests.get(url, stream=True, headers=headers)
    response.raise_for_status()
    total_size = int(response.headers.get('content-length', 0))
    if total_size == 0:
        print("Warning: Content length is 0. Server might be blocking the request.")
        
    block_size = 1024 * 1024 * 5 # 5 MB
    downloaded = 0
    with open(dest_path, 'wb') as f:
        for data in response.iter_content(block_size):
            f.write(data)
            downloaded += len(data)
            print(f"Downloaded {downloaded / (1024*1024):.1f} MB", end='\r')
    print("\nDownload complete.")

def main():
    pbf_url = "https://download.geofabrik.de/asia/india/southern-zone-latest.osm.pbf"
    pbf_path = "data/bengaluru_crop.osm.pbf"
    out_graphml = "data/bengaluru_network.graphml"
    edges_path = "data/bengaluru_edges.geojson"
    
    os.makedirs("data", exist_ok=True)
        
    print("Loading Pyrosm with pre-cropped dataset...")
    osm = OSM(pbf_path)
    
    print("Extracting driving network...")
    nodes, edges = osm.get_network(network_type="driving", nodes=True)
    
    print(f"Found {len(nodes)} nodes and {len(edges)} edges.")
    
    print("Converting to OSMnx/NetworkX graph...")
    G = osm.to_graph(nodes, edges, graph_type="networkx")
    
    # Ensure MultiDiGraph
    if not isinstance(G, nx.MultiDiGraph):
        G = nx.MultiDiGraph(G)
        
    # Pyrosm creates 'id' instead of 'osmid', rename them for osmnx compatibility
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
            
    # Set CRS
    G.graph['crs'] = 'EPSG:4326'
    
    ox.save_graphml(G, filepath=out_graphml)
    print(f"Saved GraphML to {out_graphml}")
    
    # Save edges GeoJSON for spatial join
    # Convert list/dict columns to string for GeoJSON compatibility
    for col in edges.columns:
        if col == 'geometry':
            continue
        if edges[col].apply(type).eq(list).any() or edges[col].apply(type).eq(dict).any():
            edges[col] = edges[col].astype(str)
            
    edges.to_file(edges_path, driver="GeoJSON")
    print(f"Saved edges GeoJSON to {edges_path}")

if __name__ == "__main__":
    main()

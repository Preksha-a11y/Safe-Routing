import geopandas as gpd
import pandas as pd
import networkx as nx
from pyrosm import OSM
import time
from shapely.geometry import Point
from shapely.wkt import loads
from shapely.geometry import LineString
import os

def main():
    pbf_path = "data/bengaluru_crop.osm.pbf"
    graph_path = "data/bengaluru_network_with_influence.graphml"
    out_path = "data/bengaluru_network_fully_weighted.graphml"

    if not os.path.exists(pbf_path) or not os.path.exists(graph_path):
        print("Required files not found.")
        return

    print("Loading graph...")
    G = nx.read_graphml(graph_path, node_type=str)
    if not isinstance(G, nx.MultiDiGraph):
        G = nx.MultiDiGraph(G)

    print("Extracting POIs using Pyrosm...")
    osm = OSM(pbf_path)
    
    # 1. Police and Medical
    pois = osm.get_pois(custom_filter={'amenity': ['police', 'hospital', 'clinic']})
    if pois is not None and not pois.empty:
        police = pois[pois['amenity'] == 'police'].copy()
        medical = pois[pois['amenity'].isin(['hospital', 'clinic'])].copy()
        
        police = police.to_crs(epsg=32643)
        medical = medical.to_crs(epsg=32643)
        police['geometry'] = police.geometry.centroid
        medical['geometry'] = medical.geometry.centroid
        print(f"Found {len(police)} police stations and {len(medical)} medical facilities.")
    else:
        print("No police/medical POIs found. Proceeding with empty frames.")
        police = gpd.GeoDataFrame(geometry=gpd.GeoSeries(), crs="EPSG:32643")
        medical = gpd.GeoDataFrame(geometry=gpd.GeoSeries(), crs="EPSG:32643")

    # 2. Telecom Infrastructure
    telecom_raw = osm.get_pois(custom_filter={'man_made': ['mast', 'tower'], 'telecom': ['antenna', 'exchange']})
    if telecom_raw is not None and not telecom_raw.empty:
        telecom = telecom_raw.to_crs(epsg=32643)
        telecom['geometry'] = telecom.geometry.centroid
        print(f"Found {len(telecom)} telecom landmarks (antennas/masts/towers).")
    else:
        print("No telecom POIs found. Proceeding with empty frame.")
        telecom = gpd.GeoDataFrame(geometry=gpd.GeoSeries(), crs="EPSG:32643")

    # 3. Crowd Generators (Shops, Offices, Food/Entertainment Amenities)
    crowd_raw = osm.get_pois(custom_filter={
        'shop': True, 
        'office': True, 
        'amenity': ['restaurant', 'cafe', 'fast_food', 'bar', 'pub', 'bank', 'marketplace', 'townhall', 'community_centre', 'library', 'theatre', 'cinema']
    })
    if crowd_raw is not None and not crowd_raw.empty:
        crowd = crowd_raw.to_crs(epsg=32643)
        crowd['geometry'] = crowd.geometry.centroid
        print(f"Found {len(crowd)} crowd-generating POIs.")
    else:
        print("No crowd POIs found. Proceeding with empty frame.")
        crowd = gpd.GeoDataFrame(geometry=gpd.GeoSeries(), crs="EPSG:32643")

    print("Extracting edges from graph for spatial join...")
    edges_data = []
    for u, v, k, data in G.edges(keys=True, data=True):
        if 'geometry' in data:
            geom = loads(data['geometry'])
        else:
            # Fallback: create line between nodes
            lon_u, lat_u = float(G.nodes[u]['x']), float(G.nodes[u]['y'])
            lon_v, lat_v = float(G.nodes[v]['x']), float(G.nodes[v]['y'])
            geom = LineString([(lon_u, lat_u), (lon_v, lat_v)])
            
        edges_data.append({
            'u': u, 'v': v, 'k': k,
            'highway': data.get('highway', 'unknown'),
            'lit': data.get('lit', 'unknown'),
            'geometry': geom
        })
        
    edges_gdf = gpd.GeoDataFrame(edges_data, crs="EPSG:4326")
    edges_gdf = edges_gdf.to_crs(epsg=32643)

    print("Computing distances to nearest police, hospital, and telecom...")
    # Police
    if not police.empty:
        joined_police = gpd.sjoin_nearest(edges_gdf, police, how='left', distance_col='dist_to_police')
        joined_police = joined_police[~joined_police.index.duplicated(keep='first')]
        edges_gdf['dist_to_police'] = joined_police['dist_to_police']
    else:
        edges_gdf['dist_to_police'] = 3000.0

    # Medical
    if not medical.empty:
        joined_medical = gpd.sjoin_nearest(edges_gdf, medical, how='left', distance_col='dist_to_medical')
        joined_medical = joined_medical[~joined_medical.index.duplicated(keep='first')]
        edges_gdf['dist_to_medical'] = joined_medical['dist_to_medical']
    else:
        edges_gdf['dist_to_medical'] = 3000.0

    # Telecom
    if not telecom.empty:
        joined_telecom = gpd.sjoin_nearest(edges_gdf, telecom, how='left', distance_col='dist_to_telecom')
        joined_telecom = joined_telecom[~joined_telecom.index.duplicated(keep='first')]
        edges_gdf['dist_to_telecom'] = joined_telecom['dist_to_telecom']
    else:
        edges_gdf['dist_to_telecom'] = 1500.0

    # Crowd Density (counts within 100 meters)
    print("Computing crowd density (POI count within 100m buffer)...")
    if not crowd.empty:
        edges_buffered = edges_gdf.copy()
        edges_buffered['geometry'] = edges_buffered.geometry.buffer(100)
        joined_crowd = gpd.sjoin(edges_buffered, crowd, how='left', predicate='intersects')
        
        # Identify index column for joined table
        right_id_cols = [c for c in joined_crowd.columns if c.endswith('_right')]
        right_id_col = right_id_cols[0] if right_id_cols else 'index_right'
        
        poi_counts = joined_crowd[joined_crowd[right_id_col].notna()].groupby(joined_crowd[joined_crowd[right_id_col].notna()].index).size()
        edges_gdf['poi_count'] = poi_counts.reindex(edges_gdf.index, fill_value=0)
    else:
        edges_gdf['poi_count'] = 0

    print("Mapping 8 static factors to graph edges...")
    
    # Traffic risk mapping based on road type
    traffic_map = {
        'motorway': 1.0, 'motorway_link': 1.0, 'trunk': 1.0, 'trunk_link': 1.0,
        'primary': 0.8, 'primary_link': 0.8,
        'secondary': 0.6, 'secondary_link': 0.6,
        'tertiary': 0.4, 'tertiary_link': 0.4,
        'residential': 0.2, 'living_street': 0.2,
        'footway': 0.0, 'pedestrian': 0.0, 'path': 0.0, 'cycleway': 0.0, 'steps': 0.0
    }

    for idx, row in edges_gdf.iterrows():
        u, v, k = row['u'], row['v'], row['k']
        edge_data = G[u][v][k]
        
        # 1. Distances
        edge_data['dist_to_police'] = float(row['dist_to_police']) if pd.notnull(row['dist_to_police']) else 3000.0
        edge_data['dist_to_medical'] = float(row['dist_to_medical']) if pd.notnull(row['dist_to_medical']) else 3000.0
        edge_data['dist_to_telecom'] = float(row['dist_to_telecom']) if pd.notnull(row['dist_to_telecom']) else 1500.0
        edge_data['poi_count'] = int(row['poi_count']) if pd.notnull(row['poi_count']) else 0
        
        # 2. Lighting Risk
        lit = row['lit']
        highway = row['highway']
        if lit == 'yes':
            r_light = 0.0
        elif lit == 'no':
            r_light = 1.0
        else:
            # Heuristic based on highway type
            if highway in ['motorway', 'motorway_link', 'trunk', 'primary']:
                r_light = 0.1 # Usually well lit
            elif highway in ['secondary', 'tertiary']:
                r_light = 0.4
            elif highway in ['residential']:
                r_light = 0.7 # Mixed lighting
            elif highway in ['path', 'footway', 'pedestrian', 'track']:
                r_light = 0.9 # Often unlit
            else:
                r_light = 0.5
        edge_data['r_light'] = r_light
        
        # 3. Traffic Risk (highway classification)
        edge_data['r_traffic'] = traffic_map.get(highway, 0.3)
        
        # 4. Weather Risk (Default to clear = 0.0 for static baselines)
        edge_data['r_weather'] = 0.0
        
        # 5. Police Accessibility Factor (closer = safer)
        p_dist = min(edge_data['dist_to_police'], 3000.0)
        edge_data['r_police'] = p_dist / 3000.0
        
        # 6. Medical Accessibility Factor
        m_dist = min(edge_data['dist_to_medical'], 3000.0)
        edge_data['r_medical'] = m_dist / 3000.0
        
        # 7. Coverage Risk Factor (closer to antenna = stronger signal = lower risk)
        t_dist = min(edge_data['dist_to_telecom'], 1500.0)
        edge_data['r_coverage'] = t_dist / 1500.0

    print("Writing fully weighted graphml...")
    nx.write_graphml(G, out_path)
    print(f"Graph with all 8-factor static layers saved to {out_path}")

    # ── STEP 5: Lighting Enrichment ──────────────────────────────────────────
    # Load cached street lamp JSON and update r_light edge values automatically.
    import sys as _sys
    _sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'scripts'))
    try:
        from enrich_lighting_overpass import load_or_fetch_lamps, enrich_graph, SEARCH_RADIUS
        print("\nRunning street lamp lighting enrichment...")
        lamps = load_or_fetch_lamps(force_fetch=False)
        if lamps:
            enrich_graph(out_path, lamps, SEARCH_RADIUS, dry_run=False)
        else:
            print("  [WARN] No lamp cache found — skipping lighting enrichment.")
            print("         Run scripts/enrich_lighting_overpass.py once to populate cache.")
    except ImportError as e:
        print(f"  [WARN] Could not import lighting enrichment module: {e}")

if __name__ == '__main__':
    main()

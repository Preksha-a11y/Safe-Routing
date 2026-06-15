import geopandas as gpd
import pandas as pd
import numpy as np
from shapely.geometry import Point
import os

def main():
    edges_path = "data/bengaluru_edges.geojson"
    crimes_path = "data/bengaluru_crimes_2023_geocoded.csv"
    output_path = "data/crime_edge_influence.csv"
    
    if not os.path.exists(edges_path) or not os.path.exists(crimes_path):
        print("Required data files not found. Ensure extraction and geocoding are complete.")
        return
        
    print("Loading edges...")
    edges = gpd.read_file(edges_path)
    
    print("Loading crimes...")
    crimes_df = pd.read_csv(crimes_path)
    # Create GeoDataFrame for crimes
    geometry = [Point(xy) for xy in zip(crimes_df['incident_lon'], crimes_df['incident_lat'])]
    crimes_gdf = gpd.GeoDataFrame(crimes_df, geometry=geometry, crs="EPSG:4326")
    
    # To compute nearest accurately in meters, project to local CRS (e.g. EPSG:32643 for Bengaluru)
    print("Projecting to local CRS (EPSG:32643) for spatial join...")
    edges = edges.to_crs(epsg=32643)
    crimes_gdf = crimes_gdf.to_crs(epsg=32643)
    
    print("Performing nearest edge spatial join...")
    # Find nearest edge for each crime point
    joined = gpd.sjoin_nearest(crimes_gdf, edges, how="inner", distance_col="distance_to_edge")
    
    print("Calculating recency weights...")
    # Reference date is end of 2023 for this dataset
    ref_date = pd.to_datetime("2023-12-31")
    joined['date_reported'] = pd.to_datetime(joined['date_reported'])
    joined['days_old'] = (ref_date - joined['date_reported']).dt.days
    # Exponential decay λ=0.01/day as specified in V2.7b research design:
    # - 1 month (30 days): 74% influence retained
    # - 6 months (180 days): 16% influence retained
    # - 1 year (365 days): 2.6% influence (negligible)
    joined['recency_weight'] = np.exp(-0.01 * joined['days_old'])
    joined['weighted_severity'] = joined['severity_score'] * joined['recency_weight']
    
    print("Aggregating severity scores per edge...")
    # Aggregate by edge osmid (or u, v, key if MultiDiGraph edges)
    # The edges geojson typically has 'osmid', 'u', 'v' columns. We group by 'u' and 'v'
    if 'u' in joined.columns and 'v' in joined.columns:
        agg = joined.groupby(['u', 'v']).agg(
            total_crimes=('crime_id', 'count'),
            total_severity=('weighted_severity', 'sum'),
            avg_distance=('distance_to_edge', 'mean')
        ).reset_index()
    else:
        # Fallback if u,v not available
        edge_id_col = 'osmid' if 'osmid' in joined.columns else 'index_right'
        agg = joined.groupby(edge_id_col).agg(
            total_crimes=('crime_id', 'count'),
            total_severity=('weighted_severity', 'sum'),
            avg_distance=('distance_to_edge', 'mean')
        ).reset_index()
        
    agg.to_csv(output_path, index=False)
    print(f"Spatial join complete. Edge influence mapped to {output_path}")
    print(agg.head())

if __name__ == "__main__":
    main()

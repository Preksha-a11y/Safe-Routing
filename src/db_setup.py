"""
db_setup.py — Full PostGIS schema setup for CRISP v1.0.

Creates all required tables:
  - nodes         : OSM road network intersections
  - edges         : OSM road segments with all 8 safety factors
  - crimes        : Geocoded crime incidents with severity and decay
  - crime_edge_influence : Pre-computed network distance from crime to edge
"""
import geopandas as gpd
import pandas as pd
from sqlalchemy import create_engine, text
import os
import argparse

DB_URL = 'postgresql://postgres:postgres@localhost:5432/crisp'

def main():
    parser = argparse.ArgumentParser(description="CRISP v1.0 PostGIS schema setup")
    parser.add_argument("--force", action="store_true",
                        help="Drop and recreate tables (WARNING: destroys existing data)")
    args = parser.parse_args()

    print("Connecting to PostGIS database...")
    try:
        engine = create_engine(DB_URL)
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        print("Connection successful.")
    except Exception as e:
        print(f"ERROR: Cannot connect to database. Is Docker running?\n{e}")
        return

    # Enable PostGIS extension
    with engine.begin() as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS postgis;"))
        print("PostGIS extension enabled.")

    # ---------- NODES ----------
    nodes_path = "data/bengaluru_nodes.geojson"
    if os.path.exists(nodes_path):
        print("Loading nodes GeoJSON...")
        nodes = gpd.read_file(nodes_path)
        nodes.to_postgis('nodes', engine, if_exists='replace', index=False)
        with engine.begin() as conn:
            conn.execute(text("CREATE INDEX IF NOT EXISTS nodes_geom_idx ON nodes USING GIST (geometry);"))
        print(f"  [OK] nodes table: {len(nodes)} rows loaded.")
    else:
        print("  [WARN] nodes GeoJSON not found. Run src/export_nodes.py first.")

    # ---------- EDGES ----------
    edges_path = "data/bengaluru_edges.geojson"
    if os.path.exists(edges_path):
        print("Loading edges GeoJSON...")
        edges = gpd.read_file(edges_path)
        edges.to_postgis('edges', engine, if_exists='replace', index=False)
        with engine.begin() as conn:
            conn.execute(text("CREATE INDEX IF NOT EXISTS edges_geom_idx ON edges USING GIST (geometry);"))
        print(f"  [OK] edges table: {len(edges)} rows loaded.")
    else:
        print("  [WARN] edges GeoJSON not found. Run src/extract_network_pyrosm.py first.")

    # ---------- CRIMES ----------
    crimes_path = "data/bengaluru_crimes_2023_geocoded.csv"
    if os.path.exists(crimes_path):
        print("Loading crimes CSV...")
        crimes_df = pd.read_csv(crimes_path)
        
        # Create PostGIS-compatible table with explicit schema
        with engine.begin() as conn:
            if args.force:
                print("  [--force] Dropping existing crimes table...")
                conn.execute(text("DROP TABLE IF EXISTS crimes CASCADE;"))
            conn.execute(text("""
                CREATE TABLE IF NOT EXISTS crimes (
                    id              SERIAL PRIMARY KEY,
                    crime_id        VARCHAR(50),
                    crime_type      VARCHAR(100),
                    severity_score  FLOAT,
                    police_station  VARCHAR(200),
                    date_reported   TIMESTAMP,
                    status          VARCHAR(50),
                    incident_lat    FLOAT,
                    incident_lon    FLOAT
                );
            """))
            
        # Insert rows
        crimes_df['date_reported'] = pd.to_datetime(crimes_df['date_reported'])
        crimes_df_db = crimes_df[[
            'crime_id', 'crime_type', 'severity_score',
            'police_station', 'date_reported', 'status',
            'incident_lat', 'incident_lon'
        ]]
        crimes_df_db.to_sql('crimes', engine, if_exists='append', index=False)
        
        # Add PostGIS geometry column
        with engine.begin() as conn:
            conn.execute(text("""
                ALTER TABLE crimes ADD COLUMN IF NOT EXISTS geom geometry(Point, 4326);
                UPDATE crimes SET geom = ST_SetSRID(ST_MakePoint(incident_lon, incident_lat), 4326);
                CREATE INDEX IF NOT EXISTS crimes_geom_idx ON crimes USING GIST (geom);
                CREATE INDEX IF NOT EXISTS crimes_date_idx ON crimes (date_reported);
            """))
        print(f"  [OK] crimes table: {len(crimes_df_db)} rows loaded with spatial index.")
    else:
        print("  [WARN] geocoded crimes not found. Run src/geocode_crimes.py first.")

    # ---------- CRIME_EDGE_INFLUENCE ----------
    cei_path = "data/crime_edge_influence.csv"
    if os.path.exists(cei_path):
        print("Loading crime_edge_influence CSV...")
        cei_df = pd.read_csv(cei_path)
        
        with engine.begin() as conn:
            if args.force:
                print("  [--force] Dropping existing crime_edge_influence table...")
                conn.execute(text("DROP TABLE IF EXISTS crime_edge_influence;"))
            conn.execute(text("""
                CREATE TABLE IF NOT EXISTS crime_edge_influence (
                    id              SERIAL PRIMARY KEY,
                    u               BIGINT,
                    v               BIGINT,
                    total_crimes    INT,
                    total_severity  FLOAT,
                    avg_distance    FLOAT
                );
            """))
            
        cei_df.to_sql('crime_edge_influence', engine, if_exists='append', index=False)
        
        with engine.begin() as conn:
            conn.execute(text("CREATE INDEX IF NOT EXISTS cei_edge_idx ON crime_edge_influence (u, v);"))
        print(f"  [OK] crime_edge_influence table: {len(cei_df)} rows loaded.")
    else:
        print("  [WARN] crime_edge_influence.csv not found. Run src/spatial_join.py first.")

    print("\n[DONE] Database setup complete!")
    
    # Print summary
    with engine.connect() as conn:
        for table in ['nodes', 'edges', 'crimes', 'crime_edge_influence']:
            try:
                count = conn.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar()
                print(f"  {table}: {count:,} rows")
            except:
                print(f"  {table}: table not found")

if __name__ == "__main__":
    main()

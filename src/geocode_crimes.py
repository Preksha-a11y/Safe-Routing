import pandas as pd
import numpy as np
import requests
import time
import os

def get_coordinates(station_name):
    # Nominatim API
    url = f"https://nominatim.openstreetmap.org/search?q={station_name}&format=json&limit=1"
    headers = {'User-Agent': 'VigilantMinds/1.0 (Research Project)'}
    
    try:
        response = requests.get(url, headers=headers)
        if response.status_code == 200 and len(response.json()) > 0:
            data = response.json()[0]
            return float(data['lat']), float(data['lon'])
    except Exception as e:
        print(f"Error geocoding {station_name}: {e}")
        
    return None, None

def main():
    cleaned_path = "data/bengaluru_crimes_2023_cleaned.csv"
    geocoded_path = "data/bengaluru_crimes_2023_geocoded.csv"
    
    if not os.path.exists(cleaned_path):
        print(f"File {cleaned_path} not found. Please run clean_crime_data.py first.")
        return
        
    df = pd.read_csv(cleaned_path)
    stations = df['police_station'].unique()
    
    print("Geocoding police stations...")
    coords_map = {}
    for station in stations:
        lat, lon = get_coordinates(station)
        if lat and lon:
            coords_map[station] = (lat, lon)
        else:
            print(f"Could not find coordinates for {station}, using default Majestic area.")
            coords_map[station] = (12.9779, 77.5735) # Fallback to Majestic
        time.sleep(1.5) # Be nice to Nominatim
        
    # Map back to dataframe
    df['station_lat'] = df['police_station'].map(lambda x: coords_map[x][0])
    df['station_lon'] = df['police_station'].map(lambda x: coords_map[x][1])
    
    print("Applying Gaussian spatial jitter (approx 300m)...")
    # 1 degree lat/lon is approx 111km. 300m is roughly 0.0027 degrees.
    std_dev_deg = 0.0027
    
    np.random.seed(42)
    df['incident_lat'] = df['station_lat'] + np.random.normal(0, std_dev_deg, len(df))
    df['incident_lon'] = df['station_lon'] + np.random.normal(0, std_dev_deg, len(df))
    
    # Optional: ensure points are within our bounding box roughly
    # Box: N=12.9850, S=12.9000, E=77.6500, W=77.5500
    df['incident_lat'] = df['incident_lat'].clip(12.9000, 12.9850)
    df['incident_lon'] = df['incident_lon'].clip(77.5500, 77.6500)
    
    df.to_csv(geocoded_path, index=False)
    print(f"Saved geocoded data to {geocoded_path}")
    print(df[['crime_id', 'police_station', 'incident_lat', 'incident_lon']].head())

if __name__ == "__main__":
    main()

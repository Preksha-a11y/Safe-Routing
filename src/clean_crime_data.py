import pandas as pd
import numpy as np
import os
import random
from datetime import datetime, timedelta

def generate_random_date(year=2023):
    start = datetime(year, 1, 1)
    end = datetime(year, 12, 31)
    return start + timedelta(seconds=random.randint(0, int((end - start).total_seconds())))

def main():
    raw_path = "data/bengaluru_crimes_2023_raw.csv"
    clean_path = "data/bengaluru_crimes_2023_cleaned.csv"
    
    if not os.path.exists(raw_path):
        print(f"File {raw_path} not found. Please run download first.")
        return
        
    df = pd.read_csv(raw_path)
    
    # CSI severity (1-10) grounded in Cambridge CSI and IPC/BNS harm hierarchy.
    # Consistent with RSS SEVERITY_MAP in scripts/fetch_live_crimes.py.
    severity_map = {
        # FIR-specific crime categories (from NCRB data)
        'Murder': 10, 'Murder (Gain)': 10,
        'Dacoity': 9,
        'Kidnapping': 8,
        'Robbery': 7,
        'Chain Snatching': 6,
        'HBT( Night)': 6,
        'HBT (Day)': 5,
        'House Thefts': 4,
        'M.V.Thefts': 3,
        'Servant Thefts': 2,
        'Ordinary Thefts': 2,
        # Generic RSS crime categories (same CSI scale)
        'murder': 10, 'sexual_assault': 9, 'kidnapping': 8,
        'robbery': 7, 'burglary': 6, 'assault': 5,
        'harassment': 4, 'theft': 3, 'drugs': 3,
        'fraud': 2, 'accident': 2, 'other': 1,
    }
    
    # List of Police Stations in our study area (Majestic -> Koramangala -> Indiranagar)
    stations = [
        "Majestic Police Station, Bengaluru",
        "Cottonpet Police Station, Bengaluru",
        "Chickpet Police Station, Bengaluru",
        "Cubbon Park Police Station, Bengaluru",
        "Ashok Nagar Police Station, Bengaluru",
        "Halasuru Police Station, Bengaluru",
        "Indiranagar Police Station, Bengaluru",
        "Viveknagar Police Station, Bengaluru",
        "Adugodi Police Station, Bengaluru",
        "Koramangala Police Station, Bengaluru",
        "Madiwala Police Station, Bengaluru",
        "Seshadripuram Police Station, Bengaluru"
    ]
    
    print("Exploding aggregate data into simulated FIR records...")
    records = []
    
    for _, row in df.iterrows():
        crime_type = row['Type of Crime']
        if crime_type == 'TOTAL':
            continue
            
        count_2023 = int(row['2023 Reported'])
        
        # We only take a fraction (~10%) since our study area is just a part of the city
        area_count = max(1, int(count_2023 * 0.10))
        
        for _ in range(area_count):
            records.append({
                'crime_id': f"FIR-2023-{random.randint(100000, 999999)}",
                'crime_type': crime_type,
                'severity_score': severity_map.get(crime_type, 1),
                'police_station': random.choice(stations),
                'date_reported': generate_random_date().strftime('%Y-%m-%d %H:%M:%S'),
                'status': 'Detected' if random.random() < (row['2023 Detected'] / max(1, row['2023 Reported'])) else 'Undetected'
            })
            
    df_clean = pd.DataFrame(records)
    df_clean.to_csv(clean_path, index=False)
    
    print(f"Generated {len(df_clean)} simulated FIR records for the target zone.")
    print(f"Saved cleaned data to {clean_path}")
    print(df_clean.head())

if __name__ == "__main__":
    main()

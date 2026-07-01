import networkx as nx
import numpy as np
import os

def main():
    graph_path = "data/bengaluru_network_fully_weighted.graphml"
    out_path = "data/bengaluru_routing_graph.graphml"

    if not os.path.exists(graph_path):
        if os.path.exists(out_path):
            print(f"Base graph not found. Reading from existing compiled graph: {out_path}")
            graph_path = out_path
        else:
            print("Weighted graph not found. Run static_layers.py first.")
            return

    print("Loading fully weighted graph...")
    G = nx.read_graphml(graph_path, node_type=str)
    
    if not isinstance(G, nx.MultiDiGraph):
        G = nx.MultiDiGraph(G)

    # 1. Extract maximum values for normalization
    max_crime = 0.0
    max_poi_count = 0
    
    for u, v, k, data in G.edges(keys=True, data=True):
        crime_val = float(data.get('crime_influence', 0.0))
        poi_val = int(data.get('poi_count', 0))
        if crime_val > max_crime:
            max_crime = crime_val
        if poi_val > max_poi_count:
            max_poi_count = poi_val
            
    print(f"Max crime influence found: {max_crime}")
    print(f"Max POI count (crowd density proxy) found: {max_poi_count}")

    # 2. Define Safety Weights (Pedestrian Profile from Research Summary - sum to 1.0)
    W_CRIME = 0.25
    W_LIGHT = 0.20
    W_TRAFFIC = 0.05
    W_WEATHER = 0.05
    W_COVER = 0.15
    W_POLICE = 0.10
    W_HOSPITAL = 0.05
    W_CROWD = 0.15

    # 3. Calculate all 8 normalized risk layers and combined safe_weights
    print("Calculating final 8-factor risk metrics for Day (2PM), Twilight (6PM), and Night (2AM)...")

    for u, v, k, data in G.edges(keys=True, data=True):
        # Factor 1: Crime Risk (Logarithmic Transformation)
        raw_crime = float(data.get('crime_influence', 0.0))
        if max_crime > 0:
            r_crime = np.log1p(raw_crime) / np.log1p(max_crime)
        else:
            r_crime = 0.0
        
        # Factor 2: Lighting Risk (OSM lit tag, 0 during daytime)
        r_light_raw = float(data.get('r_light', 0.5))
        r_light_day = 0.0
        r_light_twilight = 0.5 * r_light_raw
        r_light_night = r_light_raw
        
        # Factor 3: Traffic Risk (highway type mapping, stored in graph)
        r_traffic = float(data.get('r_traffic', 0.3))
        
        # Factor 4: Weather Risk (Default to clear = 0.0)
        r_weather = float(data.get('r_weather', 0.0))
        
        # Factor 5: Coverage Risk (cellular dead-zone proxy, stored in graph)
        r_coverage = float(data.get('r_coverage', 0.5))
        
        # Factor 6: Police Accessibility (stored in graph)
        r_police = float(data.get('r_police', 0.5))
        
        # Factor 7: Hospital Accessibility (stored in graph)
        r_medical = float(data.get('r_medical', 0.5))
        
        # Factor 8: Crowd Density Risk (Non-linear Gaussian bell-curve model)
        # D(e) = normalized POI count
        poi_count = int(data.get('poi_count', 0))
        D = (poi_count / max_poi_count) if max_poi_count > 0 else 0.0
        
        # Day: high crowd (shops open, active streets) -> D_day = D
        D_day = D
        # Twilight: rush hour spike -> D_twilight = min(1.0, 1.2 * D)
        D_twilight = min(1.0, 1.2 * D)
        # Night: low crowd (deserted streets) -> D_night = 0.05 * D
        D_night = 0.05 * D
        
        # Pedestrian crowd parameters: D_opt = 0.55, sigma_crowd = 0.25
        D_opt = 0.55
        sigma_sq = 2.0 * (0.25 ** 2)  # 0.125
        
        r_crowd_day = 1.0 - np.exp(-((D_day - D_opt) ** 2) / sigma_sq)
        r_crowd_twilight = 1.0 - np.exp(-((D_twilight - D_opt) ** 2) / sigma_sq)
        r_crowd_night = 1.0 - np.exp(-((D_night - D_opt) ** 2) / sigma_sq)
        
        # Combine all 8 factors into composite risk
        total_risk_day = (W_CRIME * r_crime) + \
                         (W_LIGHT * r_light_day) + \
                         (W_TRAFFIC * r_traffic) + \
                         (W_WEATHER * r_weather) + \
                         (W_COVER * r_coverage) + \
                         (W_POLICE * r_police) + \
                         (W_HOSPITAL * r_medical) + \
                         (W_CROWD * r_crowd_day)
                         
        total_risk_twilight = (W_CRIME * r_crime) + \
                              (W_LIGHT * r_light_twilight) + \
                              (W_TRAFFIC * r_traffic) + \
                              (W_WEATHER * r_weather) + \
                              (W_COVER * r_coverage) + \
                              (W_POLICE * r_police) + \
                              (W_HOSPITAL * r_medical) + \
                              (W_CROWD * r_crowd_twilight)

        total_risk_night = (W_CRIME * r_crime) + \
                           (W_LIGHT * r_light_night) + \
                           (W_TRAFFIC * r_traffic) + \
                           (W_WEATHER * r_weather) + \
                           (W_COVER * r_coverage) + \
                           (W_POLICE * r_police) + \
                           (W_HOSPITAL * r_medical) + \
                           (W_CROWD * r_crowd_night)

        # Clamping to ensure risk remains in [0.0, 1.0]
        total_risk_day = max(0.0, min(1.0, total_risk_day))
        total_risk_twilight = max(0.0, min(1.0, total_risk_twilight))
        total_risk_night = max(0.0, min(1.0, total_risk_night))
        
        length = float(data.get('length', 1.0))
        PENALTY_MULTIPLIER = 4.0
        
        # Store all normalized safety layers for the dynamic router & UI
        data['r_crime_normalized'] = float(r_crime)
        data['r_light_day'] = float(r_light_day)
        data['r_light_twilight'] = float(r_light_twilight)
        data['r_light_night'] = float(r_light_night)
        data['r_traffic'] = float(r_traffic)
        data['r_weather'] = float(r_weather)
        data['r_coverage'] = float(r_coverage)
        data['r_police'] = float(r_police)
        data['r_medical'] = float(r_medical)
        data['r_crowd_day'] = float(r_crowd_day)
        data['r_crowd_twilight'] = float(r_crowd_twilight)
        data['r_crowd_night'] = float(r_crowd_night)
        
        data['risk_index_day'] = float(total_risk_day)
        data['risk_index_twilight'] = float(total_risk_twilight)
        data['risk_index_night'] = float(total_risk_night)
        
        # Calculate routing weights
        data['safe_weight_day'] = length * (1.0 + (total_risk_day * PENALTY_MULTIPLIER))
        data['safe_weight_twilight'] = length * (1.0 + (total_risk_twilight * PENALTY_MULTIPLIER))
        data['safe_weight_night'] = length * (1.0 + (total_risk_night * PENALTY_MULTIPLIER))

    print("Writing final routing graphml...")
    nx.write_graphml(G, out_path)
    print(f"Routing graph with 8-factor engine saved to {out_path}")

if __name__ == '__main__':
    main()

"""
build_5factor_graph.py - Builds the 5-Factor Literature Baseline Graph
======================================================================
Strips our 3 novel infrastructure layers (coverage, police, medical)
and renormalizes the 5 environmental literature factors so they sum to 1.0.
Saves the result to data/bengaluru_routing_graph_5f.graphml
"""

import networkx as nx
import math
import os

def main():
    base_graph_path = "data/bengaluru_routing_graph.graphml"
    out_path = "data/bengaluru_routing_graph_5f.graphml"

    if not os.path.exists(base_graph_path):
        print(f"Base graph not found at {base_graph_path}. Cannot generate 5-factor graph.")
        return

    print("Loading fully weighted base graph...")
    G = nx.read_graphml(base_graph_path, node_type=str)
    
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
    print(f"Max POI count found: {max_poi_count}")

    # 2. Define Table 2 Pedestrian Base Weights (to renormalize)
    W_CRIME = 0.28
    W_LIGHT = 0.22
    W_TRAFFIC = 0.12
    W_WEATHER = 0.04
    W_CROWD = 0.08
    
    # 3 Infrastructure layers to drop: W_COVER=0.12, W_POLICE=0.10, W_HOSPITAL=0.04
    
    sum_5f = W_CRIME + W_LIGHT + W_TRAFFIC + W_WEATHER + W_CROWD
    
    # Renormalized 5-Factor weights
    W5_CRIME = W_CRIME / sum_5f
    W5_LIGHT = W_LIGHT / sum_5f
    W5_TRAFFIC = W_TRAFFIC / sum_5f
    W5_WEATHER = W_WEATHER / sum_5f
    W5_CROWD = W_CROWD / sum_5f
    
    print(f"Renormalized 5-Factor Weights (sum={sum_5f:.2f} -> 1.0):")
    print(f"  Crime:   {W5_CRIME:.4f}")
    print(f"  Light:   {W5_LIGHT:.4f}")
    print(f"  Traffic: {W5_TRAFFIC:.4f}")
    print(f"  Weather: {W5_WEATHER:.4f}")
    print(f"  Crowd:   {W5_CROWD:.4f}")

    print("Calculating final 5-factor risk metrics for Day, Twilight, and Night...")

    for u, v, k, data in G.edges(keys=True, data=True):
        raw_crime = float(data.get('crime_influence', 0.0))
        if max_crime > 0:
            r_crime = math.log1p(raw_crime) / math.log1p(max_crime)
        else:
            r_crime = 0.0
        
        r_light_raw = float(data.get('r_light', 0.5))
        r_light_day = 0.0
        r_light_twilight = 0.5 * r_light_raw
        r_light_night = r_light_raw
        
        r_traffic = float(data.get('r_traffic', 0.3))
        r_weather = float(data.get('r_weather', 0.0))
        
        poi_count = int(data.get('poi_count', 0))
        D = (poi_count / max_poi_count) if max_poi_count > 0 else 0.0
        
        D_day = D
        D_twilight = min(1.0, 1.2 * D)
        D_night = 0.05 * D
        
        D_opt = 0.55
        sigma_sq = 2.0 * (0.25 ** 2)
        
        r_crowd_day = 1.0 - math.exp(-((D_day - D_opt) ** 2) / sigma_sq)
        r_crowd_twilight = 1.0 - math.exp(-((D_twilight - D_opt) ** 2) / sigma_sq)
        r_crowd_night = 1.0 - math.exp(-((D_night - D_opt) ** 2) / sigma_sq)
        
        # Combine ONLY the 5 factors
        total_risk_day = (W5_CRIME * r_crime) + \
                         (W5_LIGHT * r_light_day) + \
                         (W5_TRAFFIC * r_traffic) + \
                         (W5_WEATHER * r_weather) + \
                         (W5_CROWD * r_crowd_day)
                         
        total_risk_twilight = (W5_CRIME * r_crime) + \
                              (W5_LIGHT * r_light_twilight) + \
                              (W5_TRAFFIC * r_traffic) + \
                              (W5_WEATHER * r_weather) + \
                              (W5_CROWD * r_crowd_twilight)

        total_risk_night = (W5_CRIME * r_crime) + \
                           (W5_LIGHT * r_light_night) + \
                           (W5_TRAFFIC * r_traffic) + \
                           (W5_WEATHER * r_weather) + \
                           (W5_CROWD * r_crowd_night)

        total_risk_day = max(0.0, min(1.0, total_risk_day))
        total_risk_twilight = max(0.0, min(1.0, total_risk_twilight))
        total_risk_night = max(0.0, min(1.0, total_risk_night))
        
        length = float(data.get('length', 1.0))
        PENALTY_MULTIPLIER = 4.0
        
        data['risk_index_day'] = float(total_risk_day)
        data['risk_index_twilight'] = float(total_risk_twilight)
        data['risk_index_night'] = float(total_risk_night)
        
        # Calculate routing weights based on 5-factor index
        data['safe_weight_day'] = length * (1.0 + (total_risk_day * PENALTY_MULTIPLIER))
        data['safe_weight_twilight'] = length * (1.0 + (total_risk_twilight * PENALTY_MULTIPLIER))
        data['safe_weight_night'] = length * (1.0 + (total_risk_night * PENALTY_MULTIPLIER))

        # Update mode-specific referring keys so router's mode lookup receives 5-factor weights
        for m in ['pedestrian', 'twowheeler', 'auto', 'car']:
            data[f'safe_weight_{m}_day'] = data['safe_weight_day']
            data[f'safe_weight_{m}_twilight'] = data['safe_weight_twilight']
            data[f'safe_weight_{m}_night'] = data['safe_weight_night']

    nx.write_graphml(G, out_path)
    print(f"Routing graph with 5-factor literature baseline saved to {out_path}")

if __name__ == '__main__':
    main()

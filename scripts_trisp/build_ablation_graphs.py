"""
build_ablation_graphs.py — Build 3 ablated 7-factor routing graphs for TRISP ablation study.
==========================================================================================
Copied from: scripts/build_5factor_graph.py (full weight/risk recomputation logic)

Produces one graph per removed novel infrastructure factor:
  - G_7f_no_cell    : removes W_COVER   (cellular coverage, 0.15)
  - G_7f_no_police  : removes W_POLICE  (police proximity, 0.10)
  - G_7f_no_hospital: removes W_HOSPITAL (hospital access, 0.05)
Remaining weights renormalized to sum=1.0. All 5 environmental factors retained.
Recomputes risk_index_day/twilight/night and safe_weight_day/twilight/night per edge.

Input:  data/bengaluru_routing_graph.graphml
Output: data_trisp/bengaluru_routing_graph_7f_no_cell.graphml
        data_trisp/bengaluru_routing_graph_7f_no_police.graphml
        data_trisp/bengaluru_routing_graph_7f_no_hospital.graphml
"""

import sys
import os
import networkx as nx
import numpy as np

sys.stdout.reconfigure(encoding='utf-8')
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(_ROOT, 'scripts_trisp'))
# import stat_helpers  # Included per instructions, though unused in this script

def main():
    base_graph_path = os.path.join(_ROOT, "data", "bengaluru_routing_graph.graphml")
    out_dir = os.path.join(_ROOT, "data_trisp")
    os.makedirs(out_dir, exist_ok=True)

    if not os.path.exists(base_graph_path):
        print(f"Base graph not found at {base_graph_path}. Cannot generate ablation graphs.")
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

    # Base Weights (Table 2 Pedestrian Profile)
    W_CRIME_BASE = 0.28
    W_LIGHT_BASE = 0.22
    W_TRAFFIC_BASE = 0.12
    W_WEATHER_BASE = 0.04
    W_CROWD_BASE = 0.08
    W_COVER_BASE = 0.12
    W_POLICE_BASE = 0.10
    W_HOSPITAL_BASE = 0.04

    variants = [
        ("no_cell", W_COVER_BASE, {"cover": 0.0, "police": W_POLICE_BASE, "hospital": W_HOSPITAL_BASE}),
        ("no_police", W_POLICE_BASE, {"cover": W_COVER_BASE, "police": 0.0, "hospital": W_HOSPITAL_BASE}),
        ("no_hospital", W_HOSPITAL_BASE, {"cover": W_COVER_BASE, "police": W_POLICE_BASE, "hospital": 0.0})
    ]

    for variant_name, dropped_weight, infra_weights in variants:
        print(f"\n--- Generating TRISP Ablation Variant: {variant_name} ---")
        
        sum_7f = W_CRIME_BASE + W_LIGHT_BASE + W_TRAFFIC_BASE + W_WEATHER_BASE + W_CROWD_BASE + \
                 infra_weights["cover"] + infra_weights["police"] + infra_weights["hospital"]
        
        # Renormalized 7-Factor weights
        W_CRIME = W_CRIME_BASE / sum_7f
        W_LIGHT = W_LIGHT_BASE / sum_7f
        W_TRAFFIC = W_TRAFFIC_BASE / sum_7f
        W_WEATHER = W_WEATHER_BASE / sum_7f
        W_CROWD = W_CROWD_BASE / sum_7f
        W_COVER = infra_weights["cover"] / sum_7f
        W_POLICE = infra_weights["police"] / sum_7f
        W_HOSPITAL = infra_weights["hospital"] / sum_7f
        
        print(f"Renormalized Weights (sum={sum_7f:.2f} -> 1.0):")
        print(f"  Crime:    {W_CRIME:.4f}")
        print(f"  Light:    {W_LIGHT:.4f}")
        print(f"  Traffic:  {W_TRAFFIC:.4f}")
        print(f"  Weather:  {W_WEATHER:.4f}")
        print(f"  Crowd:    {W_CROWD:.4f}")
        print(f"  Cover:    {W_COVER:.4f}")
        print(f"  Police:   {W_POLICE:.4f}")
        print(f"  Hospital: {W_HOSPITAL:.4f}")

        # We will create a copy of the graph to save it for this variant
        G_variant = G.copy()

        for u, v, k, data in G_variant.edges(keys=True, data=True):
            raw_crime = float(data.get('crime_influence', 0.0))
            if max_crime > 0:
                r_crime = np.log1p(raw_crime) / np.log1p(max_crime)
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
            
            r_crowd_day = 1.0 - np.exp(-((D_day - D_opt) ** 2) / sigma_sq)
            r_crowd_twilight = 1.0 - np.exp(-((D_twilight - D_opt) ** 2) / sigma_sq)
            r_crowd_night = 1.0 - np.exp(-((D_night - D_opt) ** 2) / sigma_sq)
            
            # Infrastructure factors (NOT TOD-dependent)
            r_cover = 1.0 - float(data.get('r_coverage', 0.5))
            r_police = 1.0 - float(data.get('r_police', 0.5))
            r_hospital = 1.0 - float(data.get('r_hospital', 0.5))

            # Combine the 7 factors
            def calc_total_risk(r_light, r_crowd):
                risk = (W_CRIME * r_crime) + \
                       (W_LIGHT * r_light) + \
                       (W_TRAFFIC * r_traffic) + \
                       (W_WEATHER * r_weather) + \
                       (W_CROWD * r_crowd) + \
                       (W_COVER * r_cover) + \
                       (W_POLICE * r_police) + \
                       (W_HOSPITAL * r_hospital)
                return max(0.0, min(1.0, risk))
            
            total_risk_day = calc_total_risk(r_light_day, r_crowd_day)
            total_risk_twilight = calc_total_risk(r_light_twilight, r_crowd_twilight)
            total_risk_night = calc_total_risk(r_light_night, r_crowd_night)
            
            length = float(data.get('length', 1.0))
            PENALTY_MULTIPLIER = 4.0
            
            data['risk_index_day'] = float(total_risk_day)
            data['risk_index_twilight'] = float(total_risk_twilight)
            data['risk_index_night'] = float(total_risk_night)
            
            # Calculate routing weights
            data['safe_weight_day'] = length * (1.0 + (total_risk_day * PENALTY_MULTIPLIER))
            data['safe_weight_twilight'] = length * (1.0 + (total_risk_twilight * PENALTY_MULTIPLIER))
            data['safe_weight_night'] = length * (1.0 + (total_risk_night * PENALTY_MULTIPLIER))

            # Update mode-specific referring keys so router's mode lookup receives ablated weights
            for m in ['pedestrian', 'twowheeler', 'auto', 'car']:
                data[f'safe_weight_{m}_day'] = data['safe_weight_day']
                data[f'safe_weight_{m}_twilight'] = data['safe_weight_twilight']
                data[f'safe_weight_{m}_night'] = data['safe_weight_night']

        out_path = os.path.join(out_dir, f"bengaluru_routing_graph_7f_{variant_name}.graphml")
        nx.write_graphml(G_variant, out_path)
        print(f"Routing graph for {variant_name} saved to {out_path}")

if __name__ == '__main__':
    main()

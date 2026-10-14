"""
evaluate_ablation_replay.py — Offline replay-mode ablation evaluation for TRISP journal.
============================================================================================
Copied routing loop from: scripts/evaluate_tsa_live.py (run_tsa(), B1/B2/TSA call structure)

Instead of hitting live TomTom/OWM APIs, replays saved dynamic conditions
(live_traffic_mult, live_r_weather) from existing tsa_live_results_*.json files.
Picks one canonical file per TOD (day_monday, twilight_monday, night_monday).
Runs TSA-NAMOA* on each of 3 ablated graphs × 3 TODs × 200 queries.
Compares ablated safety cost vs original 8F TRISP cost from saved JSON.

Input:  data_trisp/bengaluru_routing_graph_7f_no_*.graphml
        data/tsa_live_results_{tod}_monday.json  (replay source)
        data/eval_od_pairs.json                  (OD pairs)
Output: data_trisp/ablation_results_no_cell.json
        data_trisp/ablation_results_no_police.json
        data_trisp/ablation_results_no_hospital.json
"""

import os, sys, json, time, argparse
sys.stdout.reconfigure(encoding='utf-8')

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_SCRIPT = os.path.join(_ROOT, "scripts")
_SRC = os.path.join(_ROOT, "src")
sys.path.insert(0, _SRC)
sys.path.insert(0, _SCRIPT)
sys.path.insert(0, os.path.join(_ROOT, 'scripts_trisp'))

from router import (
    load_routing_graph, namoa_star, make_heuristic,
    probe_time_optimal, probe_safety_optimal,
    edge_time_cost, edge_safe_cost, dynamic_safe_delta,
)
from evaluation import ODPair
from pareto_saturation import (
    compute_sigma_from_probes,
    adaptive_epsilon, adaptive_saturation_thresh,
)

parser = argparse.ArgumentParser(description="TRISP Offline Replay-Mode Ablation")
parser.add_argument("--dry-run", action="store_true", help="First 5 queries only")
args = parser.parse_args()

def mean(xs): return sum(xs)/len(xs) if xs else 0.0

def run_tsa(G_full, G_sub_graph, p_mode, p_tod, p_dyn, p_src, p_tgt):
    fast_p = probe_time_optimal(G_sub_graph, p_src, p_tgt, mode=p_mode, tod=p_tod, dyn=p_dyn)
    safe_p = probe_safety_optimal(G_sub_graph, p_src, p_tgt, mode=p_mode, tod=p_tod, dyn=p_dyn)
    if not fast_p or not safe_p:
        return None
    tsig = compute_sigma_from_probes(fast_p, safe_p, tod=p_tod)
    sthresh = adaptive_saturation_thresh(p_tod, p_mode)
    is_shc = tsig > sthresh
    
    p_size = 2
    if is_shc:
        ts_safest = safe_p
    else:
        e_adap = adaptive_epsilon(p_tod, tsig)
        h_euc = make_heuristic(G_full, p_tgt, p_mode)
        par = namoa_star(G_full, p_src, p_tgt, mode=p_mode, tod=p_tod, epsilon=e_adap, heuristic_fn=h_euc, dyn=p_dyn, time_limit_s=15.0)
        if par:
            cands = list(par)
            if fast_p.g_time < min(L.g_time for L in cands):
                cands.append(fast_p)
            if safe_p.g_safe < min(L.g_safe for L in cands):
                cands.append(safe_p)
            p_size = len(cands) # user-facing set = NAMOA* ∪ probes
            ts_safest = min(cands, key=lambda L: L.g_safe)
        else:
            ts_safest = safe_p
    return ts_safest, is_shc, tsig, p_size

def main():
    print("=" * 70)
    print("TRISP Offline Replay-Mode Ablation Evaluation")
    print("=" * 70)

    od_pairs_path = os.path.join(_ROOT, "data/eval_od_pairs.json")
    with open(od_pairs_path, "r") as f:
        raw_pairs = json.load(f)
    all_od_pairs = [ODPair(**r) for r in raw_pairs]
    print(f"Loaded {len(all_od_pairs)} OD pairs total.")

    graph_8f_path = os.path.join(_ROOT, "data/bengaluru_routing_graph.graphml")
    print(f"Loading Full 8F Graph from {graph_8f_path}...")
    G_8f = load_routing_graph(graph_8f_path)

    tods = ["day", "twilight", "night"]
    variants = ["no_cell", "no_police", "no_hospital"]

    os.makedirs(os.path.join(_ROOT, "data_trisp"), exist_ok=True)

    for variant in variants:
        print(f"\n" + "="*50)
        print(f"Evaluating TRISP Ablated Graph: {variant}")
        print("="*50)

        ablated_graph_path = os.path.join(_ROOT, f"data_trisp/bengaluru_routing_graph_7f_{variant}.graphml")
        if not os.path.exists(ablated_graph_path):
            print(f"Skipping {variant}, graph not found: {ablated_graph_path}")
            continue

        print(f"Loading ablated graph: {ablated_graph_path}")
        G_abl = load_routing_graph(ablated_graph_path)
        
        results = []
        errors = 0
        t_start = time.perf_counter()

        for tod in tods:
            replay_file = os.path.join(_ROOT, f"data/tsa_live_results_{tod}_monday.json")
            if not os.path.exists(replay_file):
                print(f"Missing replay file for {tod}: {replay_file}")
                continue

            with open(replay_file, "r") as f:
                saved_results = json.load(f)

            if not saved_results:
                continue

            first_res = saved_results[0]
            dyn_live = {
                "traffic_mult": first_res.get("live_traffic_mult", 1.0),
                "traffic_label": first_res.get("live_traffic_label", "unknown"),
                "traffic_source": "replay",
                "weather_desc": first_res.get("live_weather_desc", "unknown"),
                "r_weather": first_res.get("live_r_weather", 0.0),
                "weather_source": "replay",
            }

            print(f"\n[TOD: {tod}] Loaded conditions: traffic={dyn_live['traffic_mult']}x, r_weather={dyn_live['r_weather']}")

            orig_cost_lookup = {r["query_id"]: r for r in saved_results}

            queries = [q for q in all_od_pairs if q.tod == tod]
            
            if args.dry_run:
                queries = queries[:5]
                print(f"[DRY-RUN] Reduced to {len(queries)} queries.")

            for i, q in enumerate(queries):
                query_id = i
                
                if query_id not in orig_cost_lookup:
                    errors += 1
                    continue

                orig_res = orig_cost_lookup[query_id]
                orig_safe = orig_res["tsa_safety_cost"]
                orig_norm = orig_res["tsa_cost_norm"]
                
                src, tgt = q.src_node, q.tgt_node
                mode = q.mode

                try:
                    t_ab = time.perf_counter()
                    ab_res = run_tsa(G_abl, G_abl, mode, tod, dyn_live, src, tgt)
                    ab_latency = time.perf_counter() - t_ab

                    if not ab_res:
                        errors += 1
                        continue
                    
                    ab_safest_label, is_sc, true_sigma, pareto_size = ab_res
                    
                    ab_eval_safe, ab_eval_time = 0.0, 0.0
                    for j in range(len(ab_safest_label.path_nodes)-1):
                        u, v = ab_safest_label.path_nodes[j], ab_safest_label.path_nodes[j+1]
                        
                        if G_8f.has_edge(u, v):
                            edata = min(G_8f[u][v].values(), key=lambda d: edge_time_cost(d, mode, tod))
                            ab_eval_safe += (edge_safe_cost(edata, tod) + dynamic_safe_delta(edata, mode, dyn_live, tod=tod))
                            ab_eval_time += edge_time_cost(edata, mode, tod)
                            
                    ab_time_min = ab_eval_time / 60.0
                    ab_norm = ab_eval_safe / max(ab_time_min, 1.0)
                    
                    cost_increase_pct = (ab_eval_safe - orig_safe) / max(orig_safe, 1e-6) * 100
                    
                    results.append({
                        "query_id": query_id,
                        "src_zone": q.src_zone, "tgt_zone": q.tgt_zone,
                        "mode": mode, "tod": tod,
                        "dyn_live": dyn_live,
                        "orig_8f_safety_cost": orig_safe,
                        "orig_8f_cost_norm": orig_norm,
                        "ab_safety_cost_eval_8f": ab_eval_safe,
                        "ab_time_min": ab_time_min,
                        "ab_cost_norm_eval_8f": ab_norm,
                        "cost_increase_pct": cost_increase_pct,
                        "ab_pareto_size": pareto_size,
                        "ab_latency_s": ab_latency,
                        "short_circuited": is_sc,
                        "true_sigma": true_sigma
                    })
                    
                except Exception as e:
                    errors += 1
                    continue
                    
                if (i + 1) % 20 == 0 or args.dry_run:
                    print(f"  [{i+1}/{len(queries)}] Completed. Errors={errors}")
                    
        total_time = time.perf_counter() - t_start
        out_path = os.path.join(_ROOT, f"data_trisp/ablation_results_{variant}.json")
        with open(out_path, "w") as f:
            json.dump(results, f, indent=2)
            
        print(f"\n✓ TRISP Ablation {variant} complete!")
        print(f"  Queries evaluated: {len(results)}")
        print(f"  Errors: {errors}")
        print(f"  Time taken: {total_time:.2f}s")
        print(f"  Saved to: {out_path}")
        
        if results:
            avg_increase = mean([r["cost_increase_pct"] for r in results])
            print(f"  Avg Cost Increase vs 8F TRISP: {avg_increase:+.3f}%")

if __name__ == "__main__":
    main()

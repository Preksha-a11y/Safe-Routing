"""
evaluate_factorial_ablation.py — 2x2 Factorial Ablation Experiment Runner
=========================================================================
Executes the four-cell factorial experiment to disentangle:
  - Factor count: 5 factors (literature baseline) vs. 8 factors (proposed TRISP)
  - Penalty multiplier: Uniform (4.0 across all TODs) vs. Time-of-Day Adaptive (4.0 Day/Twi, 6.0 Night)

The four factorial cells:
  1. B3-A:    5-factor literature graph, uniform penalty (4.0 Day/Twi/Night)
  2. B3-B:    5-factor literature graph, TOD-adaptive penalty (4.0 Day/Twi, 6.0 Night)
  3. TRISP-A: 8-factor proposed graph, uniform penalty (4.0 Day/Twi, 6.0 Night converted to 4.0)
  4. TRISP-B: 8-factor proposed graph, TOD-adaptive penalty (4.0 Day/Twi, 6.0 Night)

Cell-specific weights share one graph. Each cell activates its weights before routing.
"""

import os, sys, json, time, argparse, math, pickle
sys.stdout.reconfigure(encoding='utf-8', line_buffering=True)

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(_ROOT, "src"))
sys.path.insert(0, os.path.join(_ROOT, "scripts"))
sys.path.insert(0, os.path.join(_ROOT, "scripts_trisp"))

from tsa_routing import run_tsa
from router import load_routing_graph, normalize_routing_graph, edge_time_cost, dynamic_safe_delta
from pareto_saturation import ProbeSpreadEMA
from stat_helpers import mean, paired_difference_stats

MISSING_TARGET_NODE = "9811346791"

def parse_args():
    parser = argparse.ArgumentParser(description="2x2 Factorial Ablation Runner")
    parser.add_argument("--smoke-test", action="store_true",
                        help="Run 1 reachable OD pair + 1 missing pair across all 4 modes & 3 periods (24 queries)")
    parser.add_argument("--dry-run", action="store_true",
                        help="Run 10 queries per TOD to verify schema")
    parser.add_argument("--graph-8f", default=os.path.join(_ROOT, "data", "bengaluru_routing_graph.graphml"),
                        help="Path to 8F routing graph")
    parser.add_argument("--od-path", default=os.path.join(_ROOT, "data", "eval_od_pairs.json"),
                        help="Path to evaluation OD pairs JSON")
    parser.add_argument("--output", default=os.path.join(_ROOT, "data_trisp", "factorial_execution_results.json"),
                        help="Path to output JSON")
    return parser.parse_args()

def prepare_inplace_factorial_attributes(G):
    """
    Compute all four variants directly on the shared graph's edge attributes.
    """
    print("  Precomputing mode-specific weights for all 4 cells in-place...", flush=True)
    t0 = time.time()

    # Literature 5-factor weights normalized to 1.0 per mode
    WEIGHT_PROFILES_5F = {
        "pedestrian": dict(crime=0.28/0.74, light=0.22/0.74, traffic=0.12/0.74, weather=0.04/0.74, crowd=0.08/0.74),
        "twowheeler": dict(crime=0.25/0.77, light=0.18/0.77, traffic=0.15/0.77, weather=0.10/0.77, crowd=0.09/0.77),
        "auto":       dict(crime=0.25/0.75, light=0.13/0.75, traffic=0.14/0.75, weather=0.08/0.75, crowd=0.15/0.75),
        "car":        dict(crime=0.25/0.75, light=0.10/0.75, traffic=0.20/0.75, weather=0.10/0.75, crowd=0.10/0.75),
    }

    for u, v, k, d in G.edges(keys=True, data=True):
        length = float(d.get("length", 1.0))
        r_crime = float(d.get("r_crime_normalized", 0.0))
        r_light_day = float(d.get("r_light_day", 0.0))
        r_light_twi = float(d.get("r_light_twilight", 0.0))
        r_light_night = float(d.get("r_light_night", 0.0))
        r_traffic = float(d.get("r_traffic", 0.3))
        r_weather = float(d.get("r_weather", 0.0))
        r_crowd_day = float(d.get("r_crowd_day", 0.0))
        r_crowd_twi = float(d.get("r_crowd_twilight", 0.0))
        r_crowd_night = float(d.get("r_crowd_night", 0.0))

        # 1. Backup Canonical 8F weights (TRISP-B)
        for m in ["pedestrian", "twowheeler", "auto", "car"]:
            d[f"_trisp_b_weight_{m}_day"] = float(d[f"safe_weight_{m}_day"])
            d[f"_trisp_b_weight_{m}_twilight"] = float(d[f"safe_weight_{m}_twilight"])
            curr_night_6x = float(d[f"safe_weight_{m}_night"])
            d[f"_trisp_b_weight_{m}_night"] = curr_night_6x

            # 2. TRISP-A: convert 6x night weight to 4x: length + (4/6)*(current - length)
            # Day & Twilight are identical to TRISP-B
            d[f"_trisp_a_weight_{m}_night"] = length + (4.0 / 6.0) * (curr_night_6x - length)

            # 3. 5-Factor Baseline (B3-A and B3-B)
            wm = WEIGHT_PROFILES_5F[m]
            r_m_day = (wm["crime"] * r_crime) + (wm["light"] * r_light_day) + (wm["traffic"] * r_traffic) + (wm["weather"] * r_weather) + (wm["crowd"] * r_crowd_day)
            r_m_twi = (wm["crime"] * r_crime) + (wm["light"] * r_light_twi) + (wm["traffic"] * r_traffic) + (wm["weather"] * r_weather) + (wm["crowd"] * r_crowd_twi)
            r_m_night = (wm["crime"] * r_crime) + (wm["light"] * r_light_night) + (wm["traffic"] * r_traffic) + (wm["weather"] * r_weather) + (wm["crowd"] * r_crowd_night)

            # B3-A: Uniform 4.0 across all TODs
            d[f"_b3_a_weight_{m}_day"] = length * (1.0 + (r_m_day * 4.0))
            d[f"_b3_a_weight_{m}_twilight"] = length * (1.0 + (r_m_twi * 4.0))
            d[f"_b3_a_weight_{m}_night"] = length * (1.0 + (r_m_night * 4.0))

            # B3-B: TOD-adaptive: Day=4x, Twi=4x, Night=6x: length + (6/4)*(w_4x - length)
            d[f"_b3_b_weight_{m}_night"] = length + (6.0 / 4.0) * (d[f"_b3_a_weight_{m}_night"] - length)

    print(f"  ✓ In-place cell attributes prepared in {time.time()-t0:.2f}s.", flush=True)

def activate_cell(G, cell_name):
    """
    Set the active safe_weight_{m}_{tod} attributes for the selected cell.
    """
    for u, v, k, d in G.edges(keys=True, data=True):
        for m in ["pedestrian", "twowheeler", "auto", "car"]:
            if cell_name == "TRISP-B":
                d[f"safe_weight_{m}_day"] = d[f"_trisp_b_weight_{m}_day"]
                d[f"safe_weight_{m}_twilight"] = d[f"_trisp_b_weight_{m}_twilight"]
                d[f"safe_weight_{m}_night"] = d[f"_trisp_b_weight_{m}_night"]
            elif cell_name == "TRISP-A":
                d[f"safe_weight_{m}_day"] = d[f"_trisp_b_weight_{m}_day"]
                d[f"safe_weight_{m}_twilight"] = d[f"_trisp_b_weight_{m}_twilight"]
                d[f"safe_weight_{m}_night"] = d[f"_trisp_a_weight_{m}_night"]
            elif cell_name == "B3-A":
                d[f"safe_weight_{m}_day"] = d[f"_b3_a_weight_{m}_day"]
                d[f"safe_weight_{m}_twilight"] = d[f"_b3_a_weight_{m}_twilight"]
                d[f"safe_weight_{m}_night"] = d[f"_b3_a_weight_{m}_night"]
            elif cell_name == "B3-B":
                d[f"safe_weight_{m}_day"] = d[f"_b3_a_weight_{m}_day"]
                d[f"safe_weight_{m}_twilight"] = d[f"_b3_a_weight_{m}_twilight"]
                d[f"safe_weight_{m}_night"] = d[f"_b3_b_weight_{m}_night"]

        d["safe_weight_day"] = d["safe_weight_pedestrian_day"]
        d["safe_weight_twilight"] = d["safe_weight_pedestrian_twilight"]
        d["safe_weight_night"] = d["safe_weight_pedestrian_night"]

def evaluate_route_on_ground_truth(label, G, tod: str, mode: str, dyn: dict):
    """
    Evaluates candidate route Label strictly on canonical 8-factor ground-truth attributes.
    """
    if not label or not hasattr(label, "path_edges") or not label.path_edges:
        return float('nan'), float('nan'), float('nan'), False

    eval_safe = 0.0
    eval_time = 0.0
    length_m = 0.0
    for (u, v, k) in label.path_edges:
        if G.has_edge(u, v) and k in G[u][v]:
            edata = G[u][v][k]
            base_safe = float(edata[f"_trisp_b_weight_{mode}_{tod}"])
            eval_safe += (base_safe + dynamic_safe_delta(edata, mode, dyn, tod=tod))
            eval_time += edge_time_cost(edata, mode, tod)
            length_m += float(edata.get("length", 1.0))
        else:
            return float('nan'), float('nan'), float('nan'), False

    return eval_safe, eval_time, length_m, True

def load_graph_with_cache(path):
    pkl_path = os.path.splitext(path)[0] + ".pkl"
    if os.path.exists(pkl_path):
        print(f"  [FAST BINARY LOAD] Reading {pkl_path} ...", flush=True)
        t0 = time.time()
        with open(pkl_path, "rb") as f:
            G = pickle.load(f)
        print(f"  ✓ Graph loaded ({G.number_of_nodes():,} nodes, {G.number_of_edges():,} edges) in {time.time()-t0:.2f}s!", flush=True)
        return normalize_routing_graph(G)
    return load_routing_graph(path)

def run_live_routing_factorial(args):
    print(f"\n[LIVE GRAPH EXECUTION] Loading canonical 8F graph: {args.graph_8f}", flush=True)
    t0_load = time.time()
    G = load_graph_with_cache(args.graph_8f)
    print(f"  ✓ Graph ready ({G.number_of_nodes():,} nodes, {G.number_of_edges():,} edges) in {time.time()-t0_load:.1f}s", flush=True)

    prepare_inplace_factorial_attributes(G)

    # Load OD pairs
    with open(args.od_path, "r", encoding="utf-8") as f:
        all_od_pairs = json.load(f)

    if args.smoke_test:
        reach_src, reach_tgt = "13381213907", "10993712720"
        smoke_queries = [
            q for q in all_od_pairs
            if (str(q.get("src_node")) == reach_src and str(q.get("tgt_node")) == reach_tgt)
            or str(q.get("tgt_node")) == MISSING_TARGET_NODE
        ]
        od_pairs = smoke_queries
        print(f"  [SMOKE TEST ACTIVE] Selected {len(od_pairs)} queries (1 reachable pair + 1 missing pair).", flush=True)
    elif args.dry_run:
        selected = []
        for tod in ["day", "twilight", "night"]:
            tod_q = [q for q in all_od_pairs if q.get("tod") == tod and str(q.get("tgt_node")) != MISSING_TARGET_NODE][:10]
            selected.extend(tod_q)
        missing_sample = [q for q in all_od_pairs if str(q.get("tgt_node")) == MISSING_TARGET_NODE][:1]
        selected.extend(missing_sample)
        od_pairs = selected
        print(f"  [DRY RUN ACTIVE] Sampled {len(od_pairs)} total queries.", flush=True)
    else:
        od_pairs = all_od_pairs
        print(f"  [FULL RUN ACTIVE] Processing all {len(od_pairs)} queries.", flush=True)

    # Initialize results container
    results_map = {}
    for idx, q in enumerate(od_pairs):
        src, tgt = str(q.get("src_node")), str(q.get("tgt_node"))
        mode = q.get("mode", "pedestrian")
        tod = q.get("tod", "day")
        pair_id = q.get("pair_id")

        row = {
            "query_id": idx,
            "pair_id": pair_id,
            "src": src,
            "tgt": tgt,
            "tod": tod,
            "mode": mode,
            "excluded": False,
            "exclusion_reason": None,
        }

        if tgt == MISSING_TARGET_NODE or tgt not in G or src not in G:
            row["excluded"] = True
            row["exclusion_reason"] = f"missing_target_node_{MISSING_TARGET_NODE}" if tgt == MISSING_TARGET_NODE else f"unreachable_node_src_{src}_tgt_{tgt}"
            for c in ["B3-A", "B3-B", "TRISP-A", "TRISP-B"]:
                row[f"{c}_cost"] = float('nan')
                row[f"{c}_time_sec"] = float('nan')
                row[f"{c}_time_min"] = float('nan')
                row[f"{c}_length_m"] = float('nan')
                row[f"{c}_completed"] = False
                row[f"{c}_reason"] = row["exclusion_reason"]
            row["all_cells_matched"] = False

        results_map[idx] = row

    # Execute Cell by Cell
    cell_names = ["TRISP-B", "TRISP-A", "B3-A", "B3-B"]
    dyn = {"traffic_mult": 1.0, "r_weather": 0.0}

    for cell_name in cell_names:
        print(f"\n  >>> Routing Cell: {cell_name} ...", flush=True)
        activate_cell(G, cell_name)
        ema = ProbeSpreadEMA()
        t_cell_start = time.time()
        completed_count = 0

        for idx in results_map:
            row = results_map[idx]
            if row["excluded"] and row["exclusion_reason"] is not None:
                continue

            src, tgt = row["src"], row["tgt"]
            mode, tod = row["mode"], row["tod"]

            res = run_tsa(G, G, mode, tod, dyn, src, tgt, ema_instance=ema)
            if res:
                safest_label, is_shc, tsig, p_size, ts_completed, ts_reason = res
                if not ts_completed:
                    row[f"{cell_name}_cost"] = float('nan')
                    row[f"{cell_name}_time_sec"] = float('nan')
                    row[f"{cell_name}_time_min"] = float('nan')
                    row[f"{cell_name}_length_m"] = float('nan')
                    row[f"{cell_name}_completed"] = False
                    row[f"{cell_name}_reason"] = ts_reason
                else:
                    safe_eval, time_sec, length_m, lookup_ok = evaluate_route_on_ground_truth(safest_label, G, tod, mode, dyn)
                    if lookup_ok:
                        row[f"{cell_name}_cost"] = safe_eval
                        row[f"{cell_name}_time_sec"] = time_sec
                        row[f"{cell_name}_time_min"] = time_sec / 60.0
                        row[f"{cell_name}_length_m"] = length_m
                        row[f"{cell_name}_completed"] = True
                        row[f"{cell_name}_reason"] = ts_reason
                        completed_count += 1
                    else:
                        row[f"{cell_name}_cost"] = float('nan')
                        row[f"{cell_name}_time_sec"] = float('nan')
                        row[f"{cell_name}_time_min"] = float('nan')
                        row[f"{cell_name}_length_m"] = float('nan')
                        row[f"{cell_name}_completed"] = False
                        row[f"{cell_name}_reason"] = "edge_lookup_failed"
            else:
                row[f"{cell_name}_cost"] = float('nan')
                row[f"{cell_name}_time_sec"] = float('nan')
                row[f"{cell_name}_time_min"] = float('nan')
                row[f"{cell_name}_length_m"] = float('nan')
                row[f"{cell_name}_completed"] = False
                row[f"{cell_name}_reason"] = "no_route_found"

        print(f"  ✓ Cell {cell_name} completed ({completed_count} successful routes) in {time.time()-t_cell_start:.1f}s", flush=True)

    # Post-process matched status
    per_query_results = []
    for idx in sorted(results_map.keys()):
        row = results_map[idx]
        matched = all(row.get(f"{c}_completed", False) and math.isfinite(row.get(f"{c}_cost", float('nan')))
                      for c in cell_names)
        row["all_cells_matched"] = matched
        if not matched and not row["excluded"]:
            row["excluded"] = True
            reasons = [f"{c}:{row.get(f'{c}_reason', 'unknown')}" for c in cell_names
                       if not row.get(f"{c}_completed", False) or not math.isfinite(row.get(f"{c}_cost", float('nan')))]
            row["exclusion_reason"] = "; ".join(reasons)
        per_query_results.append(row)

    return per_query_results, G

def compute_cell_statistics(per_query_data):
    valid = [r for r in per_query_data if r.get("all_cells_matched", False)]
    n_matched = len(valid)
    n_total = len(per_query_data)
    n_excluded = n_total - n_matched
    missing_tgt_count = sum(1 for r in per_query_data if r.get("exclusion_reason") == f"missing_target_node_{MISSING_TARGET_NODE}")

    if n_matched == 0:
        return {
            "n_total": n_total,
            "n_matched": 0,
            "n_excluded": n_excluded,
            "missing_target_exclusions": missing_tgt_count,
            "note": "No matched queries available for statistics."
        }

    b3_a = [r["B3-A_cost"] for r in valid]
    b3_b = [r["B3-B_cost"] for r in valid]
    tr_a = [r["TRISP-A_cost"] for r in valid]
    tr_b = [r["TRISP-B_cost"] for r in valid]

    m_b3_a = mean(b3_a)
    m_b3_b = mean(b3_b)
    m_tr_a = mean(tr_a)
    m_tr_b = mean(tr_b)

    factor_me = ((m_tr_a + m_tr_b) - (m_b3_a + m_b3_b)) / 2.0
    penalty_me = ((m_b3_b + m_tr_b) - (m_b3_a + m_tr_a)) / 2.0
    interaction = (m_tr_b - m_tr_a) - (m_b3_b - m_b3_a)

    comp_full = paired_difference_stats(b3_a, tr_b)

    tod_breakdowns = {}
    for tod in ["day", "twilight", "night"]:
        tod_v = [r for r in valid if r["tod"] == tod]
        if tod_v:
            t_b3a = [r["B3-A_cost"] for r in tod_v]
            t_b3b = [r["B3-B_cost"] for r in tod_v]
            t_tra = [r["TRISP-A_cost"] for r in tod_v]
            t_trb = [r["TRISP-B_cost"] for r in tod_v]
            comp_tod = paired_difference_stats(t_b3a, t_trb)
            tod_breakdowns[tod] = {
                "n_matched": len(tod_v),
                "B3-A_mean": round(mean(t_b3a), 4),
                "B3-B_mean": round(mean(t_b3b), 4),
                "TRISP-A_mean": round(mean(t_tra), 4),
                "TRISP-B_mean": round(mean(t_trb), 4),
                "trisp_b_vs_b3_a_pct": round((mean(t_b3a) - mean(t_trb)) / mean(t_b3a) * 100, 2),
                "win_rate_pct": round(comp_tod["paired_win_rate"] * 100, 2)
            }

    mode_breakdowns = {}
    for m in ["pedestrian", "twowheeler", "auto", "car"]:
        mod_v = [r for r in valid if r["mode"] == m]
        if mod_v:
            m_b3a = [r["B3-A_cost"] for r in mod_v]
            m_trb = [r["TRISP-B_cost"] for r in mod_v]
            mode_breakdowns[m] = {
                "n_matched": len(mod_v),
                "B3-A_mean": round(mean(m_b3a), 4),
                "TRISP-B_mean": round(mean(m_trb), 4),
                "gain_pct": round((mean(m_b3a) - mean(m_trb)) / mean(m_b3a) * 100, 2)
            }

    return {
        "n_total": n_total,
        "n_matched": n_matched,
        "n_excluded": n_excluded,
        "missing_target_exclusions": missing_tgt_count,
        "cell_means": {
            "B3-A (5F, Uniform 4.0)": round(m_b3_a, 4),
            "B3-B (5F, Adaptive 6.0)": round(m_b3_b, 4),
            "TRISP-A (8F, Uniform 4.0)": round(m_tr_a, 4),
            "TRISP-B (8F, Adaptive 6.0)": round(m_tr_b, 4),
        },
        "factorial_effects": {
            "factor_main_effect": round(factor_me, 4),
            "factor_relative_pct": round(factor_me / ((m_b3_a + m_b3_b)/2.0) * 100, 2),
            "penalty_main_effect": round(penalty_me, 4),
            "penalty_relative_pct": round(penalty_me / ((m_b3_a + m_tr_a)/2.0) * 100, 2),
            "interaction_effect": round(interaction, 4),
        },
        "primary_comparison_trisp_b_vs_b3_a": {
            "b3_a_mean": round(m_b3_a, 4),
            "trisp_b_mean": round(m_tr_b, 4),
            "mean_gain_pct": round((m_b3_a - m_tr_b) / m_b3_a * 100, 2),
            "paired_win_rate_pct": round(comp_full["paired_win_rate"] * 100, 2),
        },
        "tod_breakdown": tod_breakdowns,
        "mode_breakdown": mode_breakdowns
    }

def main():
    args = parse_args()
    print("=" * 75, flush=True)
    print("TRISP 2x2 Factorial Ablation Experiment Runner (Zero-Copy Architecture)", flush=True)
    print("=" * 75, flush=True)

    if not os.path.exists(args.graph_8f):
        print(f"[ERROR] Graph file not found: {args.graph_8f}", flush=True)
        sys.exit(1)

    os.makedirs(os.path.dirname(os.path.abspath(args.output)), exist_ok=True)

    per_query_data, G = run_live_routing_factorial(args)
    stats = compute_cell_statistics(per_query_data)
    results = {
        "execution_mode": "live_graph_traversal",
        "smoke_test": args.smoke_test,
        "dry_run": args.dry_run,
        "provenance": {
            "graph_8f": args.graph_8f,
            "nodes": G.number_of_nodes(),
            "edges": G.number_of_edges(),
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        },
        "query_counts": {
            "total_queries_in_run": len(per_query_data),
            "matched_queries": stats.get("n_matched", 0),
            "excluded_queries": stats.get("n_excluded", 0),
            "missing_target_exclusions": stats.get("missing_target_exclusions", 0),
        },
        "statistics": stats,
        "queries": [
            {key: None if isinstance(value, float) and not math.isfinite(value) else value
             for key, value in row.items()}
            for row in per_query_data
        ],
    }

    with open(args.output, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2, allow_nan=False)
    print(f"\n[OK] Factorial results saved to: {args.output}", flush=True)

    print("\n--- Summary of 2x2 Factorial Execution ---", flush=True)
    st = results["statistics"]
    print(f"Total Queries: {st['n_total']} | Matched: {st['n_matched']} | Excluded: {st['n_excluded']} (Missing target: {st['missing_target_exclusions']})", flush=True)
    if "cell_means" in st:
        for cell, val in st["cell_means"].items():
            print(f"  {cell:30s}: {val:.4f}", flush=True)
        print(f"Factor Main Effect (8F vs 5F):  {st['factorial_effects']['factor_main_effect']:+.4f} ({st['factorial_effects']['factor_relative_pct']:+.2f}%)", flush=True)
        print(f"Penalty Main Effect (Adaptive): {st['factorial_effects']['penalty_main_effect']:+.4f} ({st['factorial_effects']['penalty_relative_pct']:+.2f}%)", flush=True)
        print(f"Interaction Effect (Δ_int):      {st['factorial_effects']['interaction_effect']:+.4f}", flush=True)
        pc = st["primary_comparison_trisp_b_vs_b3_a"]
        print(f"TRISP-B vs B3-A Gain:           {pc['mean_gain_pct']:+.2f}% (Win Rate = {pc['paired_win_rate_pct']}%)", flush=True)
    print("=" * 75, flush=True)

if __name__ == "__main__":
    main()

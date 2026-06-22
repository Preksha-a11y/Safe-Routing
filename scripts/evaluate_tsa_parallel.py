"""
evaluate_tsa_parallel.py  -  TSA-NAMOA* Parallel Evaluation
===========================================================
Vigilant Minds V2.7b  |  Option 1+2 — Proper Head-to-Head

Runs ALL THREE algorithms on IDENTICAL OD pairs in parallel:
  B1  = Dijkstra (time-only, no safety) -- baseline
  NAMOA* = original bi-objective router
  TSA-NAMOA* = NAMOA* + Pareto saturation detection

All comparisons are on identical (source, target, mode, tod) tuples.
Uses Python multiprocessing to speed up evaluation on multi-core systems.

OUTPUT
------
  data/tsa_evaluation_results.json   - full results
  data/tsa_saturation_analysis.json  - sigma per query

USAGE
-----
  python scripts/evaluate_tsa_parallel.py --workers 6
"""

import os
import sys
import json
import time
import argparse
import multiprocessing
from datetime import datetime

sys.stdout.reconfigure(encoding='utf-8')

_ROOT   = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_SCRIPT = os.path.join(_ROOT, "scripts")
_SRC    = os.path.join(_ROOT, "src")
sys.path.insert(0, _SRC)
sys.path.insert(0, _SCRIPT)

from router import load_routing_graph, namoa_star, make_heuristic
from evaluation import auto_detect_zones, build_zone_node_cache, sample_od_pairs, baseline_dijkstra
from pareto_saturation import (
    compute_saturation, adaptive_epsilon,
    tsa_saturation_pipeline,
    SATURATION_THRESH, _TOD_EPSILON_BASE
)
from alt_heuristic_helper import build_combined_heuristic

# Global variables for workers
G_global = None

def init_worker(graph_path):
    global G_global
    G_global = load_routing_graph(graph_path)

# ── Constants ────────────────────────────────────────────────────────────
EVAL_MODES = ["pedestrian", "twowheeler", "auto", "car"]
EVAL_TODS  = ["day", "twilight", "night"]

DYN = {
    "day":      {"r_weather": 0.0, "traffic_mult": 1.05,
                 "weather_desc": "Clear", "traffic_label": "Normal"},
    "twilight": {"r_weather": 0.0, "traffic_mult": 1.44,
                 "weather_desc": "Clear", "traffic_label": "Peak Rush"},
    "night":    {"r_weather": 0.0, "traffic_mult": 0.90,
                 "weather_desc": "Clear", "traffic_label": "Light"},
}

def evaluate_single_query(q_tuple):
    query_id, src, tgt, mode, tod, src_zone, tgt_zone, dist_m = q_tuple
    global G_global
    pre_dyn = DYN[tod]

    try:
        # ── B1: Dijkstra (time-only, no safety) ──────────────────────────
        b1 = baseline_dijkstra(G_global, src, tgt, mode, tod)
        b1_safe   = b1.get("safety_cost", 0)
        b1_tmin   = b1.get("travel_time_min", 1)
        # normalise by travel_time_min
        b1_norm   = b1_safe / max(b1_tmin, 1.0)

        # ── NAMOA* (base algorithm) ───────────────────────────────────────
        t_namoa = time.perf_counter()
        h_fn    = build_combined_heuristic(G_global, tgt, mode, tod)
        eps_base = _TOD_EPSILON_BASE.get(tod, 0.005)

        pareto = namoa_star(
            G_global, src, tgt,
            mode=mode, tod=tod,
            epsilon=eps_base,
            heuristic_fn=h_fn,
            dyn=pre_dyn,
        )
        namoa_latency = time.perf_counter() - t_namoa

        if not pareto:
            return {"query_id": query_id, "error": "Empty pareto"}

        namoa_safest   = min(pareto, key=lambda L: L.g_safe)
        namoa_safe  = namoa_safest.g_safe
        namoa_tmin  = namoa_safest.g_time / 60.0
        # paper formula: safety_gain_norm_pct = (b1_norm - namoa_norm) / b1_norm * 100
        namoa_norm  = namoa_safe / max(namoa_tmin, 1.0)
        namoa_gain  = (b1_norm - namoa_norm) / max(b1_norm, 1e-6) * 100

        # ── TSA-NAMOA* (NAMOA* + saturation detection) ────────────────────
        t_tsa    = time.perf_counter()
        sigma    = compute_saturation(pareto)
        eps_adap = adaptive_epsilon(tod, sigma)

        # Re-run NAMOA* with adaptive (tighter) epsilon if saturated
        if eps_adap < eps_base:
            pareto_tsa = namoa_star(
                G_global, src, tgt,
                mode=mode, tod=tod,
                epsilon=eps_adap,
                heuristic_fn=h_fn,
                dyn=pre_dyn,
            ) or pareto
        else:
            pareto_tsa = pareto

        # Apply saturation pipeline (fallback injection if sigma > 0.85)
        augmented, report = tsa_saturation_pipeline(
            G=G_global, source=src, target=tgt,
            mode=mode, tod=tod,
            pareto_front=pareto_tsa, dyn=pre_dyn,
        )
        tsa_latency = time.perf_counter() - t_tsa

        # Extract main (non-fallback) Pareto front
        main_pareto = [L for L in augmented
                       if not getattr(L, "_is_saturation_fallback", False)]
        if not main_pareto:
            main_pareto = pareto_tsa

        # TSA-NAMOA* safest
        tsa_safest = min(augmented, key=lambda L: L.g_safe)
        tsa_safe   = tsa_safest.g_safe
        tsa_tmin   = tsa_safest.g_time / 60.0
        tsa_norm   = tsa_safe / max(tsa_tmin, 1.0)
        tsa_gain   = (b1_norm - tsa_norm)    / max(b1_norm,    1e-6) * 100
        tsa_vs_namoa = (namoa_norm - tsa_norm) / max(namoa_norm, 1e-6) * 100

        # ── Build result row ──────────────────────────────────────────────
        row = {
            "query_id": query_id,
            "src_zone": src_zone, "tgt_zone": tgt_zone,
            "dist_m": dist_m, "mode": mode, "tod": tod,

            # B1 baseline
            "b1_safety_cost": round(b1_safe, 4),
            "b1_time_min":    round(b1_tmin, 3),
            "b1_cost_norm":   round(b1_norm, 6),

            # NAMOA* results
            "namoa_safety_cost": round(namoa_safe, 4),
            "namoa_time_min":    round(namoa_tmin, 3),
            "namoa_cost_norm":   round(namoa_norm, 6),
            "namoa_pareto_size": len(pareto),
            "namoa_latency_s":   round(namoa_latency, 3),
            "namoa_gain_pct":    round(namoa_gain, 4),

            # TSA-NAMOA* results
            "tsa_safety_cost": round(tsa_safe, 4),
            "tsa_time_min":    round(tsa_tmin, 3),
            "tsa_cost_norm":   round(tsa_norm, 6),
            "tsa_pareto_size": len(main_pareto),
            "tsa_latency_s":   round(tsa_latency, 3),
            "tsa_gain_pct":    round(tsa_gain, 4),
            "tsa_vs_namoa_pct": round(tsa_vs_namoa, 4),

            # Saturation
            "sigma":              round(sigma, 4),
            "eps_base":           eps_base,
            "eps_adaptive":       round(eps_adap, 6),
            "fallback_triggered": report.fallback_triggered,
            "saturation_label":   ("SATURATED" if sigma > SATURATION_THRESH
                                   else "MODERATE" if sigma > 0.5 else "SPREAD"),
            "pareto_before_fallback": report.pareto_size,
            "pareto_after_fallback":  report.final_pareto_size,
        }
        return row

    except Exception as e:
        return {"query_id": query_id, "error": str(e)}

# ── Main ─────────────────────────────────────────────────────────────────
def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--tod",     default=None, help="day|twilight|night|all")
    parser.add_argument("--dry-run", action="store_true", help="First 10 queries only")
    parser.add_argument("--output",  default="data/tsa_evaluation_results.json")
    parser.add_argument("--workers", type=int, default=6, help="Number of parallel workers")
    args = parser.parse_args()

    graph_path = os.path.join(_ROOT, "data/bengaluru_routing_graph.graphml")

    print("=" * 65)
    print("TSA-NAMOA* Parallel Evaluation (Self-Contained)")
    print(f"Started: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * 65)

    print("Loading routing graph to sample OD pairs...")
    G = load_routing_graph(graph_path)

    # ── Generate OD pairs ────────────────────────────────────────────────────
    print("\nGenerating OD pairs...")
    zones      = auto_detect_zones(G, n_zones=8)
    zone_nodes = build_zone_node_cache(G, zones)
    od_pairs   = sample_od_pairs(G, zone_nodes, zones,
                                  n=50 * len(EVAL_MODES) * len(EVAL_TODS))
    print(f"Generated {len(od_pairs)} OD pairs across {len(zones)} zones")

    # ── Filter ───────────────────────────────────────────────────────────────
    queries = od_pairs
    if args.tod and args.tod != "all":
        queries = [q for q in queries if q.tod == args.tod]
        print(f"Filtered to TOD='{args.tod}': {len(queries)} queries")
    if args.dry_run:
        queries = queries[:10]
        print(f"DRY RUN: {len(queries)} queries only")

    # Map queries to tuples for multiprocessing
    q_tuples = []
    for i, q in enumerate(queries):
        q_tuples.append((i, q.src_node, q.tgt_node, q.mode, q.tod, q.src_zone, q.tgt_zone, q.dist_m))

    print(f"\nRunning B1 + NAMOA* + TSA-NAMOA* on {len(queries)} queries with {args.workers} workers...\n")

    # Start pool
    pool = multiprocessing.Pool(processes=args.workers, initializer=init_worker, initargs=(graph_path,))

    results        = []
    saturation_log = []
    fallback_count = 0
    errors         = 0

    try:
        start_time = time.perf_counter()
        out_path = os.path.join(_ROOT, args.output)
        
        for idx, row in enumerate(pool.imap(evaluate_single_query, q_tuples)):
            if "error" in row:
                errors += 1
                print(f"  [{idx+1}/{len(queries)}] Error in query {row['query_id']}: {row['error']}")
            else:
                results.append(row)
                saturation_log.append({
                    "query_id": row["query_id"],
                    "mode": row["mode"],
                    "tod": row["tod"],
                    "sigma": row["sigma"],
                    "fallback": row["fallback_triggered"],
                    "pareto_before": row["pareto_before_fallback"],
                    "pareto_after": row["pareto_after_fallback"],
                })
                if row["fallback_triggered"]:
                    fallback_count += 1
            
            if (idx + 1) % 50 == 0 or args.dry_run:
                fb_rate = fallback_count / max(len(results), 1) * 100
                elapsed = time.perf_counter() - start_time
                avg_time = elapsed / (idx + 1)
                est_rem = avg_time * (len(queries) - (idx + 1))
                print(f"  [{idx+1}/{len(queries)}] Fallbacks: {fallback_count} "
                      f"({fb_rate:.1f}%) | Errors: {errors} | Elapsed: {elapsed:.1f}s | Est. Remaining: {est_rem:.1f}s")
                
                # Checkpoint save
                with open(out_path, "w") as f:
                    json.dump(results, f, indent=2)
    except KeyboardInterrupt:
        print("\nEvaluation interrupted by user.")
    finally:
        pool.close()
        pool.join()

    # Save final
    with open(out_path, "w") as f:
        json.dump(results, f, indent=2)
    print(f"\nTSA results saved: {out_path} ({len(results)} queries)")

    sat_path = os.path.join(_ROOT, "data/tsa_saturation_analysis.json")
    with open(sat_path, "w") as f:
        json.dump(saturation_log, f, indent=2)
    print(f"Saturation log saved: {sat_path}")

    # ── Summary ───────────────────────────────────────────────────────────────
    print("\n" + "=" * 65)
    print("TSA-NAMOA* HEAD-TO-HEAD SUMMARY")
    print("(All algorithms on IDENTICAL OD pairs -- no matching error)")
    print("=" * 65)

    def mean(xs): return sum(xs)/len(xs) if xs else 0.0

    print(f"\n{'TOD':<10} {'n':>4}  {'NAMOA* gain':>12}  {'TSA gain':>10}  {'TSA-NAMOA* delta':>16}  {'Fallbacks':>10}  {'Avg sigma':>10}")
    print("-" * 75)

    for tod_name in ["day", "twilight", "night"]:
        rows = [r for r in results if r["tod"] == tod_name]
        if not rows: continue
        ng  = [r["namoa_gain_pct"]    for r in rows]
        tg  = [r["tsa_gain_pct"]      for r in rows]
        vn  = [r["tsa_vs_namoa_pct"]  for r in rows]
        sig = [r["sigma"]             for r in rows]
        fbs = sum(1 for r in rows if r["fallback_triggered"])
        print(f"{tod_name.upper():<10} {len(rows):>4}  "
              f"{mean(ng):>+11.2f}%  {mean(tg):>+9.2f}%  "
              f"{mean(vn):>+15.2f}%  {fbs:>7}/{len(rows)}  "
              f"{mean(sig):>10.3f}")

    print("-" * 75)
    all_ng = [r["namoa_gain_pct"]   for r in results]
    all_tg = [r["tsa_gain_pct"]     for r in results]
    all_vn = [r["tsa_vs_namoa_pct"] for r in results]
    all_fb = sum(1 for r in results if r["fallback_triggered"])
    all_sg = [r["sigma"] for r in results]
    print(f"{'OVERALL':<10} {len(results):>4}  "
          f"{mean(all_ng):>+11.2f}%  {mean(all_tg):>+9.2f}%  "
          f"{mean(all_vn):>+15.2f}%  {all_fb:>7}/{len(results)}  "
          f"{mean(all_sg):>10.3f}")

    print()
    print("By mode:")
    for m in EVAL_MODES:
        rows = [r for r in results if r["mode"] == m]
        ng   = [r["namoa_gain_pct"] for r in rows]
        tg   = [r["tsa_gain_pct"]   for r in rows]
        if rows:
            print(f"  {m:<14}: NAMOA* {mean(ng):+.2f}% | TSA {mean(tg):+.2f}%")

    namoa_lat = mean([r["namoa_latency_s"] for r in results])
    tsa_lat   = mean([r["tsa_latency_s"]   for r in results])
    print(f"\nAvg latency: NAMOA* = {namoa_lat:.3f}s | TSA = {tsa_lat:.3f}s (+{tsa_lat-namoa_lat:.3f}s overhead)")
    print(f"Errors: {errors} | Total fallbacks: {all_fb} ({all_fb/max(len(results),1)*100:.1f}%)")

    print("\n" + "=" * 65)
    print("NEXT: python scripts/tsa_wilcoxon.py")
    print("=" * 65)

if __name__ == "__main__":
    main()

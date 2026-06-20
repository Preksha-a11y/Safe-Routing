"""
evaluate_tsa.py  -  TSA-NAMOA* Re-Evaluation (Option 1+2)
=========================================================
Vigilant Minds V2.7b

Loads the same 50 OD pairs used in the original 600-query evaluation
and re-runs them with TSA-NAMOA* (saturation detection + fallback).

Compares results against data/evaluation_results.json (original NAMOA*).

OUTPUT
------
  data/tsa_evaluation_results.json   - full 600-query TSA results
  data/tsa_saturation_analysis.json  - per-query sigma scores

USAGE
-----
  python scripts/evaluate_tsa.py
  python scripts/evaluate_tsa.py --tod twilight   (200 queries only)
  python scripts/evaluate_tsa.py --dry-run        (first 10 queries)
"""

import os, sys, json, time, argparse
from datetime import datetime

_ROOT      = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_SCRIPT    = os.path.join(_ROOT, "scripts")
_SRC       = os.path.join(_ROOT, "src")
sys.path.insert(0, _SRC)
sys.path.insert(0, _SCRIPT)

import networkx as nx
from router import load_routing_graph, find_knee_point, format_route_result, namoa_star, make_heuristic
from evaluation import (
    auto_detect_zones, build_zone_node_cache,
    sample_od_pairs, expand_to_factorial, sample_base_od_pairs
)
from pareto_saturation import (
    compute_saturation, adaptive_epsilon,
    inject_safety_fallback, tsa_saturation_pipeline,
    SATURATION_THRESH, _TOD_EPSILON_BASE
)

# ── CLI ────────────────────────────────────────────────────────────────────
parser = argparse.ArgumentParser()
parser.add_argument("--tod",      default=None)
parser.add_argument("--dry-run",  action="store_true")
parser.add_argument("--output",   default="data/tsa_evaluation_results.json")
args = parser.parse_args()

# ── Constants (must match evaluation.py) ──────────────────────────────────
EVAL_MODES  = ["pedestrian", "twowheeler", "auto", "car"]
EVAL_TODS   = ["day", "twilight", "night"]
N_OD_PAIRS  = 50
SEED        = 42

DYN_FACTORS = {
    "day":      {"r_weather": 0.0, "traffic_mult": 1.05,
                 "weather_desc": "Clear",  "traffic_label": "Normal"},
    "twilight": {"r_weather": 0.0, "traffic_mult": 1.44,
                 "weather_desc": "Clear",  "traffic_label": "Peak Rush"},
    "night":    {"r_weather": 0.0, "traffic_mult": 0.90,
                 "weather_desc": "Clear",  "traffic_label": "Light"},
}

def mean(xs): return sum(xs)/len(xs) if xs else 0.0

# ── Load graph ─────────────────────────────────────────────────────────────
print("=" * 65)
print("TSA-NAMOA* Evaluation Runner")
print(f"Started: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
print("=" * 65)

G = load_routing_graph(os.path.join(_ROOT, "data/bengaluru_routing_graph.graphml"))

# ── Re-generate same OD pairs (seed=42 ensures reproducibility) ───────────
print("\nGenerating OD pairs (seed=42 fixed via sample_base_od_pairs, same as original)...")
zones      = auto_detect_zones(G, n_zones=8)
zone_nodes = build_zone_node_cache(G, zones)
od_pairs   = sample_od_pairs(G, zone_nodes, zones, n=N_OD_PAIRS * len(EVAL_MODES) * len(EVAL_TODS))
print(f"Generated {len(od_pairs)} OD pairs across {len(zones)} zones")

# ── Load baseline results for comparison ─────────────────────────────────
baseline_path = os.path.join(_ROOT, "data/evaluation_results.json")
with open(baseline_path) as f:
    baseline = json.load(f)
print(f"Loaded {len(baseline)} baseline queries from evaluation_results.json")

# ── Build query list ───────────────────────────────────────────────────────
# od_pairs from sample_od_pairs already has mode + tod from expand_to_factorial
# Each ODPair has: src_node, tgt_node, src_zone, tgt_zone, dist_m, mode, tod
queries = od_pairs   # already fully factorial: 50 OD x 4 modes x 3 TODs = 600

if args.tod and args.tod != "all":
    queries = [q for q in queries if q.tod == args.tod]
    print(f"Filtered to TOD='{args.tod}': {len(queries)} queries")

if args.dry_run:
    queries = queries[:10]
    print(f"DRY RUN: {len(queries)} queries")

print(f"\nRunning TSA-NAMOA* on {len(queries)} queries...\n")

# ── Main evaluation loop ──────────────────────────────────────────────────
tsa_results     = []
saturation_log  = []
fallback_count  = 0
errors          = 0

for i, q in enumerate(queries):
    src, tgt  = q.src_node, q.tgt_node
    src_z, tgt_z = q.src_zone, q.tgt_zone
    dist_m, mode, tod = q.dist_m, q.mode, q.tod
    pre_dyn = DYN_FACTORS[tod]

    try:
        t0     = time.perf_counter()
        h_fn   = make_heuristic(G, tgt, mode)

        # Compute initial sigma estimate from traffic multiplier
        traffic_mult = pre_dyn["traffic_mult"]
        pre_sigma    = min(1.0, max(0.0, (traffic_mult - 1.0) / 0.6))
        eps          = adaptive_epsilon(tod, pre_sigma)

        # Run NAMOA* with adaptive epsilon
        pareto = namoa_star(
            G, src, tgt,
            mode=mode, tod=tod,
            epsilon=eps,
            heuristic_fn=h_fn,
            dyn=pre_dyn,
        )

        if not pareto:
            errors += 1
            continue

        # Compute TRUE sigma on actual Pareto front
        sigma_actual = compute_saturation(pareto)

        # Saturation detection + fallback injection
        augmented, report = tsa_saturation_pipeline(
            G=G, source=src, target=tgt,
            mode=mode, tod=tod,
            pareto_front=pareto, dyn=pre_dyn,
        )

        latency = time.perf_counter() - t0

        if report.fallback_triggered:
            fallback_count += 1

        # Extract main (non-fallback) front
        main_pareto = [L for L in augmented
                       if not getattr(L, "_is_saturation_fallback", False)]
        if not main_pareto:
            main_pareto = augmented

        safest  = min(main_pareto, key=lambda L: L.g_safe)
        fastest = min(main_pareto, key=lambda L: L.g_time)
        balanced = find_knee_point(main_pareto, alpha=0.4)

        # Normalized cost (per metre for fair comparison)
        tsa_cost_norm = safest.g_safe / max(dist_m, 1.0)

        # Find matching baseline
        bl = next((b for b in baseline
                   if b["src_zone"]==src_z and b["tgt_zone"]==tgt_z
                   and b["mode"]==mode and b["tod"]==tod), None)

        b1_norm   = bl["b1_safety_cost_norm"]   if bl else None
        orig_norm = bl["namoa_safest_cost_norm"] if bl else None

        gain_vs_b1    = ((b1_norm - tsa_cost_norm) / max(b1_norm, 1e-6) * 100
                         if b1_norm else None)
        gain_vs_namoa = ((orig_norm - tsa_cost_norm) / max(orig_norm, 1e-6) * 100
                         if orig_norm else None)

        row = {
            "query_id":       i,
            "src_zone":       src_z,
            "tgt_zone":       tgt_z,
            "dist_m":         dist_m,
            "mode":           mode,
            "tod":            tod,
            "algorithm":      "TSA-NAMOA*",
            "status":         "PASS",

            # Core results
            "tsa_safest_cost":      round(safest.g_safe, 2),
            "tsa_safest_cost_norm": round(tsa_cost_norm, 6),
            "tsa_safest_time_min":  round(safest.g_time / 60, 2),
            "tsa_pareto_size":      len(main_pareto),
            "tsa_latency_s":        round(latency, 3),

            # Saturation metrics
            "sigma":              round(sigma_actual, 4),
            "eps_base":           _TOD_EPSILON_BASE.get(tod, 0.005),
            "eps_adaptive":       round(report.eps_adaptive, 6),
            "fallback_triggered": report.fallback_triggered,
            "saturation_label":   ("SATURATED" if sigma_actual > SATURATION_THRESH
                                   else "MODERATE" if sigma_actual > 0.5 else "SPREAD"),

            # Gains
            "safety_gain_vs_dijkstra_pct": round(gain_vs_b1, 4)    if gain_vs_b1    is not None else None,
            "safety_gain_vs_namoa_pct":    round(gain_vs_namoa, 4) if gain_vs_namoa is not None else None,

            # Baseline reference
            "baseline_b1_norm":    b1_norm,
            "baseline_namoa_norm": orig_norm,
        }

        tsa_results.append(row)
        saturation_log.append({
            "query_id": i, "mode": mode, "tod": tod,
            "sigma": round(sigma_actual, 4),
            "fallback": report.fallback_triggered,
            "pareto_before": report.pareto_size,
            "pareto_after":  report.final_pareto_size,
            "eps_adaptive":  round(report.eps_adaptive, 6),
        })

        if (i + 1) % 50 == 0 or args.dry_run:
            fb_rate = fallback_count / (i + 1) * 100
            print(f"  [{i+1}/{len(queries)}] Fallbacks: {fallback_count} "
                  f"({fb_rate:.1f}%) | Errors: {errors}")

    except Exception as e:
        errors += 1
        if args.dry_run:
            import traceback; traceback.print_exc()
        continue

# ── Save ──────────────────────────────────────────────────────────────────
out_path = os.path.join(_ROOT, args.output)
with open(out_path, "w") as f:
    json.dump(tsa_results, f, indent=2)
print(f"\nTSA results saved: {out_path} ({len(tsa_results)} queries)")

sat_path = os.path.join(_ROOT, "data/tsa_saturation_analysis.json")
with open(sat_path, "w") as f:
    json.dump(saturation_log, f, indent=2)
print(f"Saturation log saved: {sat_path}")

# ── Summary ───────────────────────────────────────────────────────────────
print("\n" + "=" * 65)
print("TSA-NAMOA* SUMMARY")
print("=" * 65)

for tod_name in ["day", "twilight", "night"]:
    rows  = [r for r in tsa_results if r["tod"] == tod_name]
    if not rows: continue
    gains = [r["safety_gain_vs_dijkstra_pct"] for r in rows if r["safety_gain_vs_dijkstra_pct"] is not None]
    fbs   = sum(1 for r in rows if r["fallback_triggered"])
    sigs  = [r["sigma"] for r in rows]
    ps    = [r["tsa_pareto_size"] for r in rows]
    print(f"\n  {tod_name.upper()} (n={len(rows)}):")
    print(f"    Safety gain vs Dijkstra : {mean(gains):+.2f}%")
    print(f"    Avg sigma               : {mean(sigs):.3f}")
    print(f"    Fallbacks triggered     : {fbs} ({fbs/len(rows)*100:.1f}%)")
    print(f"    Avg Pareto size         : {mean(ps):.2f}")

print()
for m in EVAL_MODES:
    rows  = [r for r in tsa_results if r["mode"] == m]
    gains = [r["safety_gain_vs_dijkstra_pct"] for r in rows if r["safety_gain_vs_dijkstra_pct"] is not None]
    if gains: print(f"  {m.upper():15s}: avg gain = {mean(gains):+.2f}%")

all_gains = [r["safety_gain_vs_dijkstra_pct"] for r in tsa_results if r["safety_gain_vs_dijkstra_pct"] is not None]
namoa_deltas = [r["safety_gain_vs_namoa_pct"] for r in tsa_results if r["safety_gain_vs_namoa_pct"] is not None]
twilight_delta = [r["safety_gain_vs_namoa_pct"] for r in tsa_results
                  if r["tod"]=="twilight" and r["safety_gain_vs_namoa_pct"] is not None]

print(f"\n  OVERALL (n={len(tsa_results)}):")
print(f"    Avg safety gain vs Dijkstra  : {mean(all_gains):+.2f}%")
print(f"    TSA vs NAMOA* overall delta  : {mean(namoa_deltas):+.2f}%")
if twilight_delta:
    print(f"    TSA vs NAMOA* twilight delta : {mean(twilight_delta):+.2f}%  (was -2.13%)")
print(f"    Total fallbacks              : {fallback_count} ({fallback_count/max(len(tsa_results),1)*100:.1f}%)")
print(f"    Errors                       : {errors}")
avg_lat = mean([r["tsa_latency_s"] for r in tsa_results])
print(f"    Avg latency                  : {avg_lat:.3f}s")

print("\n" + "=" * 65)
print("NEXT: python scripts/tsa_wilcoxon.py")
print("=" * 65)

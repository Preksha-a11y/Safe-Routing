"""
Deeper analysis of Day 16 evaluation results for the paper.
"""
import json, sys, os
import numpy as np

sys.stdout.reconfigure(encoding='utf-8')

if len(sys.argv) < 2:
    print("Error: No input file specified.", file=sys.stderr)
    print("Usage: python scripts/analyze_results.py <results_json_file>", file=sys.stderr)
    sys.exit(1)

filepath = sys.argv[1]
if not os.path.exists(filepath):
    print(f"Error: File not found: {filepath}", file=sys.stderr)
    sys.exit(1)

with open(filepath, encoding='utf-8') as f:
    results = json.load(f)

# Detect live evaluation results vs paper results
is_live = results and isinstance(results, list) and len(results) > 0 and "tsa_safety_cost" in results[0]

if not is_live:
    # --- Original paper analysis logic ---
    passed = [r for r in results if r.get("status") == "PASS"]
    print(f"Total passed: {len(passed)}/600")
    print()

    # Load summary if exists
    summary = {}
    summary_path = os.path.join(os.path.dirname(filepath), "evaluation_summary.json")
    if os.path.exists(summary_path):
        with open(summary_path, encoding='utf-8') as f:
            summary = json.load(f)

    b1_safe  = [r["b1_safety_cost"]       for r in passed if "b1_safety_cost"  in r]
    b2_safe  = [r.get("b2_safety_cost",0) for r in passed if "b2_safety_cost"  in r]
    ns_safe  = [r["namoa_safest_cost"]    for r in passed if "namoa_safest_cost" in r]
    nb_safe  = [r["namoa_safest_cost"]    for r in passed if "namoa_safest_cost" in r]

    b1_time  = [r["b1_time_min"]            for r in passed if "b1_time_min"  in r]
    nb_time  = [r["namoa_balanced_time_min"]for r in passed if "namoa_balanced_time_min" in r]
    ns_time  = [r["namoa_fastest_time_min"] for r in passed if "namoa_fastest_time_min"  in r]

    pareto   = [r["namoa_pareto_size"]      for r in passed if "namoa_pareto_size" in r]

    def avg(lst): return sum(lst)/len(lst) if lst else 0

    print("=" * 65)
    print("PAPER TABLE -- Mean values across 584 queries")
    print("=" * 65)
    print(f"{'Algorithm':<28} {'Avg Safety':>12} {'Avg Time(min)':>14} {'Latency(s)':>10}")
    print("-" * 65)
    b1_t  = avg([r["b1_time_s"]   for r in passed if "b1_time_s"   in r])
    b2_t  = avg([r.get("b2_time_s",0) for r in passed if "b2_time_s"  in r])
    nb_t  = avg([r["namoa_time_s"] for r in passed if "namoa_time_s" in r])
    print(f"{'B1: Dijkstra':<28} {avg(b1_safe):>12.4f} {avg(b1_time):>14.2f} {b1_t:>10.3f}")
    if b2_safe:
        print(f"{'B2: Safety A*':<28} {avg(b2_safe):>12.4f} {'-':>14} {b2_t:>10.3f}")
    print(f"{'NAMOA* (balanced)':<28} {summary.get('avg_namoa_balanced_cost', avg(nb_safe)):>12.4f} {avg(nb_time):>14.2f} {nb_t:>10.3f}")
    print(f"{'NAMOA* (safest)':<28} {avg(ns_safe):>12.4f} {avg(ns_time):>14.2f} {nb_t:>10.3f}")
    print()

    print("=" * 65)
    print("KEY CLAIMS FOR PAPER")
    print("=" * 65)

    if ns_safe and b1_safe:
        gain_vs_b1 = [(b-n)/b*100 for b,n in zip(b1_safe[:len(ns_safe)], ns_safe)]
        print(f"NAMOA* safest vs B1 Dijkstra:")
        print(f"  Avg safety gain  : +{avg(gain_vs_b1):.2f}%")
        print(f"  Queries safer    : {sum(1 for g in gain_vs_b1 if g>0)}/{len(gain_vs_b1)} ({sum(1 for g in gain_vs_b1 if g>0)/len(gain_vs_b1)*100:.1f}%)")
        print(f"  Max safety gain  : +{max(gain_vs_b1):.2f}%")
        print()

    if nb_time and b1_time:
        overhead = [(n-b)/b*100 for b,n in zip(b1_time[:len(nb_time)], nb_time)]
        print(f"NAMOA* balanced vs B1 (time overhead):")
        print(f"  Avg overhead     : {avg(overhead):+.2f}%")
        print(f"  Queries faster   : {sum(1 for o in overhead if o<0)}/{len(overhead)}")
        print()

    if pareto:
        print(f"Pareto frontier:")
        print(f"  Avg size         : {avg(pareto):.2f} routes")
        print(f"  Max size         : {max(pareto)} routes")
        print(f"  Multi-route (>1) : {sum(1 for p in pareto if p>1)}/{len(pareto)} ({sum(1 for p in pareto if p>1)/len(pareto)*100:.1f}%)")
        print()

    print("=" * 65)
    print("BY TIME PERIOD (new in Day 16!)")
    print("=" * 65)
    for period in ["day", "twilight", "night"]:
        pr = [r for r in passed if r.get("tod","") == period]
        if not pr:
            continue
        pr_gain = [(r["b1_safety_cost"] - r["namoa_safest_cost"]) / r["b1_safety_cost"] * 100
                   for r in pr if "b1_safety_cost" in r and "namoa_safest_cost" in r]
        pr_par  = [r["namoa_pareto_size"] for r in pr if "namoa_pareto_size" in r]
        print(f"  {period.upper():8s}: {len(pr):3d} queries | "
              f"Avg safety gain: {avg(pr_gain):+.2f}% | "
              f"Avg Pareto: {avg(pr_par):.2f}")

    print()
    print("=" * 65)
    print("RUNTIME")
    print("=" * 65)
    namoa_times = [r["namoa_time_s"] for r in passed if "namoa_time_s" in r]
    print(f"  NAMOA* avg latency: {avg(namoa_times):.3f}s")
    print(f"  NAMOA* p95 latency: {sorted(namoa_times)[int(len(namoa_times)*0.95)]:.3f}s")
    print(f"  NAMOA* max latency: {max(namoa_times):.3f}s")

else:
    # --- Live results detailed breakdown analysis ---
    data = results
    total = len(data)
    basename = os.path.basename(filepath)

    b1_safe = [q["b1_safety_cost"] for q in data]
    b2_safe = [q["b2_safety_cost"] for q in data]
    b3_safe = [q["b3_safety_cost_eval_8f"] for q in data]
    tsa_safe = [q["tsa_safety_cost"] for q in data]

    b1_time = [q["b1_time_min"] for q in data]
    b2_time = [q["b2_time_min"] for q in data]
    b3_time = [q["b3_time_min"] for q in data]
    tsa_time = [q["tsa_time_min"] for q in data]

    b1_lat = [0.0 for q in data]
    b2_lat = [q["b2_latency_s"] for q in data]
    b3_lat = [q["b3_latency_s"] for q in data]
    tsa_lat = [q["tsa_latency_s"] for q in data]

    b2_gain = [q["b2_gain_acr_pct"] for q in data]
    b3_gain = [q["b3_gain_acr_pct"] for q in data]
    tsa_gain = [q["tsa_gain_acr_pct"] for q in data]

    b2_pareto = [q["b2_pareto_size"] for q in data]
    b3_pareto = [q["b3_pareto_size"] for q in data]
    tsa_pareto = [q["tsa_pareto_size"] for q in data]

    def get_stats(lst):
        return {
            "avg": np.mean(lst),
            "median": np.median(lst),
            "min": np.min(lst),
            "max": np.max(lst)
        }

    s_b1 = get_stats(b1_safe)
    s_b2 = get_stats(b2_safe)
    s_b3 = get_stats(b3_safe)
    s_tsa = get_stats(tsa_safe)

    t_b1 = get_stats(b1_time)
    t_b2 = get_stats(b2_time)
    t_b3 = get_stats(b3_time)
    t_tsa = get_stats(tsa_time)

    g_b2 = get_stats(b2_gain)
    g_b3 = get_stats(b3_gain)
    g_tsa = get_stats(tsa_gain)

    l_b2 = get_stats(b2_lat)
    l_b3 = get_stats(b3_lat)
    l_tsa = get_stats(tsa_lat)

    p_b2 = get_stats(b2_pareto)
    p_b3 = get_stats(b3_pareto)
    p_tsa = get_stats(tsa_pareto)

    wins_b1 = sum(1 for q in data if q["tsa_safety_cost"] < q["b1_safety_cost"])
    wins_b2 = sum(1 for q in data if q["tsa_safety_cost"] < q["b2_safety_cost"])
    ties_b2 = sum(1 for q in data if q["tsa_safety_cost"] == q["b2_safety_cost"])
    wins_b3 = sum(1 for q in data if q["tsa_safety_cost"] < q["b3_safety_cost_eval_8f"])
    ties_b3 = sum(1 for q in data if q["tsa_safety_cost"] == q["b3_safety_cost_eval_8f"])

    to_b2 = sum(1 for q in data if q["b2_latency_s"] >= 15.0)
    to_b3 = sum(1 for q in data if q["b3_latency_s"] >= 15.0)
    to_tsa = sum(1 for q in data if q["tsa_latency_s"] >= 15.0)

    sc_count = sum(1 for q in data if q.get("short_circuited", False))
    sc_pct = sc_count / total * 100

    sigmas = [q["true_sigma"] for q in data if "true_sigma" in q]

    def dist_lines(pareto_sizes):
        max_size = int(max(pareto_sizes)) if pareto_sizes else 1
        lines = []
        for s in range(1, max_size + 1):
            count = sum(1 for x in pareto_sizes if int(x) == s)
            if count == 0:
                lines.append("")
            else:
                pct = count / total * 100
                hashes = '#' * int(round(pct))
                hash_part = f"  {hashes}" if hashes else ""
                lines.append(f"{s} route(s):{count:>5} queries ({pct:>5.1f}%){hash_part}")
        return "\n".join(lines)

    md = []
    md.append(f"COMPLETE BREAKDOWN — {basename} ({total} queries)")
    md.append("\n---\n")
    md.append("1. AVERAGE ABSOLUTE SAFETY COST (lower = safer)\n")
    md.append("---\n")
    md.append(f"{'Model':<25} {'Avg':>8} {'Median':>13} {'Min':>13} {'Max':>13}")
    md.append(f"{'B1 (Dijkstra)':<25}{s_b1['avg']:>8.2f}{s_b1['median']:>13.2f}{s_b1['min']:>13.2f}{s_b1['max']:>13.2f}")
    md.append(f"{'B2 (Std NAMOA*)':<25}{s_b2['avg']:>8.2f}{s_b2['median']:>13.2f}{s_b2['min']:>13.2f}{s_b2['max']:>13.2f}")
    md.append(f"{'B3 (5F Literature)':<25}{s_b3['avg']:>8.2f}{s_b3['median']:>13.2f}{s_b3['min']:>13.2f}{s_b3['max']:>13.2f}")
    md.append(f"{'CRISP (8F Ours)':<25}{s_tsa['avg']:>8.2f}{s_tsa['median']:>13.2f}{s_tsa['min']:>13.2f}{s_tsa['max']:>13.2f}")

    md.append("\n---\n")
    md.append("2. AVERAGE TRAVEL TIME (minutes) (lower = faster)\n")
    md.append("---\n")
    md.append(f"{'Model':<25} {'Avg':>8} {'Median':>13} {'Min':>13} {'Max':>13}")
    md.append(f"{'B1 (Dijkstra)':<25}{t_b1['avg']:>8.3f}{t_b1['median']:>13.3f}{t_b1['min']:>13.3f}{t_b1['max']:>13.3f}")
    md.append(f"{'B2 (Std NAMOA*)':<25}{t_b2['avg']:>8.3f}{t_b2['median']:>13.3f}{t_b2['min']:>13.3f}{t_b2['max']:>13.3f}")
    md.append(f"{'B3 (5F Literature)':<25}{t_b3['avg']:>8.3f}{t_b3['median']:>13.3f}{t_b3['min']:>13.3f}{t_b3['max']:>13.3f}")
    md.append(f"{'CRISP (8F Ours)':<25}{t_tsa['avg']:>8.3f}{t_tsa['median']:>13.3f}{t_tsa['min']:>13.3f}{t_tsa['max']:>13.3f}")

    md.append("\n---\n")
    md.append("3. SAFETY GAIN vs B1 — Absolute Cost Reduction (ACR %) (higher = better)\n")
    md.append("---\n")
    md.append(f"{'Model':<25} {'Avg':>8} {'Median':>13} {'Min':>13} {'Max':>13}")
    md.append(f"{'B1 (Dijkstra)':<25}{'0.00%':>8}{'0.00%':>13}{'0.00%':>13}{'0.00%':>13}  (baseline)")
    md.append(f"{'B2 (Std NAMOA*)':<25}{g_b2['avg']:>+8.2f}%{g_b2['median']:>+13.2f}%{g_b2['min']:>+13.2f}%{g_b2['max']:>+13.2f}%")
    md.append(f"{'B3 (5F Literature)':<25}{g_b3['avg']:>+8.2f}%{g_b3['median']:>+13.2f}%{g_b3['min']:>+13.2f}%{g_b3['max']:>+13.2f}%")
    md.append(f"{'CRISP (8F Ours)':<25}{g_tsa['avg']:>+8.2f}%{g_tsa['median']:>+13.2f}%{g_tsa['min']:>+13.2f}%{g_tsa['max']:>+13.2f}%")
    md.append(f"\nHead-to-head (CRISP wins in absolute safety cost):")
    md.append(f"CRISP beats B1: {wins_b1}/{total} ({wins_b1/total*100:.1f}%)")
    md.append(f"CRISP beats B2: {wins_b2:>3}/{total} ({wins_b2/total*100:.1f}%)  ties: {ties_b2}")
    md.append(f"CRISP beats B3: {wins_b3:>3}/{total} ({wins_b3/total*100:.1f}%)  ties: {ties_b3}")

    md.append("\n---\n")
    md.append("4. ALGORITHM LATENCY (seconds) (lower = faster)\n")
    md.append("---\n")
    md.append(f"{'Model':<25} {'Avg':>8} {'Median':>13} {'Min':>13} {'Max':>13}")
    md.append(f"{'B1 (Dijkstra)':<25}{'<0.001':>8}{'<0.001':>13}{'<0.001':>13}{'<0.001':>13}  (instant)")
    md.append(f"{'B2 (Std NAMOA*)':<25}{l_b2['avg']:>8.3f}{l_b2['median']:>13.3f}{l_b2['min']:>13.3f}{l_b2['max']:>13.3f}")
    md.append(f"{'B3 (5F Literature)':<25}{l_b3['avg']:>8.3f}{l_b3['median']:>13.3f}{l_b3['min']:>13.3f}{l_b3['max']:>13.3f}")
    md.append(f"{'CRISP (8F Ours)':<25}{l_tsa['avg']:>8.3f}{l_tsa['median']:>13.3f}{l_tsa['min']:>13.3f}{l_tsa['max']:>13.3f}")
    md.append(f"\n15-Second Timeouts:")
    md.append(f"B2 (Std NAMOA*):   {to_b2}/{total} ({to_b2/total*100:.1f}%)")
    md.append(f"B3 (5F Literature):{to_b3}/{total} ({to_b3/total*100:.1f}%)")
    md.append(f"CRISP (8F Ours):   {to_tsa}/{total} ({to_tsa/total*100:.1f}%)")

    md.append("\n---\n")
    md.append("5. AVERAGE PARETO FRONT SIZE (more routes = richer choice for user)\n")
    md.append("---\n")
    md.append(f"{'Model':<25} {'Avg':>4} {'Min':>8} {'Max':>8}")
    md.append(f"{'B1 (Dijkstra)':<25}{'1':>4}{'1':>8}{'1':>8}  (single shortest path)")
    md.append(f"{'B2 (Std NAMOA*)':<25}{p_b2['avg']:>4.2f}{int(p_b2['min']):>8}{int(p_b2['max']):>8}")
    md.append(f"{'B3 (5F Literature)':<25}{p_b3['avg']:>4.2f}{int(p_b3['min']):>8}{int(p_b3['max']):>8}")
    md.append(f"{'CRISP (8F Ours)':<25}{p_tsa['avg']:>4.2f}{int(p_tsa['min']):>8}{int(p_tsa['max']):>8}")
    md.append(f"\nB2 Pareto Size Distribution:\n{dist_lines(b2_pareto)}")
    md.append(f"\nB3 Pareto Size Distribution:\n{dist_lines(b3_pareto)}")
    md.append(f"\nCRISP Pareto Size Distribution:\n{dist_lines(tsa_pareto)}")

    md.append("\n---\n")
    md.append("6. TWIN-PROBE SHORT-CIRCUIT & SIGMA (CRISP-specific)\n")
    md.append("---\n")
    md.append(f"Short-circuited: {sc_count}/{total} ({sc_pct:.1f}%)")
    if sigmas:
        md.append(f"Sigma:  avg={np.mean(sigmas):.4f}  median={np.median(sigmas):.4f}  min={np.min(sigmas):.4f}  max={np.max(sigmas):.4f}")

    print("\n".join(md))

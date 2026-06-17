"""
Deeper analysis of Day 16 evaluation results for the paper.
"""
import json, sys

with open("data/evaluation_results.json") as f:
    results = json.load(f)

with open("data/evaluation_summary.json") as f:
    summary = json.load(f)

passed = [r for r in results if r["status"] == "PASS"]
print(f"Total passed: {len(passed)}/600")
print()

# ── 1. Core numbers ─────────────────────────────────────────────────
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
ns_safe2 = [r["namoa_safest_cost"] for r in passed if "namoa_safest_cost" in r]
nb_safe2 = [r["namoa_safest_cost"] for r in passed if "namoa_safest_cost" in r]
print(f"{'NAMOA* (balanced)':<28} {summary.get('avg_namoa_balanced_cost', avg(nb_safe)):>12.4f} {avg(nb_time):>14.2f} {nb_t:>10.3f}")
print(f"{'NAMOA* (safest)':<28} {avg(ns_safe):>12.4f} {avg(ns_time):>14.2f} {nb_t:>10.3f}")
print()

# ── 2. Key claims ───────────────────────────────────────────────────
print("=" * 65)
print("KEY CLAIMS FOR PAPER")
print("=" * 65)

# Safety gain: NAMOA* safest vs B1
if ns_safe and b1_safe:
    gain_vs_b1 = [(b-n)/b*100 for b,n in zip(b1_safe[:len(ns_safe)], ns_safe)]
    print(f"NAMOA* safest vs B1 Dijkstra:")
    print(f"  Avg safety gain  : +{avg(gain_vs_b1):.2f}%")
    print(f"  Queries safer    : {sum(1 for g in gain_vs_b1 if g>0)}/{len(gain_vs_b1)} ({sum(1 for g in gain_vs_b1 if g>0)/len(gain_vs_b1)*100:.1f}%)")
    print(f"  Max safety gain  : +{max(gain_vs_b1):.2f}%")
    print()

# Time overhead: NAMOA* balanced vs B1
if nb_time and b1_time:
    overhead = [(n-b)/b*100 for b,n in zip(b1_time[:len(nb_time)], nb_time)]
    print(f"NAMOA* balanced vs B1 (time overhead):")
    print(f"  Avg overhead     : {avg(overhead):+.2f}%")
    print(f"  Queries faster   : {sum(1 for o in overhead if o<0)}/{len(overhead)}")
    print()

# Pareto size
if pareto:
    print(f"Pareto frontier:")
    print(f"  Avg size         : {avg(pareto):.2f} routes")
    print(f"  Max size         : {max(pareto)} routes")
    print(f"  Multi-route (>1) : {sum(1 for p in pareto if p>1)}/{len(pareto)} ({sum(1 for p in pareto if p>1)/len(pareto)*100:.1f}%)")
    print()

# ── 3. By time period ───────────────────────────────────────────────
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

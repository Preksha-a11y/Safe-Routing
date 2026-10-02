"""
tsa_wilcoxon.py  —  Wilcoxon Signed-Rank Test for TRISP
=============================================================
TRISP Journal v2.0

Copied from: scripts/tsa_wilcoxon.py (wilcoxon_signed_rank, effect size, table layout)

CRITICAL DIFFERENCE from scripts/tsa_wilcoxon.py:
  The original script used cost_norm (= safety_cost / travel_time_min).
  This script uses RAW ACCUMULATED SAFETY COST (b1_safety_cost, tsa_safety_cost, etc.)
  to avoid conflating two independent objectives.

Runs Wilcoxon signed-rank test comparing:
  1. TRISP vs B1 (Dijkstra)             — overall & per-TOD
  2. TRISP vs B2 (Standard NAMOA*)      — overall & per-TOD
  3. TRISP vs B3 (5F Literature Model)  — overall & per-TOD

INPUT:  data/tsa_live_results_*.json  (21 canonical files, ~4200 queries)
OUTPUT: data_trisp/tsa_wilcoxon_results.json
        Prints paper-ready table
"""

import sys, os, json
sys.stdout.reconfigure(encoding='utf-8')

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(_ROOT, 'scripts_trisp'))

from stat_helpers import (
    load_canonical_results, wilcoxon_signed_rank, wilcoxon_effect_size,
    wilcoxon_z_score, mean, median, significance_stars,
)

# ── Load results ─────────────────────────────────────────────────────────
print("=" * 70)
print("  TRISP Wilcoxon Signed-Rank Test")
print("=" * 70)

queries = load_canonical_results()
if not queries:
    print("ERROR: No canonical result files found in data/.")
    sys.exit(1)

pooled = queries
print(f"  Loaded {len(pooled)} pooled queries")

# ── Define test comparisons ──────────────────────────────────────────────
# Using RAW safety costs (accumulated along path), NOT normalized by time.
#
# For each test: (label, x_key, y_key, tod_filter)
#   x_key = the "better" model's safety cost (lower = safer)
#   y_key = the baseline's safety cost (higher = less safe)
#   We test H0: median(y - x) = 0  (i.e. no difference)
#   Positive W+ means x tends to be lower (safer) than y.

tests = [
    # TRISP vs B1 (Dijkstra)
    ("TRISP vs B1 (all)",       "tsa_safety_cost", "b1_safety_cost",          None),
    ("TRISP vs B1 (day)",       "tsa_safety_cost", "b1_safety_cost",          "day"),
    ("TRISP vs B1 (twilight)",  "tsa_safety_cost", "b1_safety_cost",          "twilight"),
    ("TRISP vs B1 (night)",     "tsa_safety_cost", "b1_safety_cost",          "night"),
    # TRISP vs B2 (Standard NAMOA*)
    ("TRISP vs B2 (all)",       "tsa_safety_cost", "b2_safety_cost",          None),
    ("TRISP vs B2 (day)",       "tsa_safety_cost", "b2_safety_cost",          "day"),
    ("TRISP vs B2 (twilight)",  "tsa_safety_cost", "b2_safety_cost",          "twilight"),
    ("TRISP vs B2 (night)",     "tsa_safety_cost", "b2_safety_cost",          "night"),
    # TRISP vs B3 (5-Factor Literature)
    ("TRISP vs B3 (all)",       "tsa_safety_cost", "b3_safety_cost_eval_8f",  None),
    ("TRISP vs B3 (day)",       "tsa_safety_cost", "b3_safety_cost_eval_8f",  "day"),
    ("TRISP vs B3 (twilight)",  "tsa_safety_cost", "b3_safety_cost_eval_8f",  "twilight"),
    ("TRISP vs B3 (night)",     "tsa_safety_cost", "b3_safety_cost_eval_8f",  "night"),
]

# ── Run tests ─────────────────────────────────────────────────────────────
wilcoxon_results = {"tests": []}

print()
print(f"{'Test':<28} {'W+':>12} {'Z':>8} {'p-val':>10} {'n':>5} {'sig':>5} {'r_eff':>8} {'Interp':>10}")
print("-" * 90)

for label, x_key, y_key, tod_filter in tests:
    rows = pooled if tod_filter is None else [r for r in pooled if r.get("tod") == tod_filter]
    if not rows:
        print(f"{label:<28}  -- no data --")
        continue

    x = [float(r.get(x_key, 0)) for r in rows]
    y = [float(r.get(y_key, 0)) for r in rows]

    W, p, n = wilcoxon_signed_rank(x, y)
    z = wilcoxon_z_score(W, n)
    r_eff = wilcoxon_effect_size(W, n)
    sig = significance_stars(p)

    # Interpret Wilcoxon effect size (Cohen 1988: small=0.1, medium=0.3, large=0.5)
    if r_eff >= 0.5:
        interp = "large"
    elif r_eff >= 0.3:
        interp = "medium"
    elif r_eff >= 0.1:
        interp = "small"
    else:
        interp = "negligible"

    # Mean gain % (how much safer TRISP is vs baseline, using raw cost)
    avg_gain_pct = mean([(yi - xi) / max(yi, 1e-6) * 100 for xi, yi in zip(x, y)])

    print(f"{label:<28} {W:>12.1f} {z:>+8.2f} {p:>10.6f} {n:>5} {sig:>5} {r_eff:>8.4f} {interp:>10}")

    wilcoxon_results["tests"].append({
        "label": label,
        "W_plus": round(W, 1),
        "z_score": round(z, 4),
        "p_value": round(p, 6),
        "n_effective": n,
        "significant_05": p < 0.05,
        "effect_size_r": round(r_eff, 4),
        "effect_interp": interp,
        "mean_gain_pct": round(avg_gain_pct, 4),
        "tod_filter": tod_filter,
        "metric": "raw_safety_cost",
    })

print("-" * 90)
print("Significance: *** p<0.001  ** p<0.01  * p<0.05  ns = not significant")
print("Wilcoxon r :  large ≥ 0.5  medium ≥ 0.3  small ≥ 0.1  negligible < 0.1")

# ── TOD breakdown summary table ──────────────────────────────────────────
print()
print("=" * 70)
print("  PAPER TABLE: TRISP Safety Cost Comparison by TOD")
print("=" * 70)
print(f"{'TOD':<10} {'n':>5}  {'B1 mean':>10} {'B2 mean':>10} {'B3 mean':>10} {'TRISP mean':>10}  {'ACR% vs B1':>10}")
print("-" * 70)

for tod_name in ["day", "twilight", "night"]:
    rows = [r for r in pooled if r.get("tod") == tod_name]
    if not rows:
        continue
    b1_m = mean([float(r.get("b1_safety_cost", 0)) for r in rows])
    b2_m = mean([float(r.get("b2_safety_cost", 0)) for r in rows])
    b3_m = mean([float(r.get("b3_safety_cost_eval_8f", 0)) for r in rows])
    ts_m = mean([float(r.get("tsa_safety_cost", 0)) for r in rows])
    acr  = (b1_m - ts_m) / max(b1_m, 1e-6) * 100
    print(f"{tod_name.upper():<10} {len(rows):>5}  {b1_m:>10.2f} {b2_m:>10.2f} {b3_m:>10.2f} {ts_m:>10.2f}  {acr:>+10.2f}%")

b1_all = mean([float(r.get("b1_safety_cost", 0)) for r in pooled])
b2_all = mean([float(r.get("b2_safety_cost", 0)) for r in pooled])
b3_all = mean([float(r.get("b3_safety_cost_eval_8f", 0)) for r in pooled])
ts_all = mean([float(r.get("tsa_safety_cost", 0)) for r in pooled])
acr_all = (b1_all - ts_all) / max(b1_all, 1e-6) * 100
print("-" * 70)
print(f"{'OVERALL':<10} {len(pooled):>5}  {b1_all:>10.2f} {b2_all:>10.2f} {b3_all:>10.2f} {ts_all:>10.2f}  {acr_all:>+10.2f}%")

# ── Short-circuit stats ──────────────────────────────────────────────────
print()
sc_count = sum(1 for r in pooled if r.get("short_circuited"))
sc_pct = sc_count / len(pooled) * 100 if pooled else 0
print(f"Short-circuit rate: {sc_count}/{len(pooled)} = {sc_pct:.1f}%")

# ── Save ──────────────────────────────────────────────────────────────────
out_dir = os.path.join(_ROOT, "data_trisp")
os.makedirs(out_dir, exist_ok=True)
out_path = os.path.join(out_dir, "tsa_wilcoxon_results.json")
with open(out_path, "w") as f:
    json.dump(wilcoxon_results, f, indent=2)
print(f"\n[OK] Saved results to: {out_path}")
print("=" * 70)

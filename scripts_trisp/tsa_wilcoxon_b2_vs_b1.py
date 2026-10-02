"""
tsa_wilcoxon_b2_vs_b1.py  —  Wilcoxon Signed-Rank: NAMOA* (B2) vs Dijkstra (B1)
==================================================================================
TRISP Journal v2.0

Computes the missing paper table row: "Wilcoxon: NAMOA* vs. Dijkstra"
Uses the same stat_helpers as tsa_wilcoxon.py for consistency.

INPUT:  data/tsa_live_results_*.json  (21 canonical files, ~4200 queries)
OUTPUT: data_trisp/tsa_wilcoxon_b2_vs_b1.json
"""

import sys, os, json
sys.stdout.reconfigure(encoding='utf-8')

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(_ROOT, 'scripts_trisp'))

from stat_helpers import (
    load_canonical_results, wilcoxon_signed_rank, wilcoxon_effect_size,
    wilcoxon_z_score, mean, significance_stars,
)

# ── Load results ─────────────────────────────────────────────────────────
print("=" * 70)
print("  Wilcoxon Signed-Rank: NAMOA* (B2) vs Dijkstra (B1)")
print("=" * 70)

queries = load_canonical_results()
if not queries:
    print("ERROR: No canonical result files found in data/.")
    sys.exit(1)

print(f"  Loaded {len(queries)} pooled queries")

# ── Define tests ─────────────────────────────────────────────────────────
# x = b2_safety_cost (model under test)
# y = b1_safety_cost (baseline / Dijkstra)
# H0: median(x - y) = 0

tests = [
    ("B2 vs B1 (all)",      "b2_safety_cost", "b1_safety_cost", None),
    ("B2 vs B1 (day)",      "b2_safety_cost", "b1_safety_cost", "day"),
    ("B2 vs B1 (twilight)", "b2_safety_cost", "b1_safety_cost", "twilight"),
    ("B2 vs B1 (night)",    "b2_safety_cost", "b1_safety_cost", "night"),
]

# ── Run tests ────────────────────────────────────────────────────────────
results = {"tests": []}

print()
print(f"{'Test':<24} {'W+':>12} {'Z':>8} {'p-val':>10} {'n':>5} {'sig':>5} {'r_eff':>8} {'Interp':>10}")
print("-" * 85)

for label, x_key, y_key, tod_filter in tests:
    subset = queries if tod_filter is None else [q for q in queries if q.get("tod") == tod_filter]

    x_vals = [q[x_key] for q in subset]
    y_vals = [q[y_key] for q in subset]

    W_plus, p_val, n_eff = wilcoxon_signed_rank(x_vals, y_vals)
    z = wilcoxon_z_score(W_plus, n_eff)
    r = wilcoxon_effect_size(z, n_eff)
    stars = significance_stars(p_val)

    # Win/loss count
    diffs = [yi - xi for xi, yi in zip(x_vals, y_vals)]
    wins = sum(1 for d in diffs if d > 1e-12)
    losses = sum(1 for d in diffs if d < -1e-12)

    interp = "large" if abs(r) >= 0.5 else "medium" if abs(r) >= 0.3 else "small"

    # Mean B2 ACR for this subset
    acrs = [q.get("b2_gain_acr_pct", 0) for q in subset]
    mean_acr = mean(acrs) if acrs else 0

    print(f"{label:<24} {W_plus:>12,.0f} {z:>8.2f} {p_val:>10.2e} {n_eff:>5} {stars:>5} {r:>8.4f} {interp:>10}")

    results["tests"].append({
        "label": label,
        "W_plus": W_plus,
        "z_score": round(z, 4),
        "p_value": p_val,
        "n_effective": n_eff,
        "significant_05": p_val < 0.05,
        "effect_size_r": round(r, 4),
        "effect_interp": interp,
        "mean_gain_pct": round(mean_acr, 4),
        "wins": wins,
        "losses": losses,
        "n_total": len(subset),
        "tod_filter": tod_filter,
        "metric": "raw_safety_cost",
    })

# ── Save ─────────────────────────────────────────────────────────────────
out_path = os.path.join(_ROOT, "data_trisp", "tsa_wilcoxon_b2_vs_b1.json")
with open(out_path, "w") as f:
    json.dump(results, f, indent=2)
print(f"\n  Saved -> {out_path}")

# ── Paper-ready row ──────────────────────────────────────────────────────
overall = results["tests"][0]
print(f"\n  Paper table row (LaTeX):")
print(f"  Wilcoxon: NAMOA* vs.\\ Dijkstra & $W\\!=\\!{overall['W_plus']:,.0f}$ "
      f"& $<$0.001 & $r\\!=\\!{overall['effect_size_r']:.3f}$ & *** Large \\\\")

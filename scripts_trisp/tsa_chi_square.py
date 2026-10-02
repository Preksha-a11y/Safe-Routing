"""
tsa_chi_square.py — Chi-Square Goodness-of-Fit Test for TRISP Journal Evaluation.
==================================================================================
Adapted from: scripts/tsa_chi_square.py (re-purposed for pooled 21-file live results)

Tests whether the distribution of TRISP safety gains (ACR%) across the 4,200
queries is non-uniform (5 bins: <0%, 0-1%, 1-2%, 2-3%, >3%).

Input:  data/tsa_live_results_{tod}_{dow}.json (21 files via stat_helpers.load_canonical_results)
Output: data_trisp/tsa_chi_square_results.json
        Prints paper-ready summary table to stdout
"""

import sys
import os
import json
import math

sys.stdout.reconfigure(encoding='utf-8')

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(_ROOT, "scripts_trisp"))

from stat_helpers import (
    load_canonical_results, chi2_cdf_approx, chi2_p_value, normal_cdf, significance_stars
)

DATA_TRISP_DIR = os.path.join(_ROOT, "data_trisp")
OUT_FILE = os.path.join(DATA_TRISP_DIR, "tsa_chi_square_results.json")

GAIN_BINS = [
    ("< 0%", float("-inf"), 0.0),
    ("0-1%", 0.0, 1.0),
    ("1-2%", 1.0, 2.0),
    ("2-3%", 2.0, 3.0),
    ("> 3%", 3.0, float("inf")),
]

def run_safety_gain_uniformity(queries):
    print("\n=== TEST: TRISP Safety-Gain Distribution vs Uniform (5 Bins) ===")

    gains = [float(q.get("tsa_gain_acr_pct", 0.0)) for q in queries if q.get("tsa_gain_acr_pct") is not None]

    if not gains:
        print("  [WARN] No tsa_gain_acr_pct data found.")
        return None

    n = len(gains)
    O = [0] * len(GAIN_BINS)
    for g in gains:
        for i, (_, lo, hi) in enumerate(GAIN_BINS):
            if lo <= g < hi:
                O[i] += 1
                break

    E_each = n / len(GAIN_BINS)
    E = [E_each] * len(GAIN_BINS)

    chi2 = sum((o - e) ** 2 / e for o, e in zip(O, E))
    df = len(GAIN_BINS) - 1
    p_val = chi2_p_value(chi2, df)
    stars = significance_stars(p_val)

    print(f"  {'Bin':<12} {'Observed':>10} {'Expected':>10}")
    print(f"  {'-'*34}")
    for i, (label, _, _) in enumerate(GAIN_BINS):
        print(f"  {label:<12} {O[i]:>10} {E[i]:>10.2f}")
    print(f"  {'-'*34}")
    print(f"  Chi2 statistic    : {chi2:.4f}")
    print(f"  Degrees of freedom: {df}")
    print(f"  p-value           : {p_val:.6f} ({stars})")
    print(f"  Significant       : {'YES -- distribution is non-uniform (p<0.05)' if p_val < 0.05 else 'NO'}")

    return {
        "bins": [label for label, _, _ in GAIN_BINS],
        "observed": O,
        "expected": [E_each] * len(GAIN_BINS),
        "chi2": round(chi2, 4),
        "df": df,
        "p_value": round(p_val, 8),
        "stars": stars,
        "non_uniform_at_0_05": p_val < 0.05,
        "n": n,
    }

def main():
    print("=" * 70)
    print("  TRISP Chi-Square Goodness-of-Fit Analysis")
    print("=" * 70)

    queries = load_canonical_results()
    print(f"  Loaded {len(queries)} pooled queries")

    res = run_safety_gain_uniformity(queries)

    os.makedirs(DATA_TRISP_DIR, exist_ok=True)
    with open(OUT_FILE, "w", encoding="utf-8") as fh:
        json.dump({"safety_gain_uniformity": res}, fh, indent=2)

    print(f"\n[OK] Saved results to: {OUT_FILE}")
    print("=" * 70)

if __name__ == "__main__":
    main()

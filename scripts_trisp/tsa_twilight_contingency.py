"""
tsa_twilight_contingency.py — χ² Twilight Contingency Test for TRISP Journal.
===============================================================================
Tests whether TRISP improves over Dijkstra (B1) significantly more often
than B2 (Std NAMOA*) does during twilight queries.

2×2 contingency table:
              | Improved over B1 | Not improved |
  B2 (NAMOA*) |        a         |      b       |
  TRISP (8F)  |        c         |      d       |

Input:  data/tsa_live_results_twilight_{dow}.json (7 files via stat_helpers)
Output: data_trisp/tsa_twilight_contingency_results.json
        Prints paper-ready summary to stdout
"""

import sys
import os
import json
import math

sys.stdout.reconfigure(encoding='utf-8')

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(_ROOT, "scripts_trisp"))

from stat_helpers import (
    load_canonical_results, chi2_p_value, significance_stars
)

DATA_TRISP_DIR = os.path.join(_ROOT, "data_trisp")
OUT_FILE = os.path.join(DATA_TRISP_DIR, "tsa_twilight_contingency_results.json")


def cramers_v_2x2(chi2_stat, n):
    """Cramér's V for a 2×2 contingency table (min(r,c)-1 = 1)."""
    if n <= 0:
        return float("nan")
    return math.sqrt(chi2_stat / n)


def cramers_v_interp(v):
    """Interpret Cramér's V magnitude (Cohen's conventions for df*=1)."""
    v = abs(v)
    if v < 0.10:
        return "negligible"
    elif v < 0.30:
        return "small"
    elif v < 0.50:
        return "medium"
    else:
        return "large"


def chi2_2x2(a, b, c, d):
    """
    Chi-square statistic for a 2×2 table using the direct formula:
        χ² = N(ad - bc)² / ((a+b)(c+d)(a+c)(b+d))
    """
    N = a + b + c + d
    denom = (a + b) * (c + d) * (a + c) * (b + d)
    if denom == 0:
        return 0.0, N
    chi2 = (N * (a * d - b * c) ** 2) / denom
    return chi2, N


def run_twilight_contingency(queries):
    """Run the twilight contingency test: TRISP vs B2 improvement over B1."""
    # Filter to twilight queries only
    tw_queries = [q for q in queries if q.get("tod") == "twilight"]
    n_tw = len(tw_queries)

    if n_tw == 0:
        print("  [ERROR] No twilight queries found.")
        return None

    print(f"  Twilight queries: {n_tw}")

    # Build 2×2 table
    b2_improved = sum(1 for q in tw_queries
                      if q["b2_safety_cost"] < q["b1_safety_cost"])
    b2_not      = n_tw - b2_improved

    tsa_improved = sum(1 for q in tw_queries
                       if q["tsa_safety_cost"] < q["b1_safety_cost"])
    tsa_not      = n_tw - tsa_improved

    print(f"\n  2×2 Contingency Table:")
    print(f"  {'':20} {'Improved':>10} {'Not Improved':>14} {'Total':>8}")
    print(f"  {'-'*54}")
    print(f"  {'B2 (Std NAMOA*)':20} {b2_improved:>10} {b2_not:>14} {n_tw:>8}")
    print(f"  {'TRISP (8F)':20} {tsa_improved:>10} {tsa_not:>14} {n_tw:>8}")

    # Chi-square
    chi2, N = chi2_2x2(b2_improved, b2_not, tsa_improved, tsa_not)
    df = 1
    p_val = chi2_p_value(chi2, df)
    stars = significance_stars(p_val)

    # Cramér's V
    V = cramers_v_2x2(chi2, N)
    V_interp = cramers_v_interp(V)

    # Improvement rates
    b2_rate  = b2_improved / n_tw * 100
    tsa_rate = tsa_improved / n_tw * 100

    print(f"\n  Results:")
    print(f"  {'χ²(1)':20} = {chi2:.4f}")
    print(f"  {'p-value':20} = {p_val:.8f} ({stars})")
    label_v = "Cramers V"
    print(f"  {label_v:20} = {V:.4f} ({V_interp})")
    print(f"  {'B2 improvement rate':20} = {b2_rate:.1f}%")
    print(f"  {'TRISP improvement rate':20} = {tsa_rate:.1f}%")
    print(f"  {'Δ rate':20} = {tsa_rate - b2_rate:+.1f}%")

    if p_val < 0.05:
        print(f"\n  CONCLUSION: TRISP improves over Dijkstra significantly more"
              f" often than B2 in twilight ({stars}, V={V:.3f} {V_interp}).")
    else:
        print(f"\n  CONCLUSION: No significant difference in twilight improvement"
              f" rates between TRISP and B2 (p={p_val:.4f}).")

    return {
        "twilight_n": n_tw,
        "contingency_table": [[b2_improved, b2_not], [tsa_improved, tsa_not]],
        "b2_improved": b2_improved,
        "b2_not_improved": b2_not,
        "tsa_improved": tsa_improved,
        "tsa_not_improved": tsa_not,
        "b2_improvement_rate_pct": round(b2_rate, 2),
        "tsa_improvement_rate_pct": round(tsa_rate, 2),
        "chi2": round(chi2, 4),
        "df": df,
        "p_value": round(p_val, 8),
        "stars": stars,
        "cramers_v": round(V, 4),
        "cramers_v_interp": V_interp,
        "significant_at_0_05": p_val < 0.05,
    }


def main():
    print("=" * 70)
    print("  TRISP Twilight Contingency χ² Test")
    print("=" * 70)

    queries = load_canonical_results()
    print(f"  Total queries loaded: {len(queries)}")

    result = run_twilight_contingency(queries)

    if result is None:
        print("\n  [FAIL] Could not run test.")
        sys.exit(1)

    os.makedirs(DATA_TRISP_DIR, exist_ok=True)
    with open(OUT_FILE, "w", encoding="utf-8") as fh:
        json.dump(result, fh, indent=2)

    print(f"\n  [OK] Saved results to: {OUT_FILE}")
    print("=" * 70)


if __name__ == "__main__":
    main()

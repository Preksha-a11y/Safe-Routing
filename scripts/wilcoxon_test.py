"""
wilcoxon_test.py  -- Statistical significance of NAMOA* safety gain
Vigilant Minds V2.7b

Tests whether the normalised safety gain of NAMOA* over Dijkstra is
statistically significantly > 0 using the Wilcoxon signed-rank test.

Comparisons run:
  1. Overall (n=600)
  2. By mode: pedestrian, two_wheeler, auto_rickshaw, car  (n=150 each)
  3. By TOD:  day, twilight, night                         (n=200 each)

Output: data/wilcoxon_results.json + paper-ready table printed to stdout
"""

import json, sys
from scipy.stats import wilcoxon, ttest_rel
import numpy as np

DATA = "data/evaluation_results.json"
OUT  = "data/wilcoxon_results.json"

def stars(p):
    if p < 0.001: return "***"
    if p < 0.01:  return "**"
    if p < 0.05:  return "*"
    return "ns"

def run_wilcoxon(records, label):
    """
    Paired Wilcoxon signed-rank test:
      H0: median(namoa_norm - dijkstra_norm) = 0
      H1: median > 0  (one-tailed, NAMOA* is safer)
    Also runs paired t-test for comparison.
    """
    namoa  = np.array([r["namoa_safest_cost_norm"] for r in records])
    dijkstra = np.array([r["b1_safety_cost_norm"]  for r in records])
    diffs  = dijkstra - namoa          # positive = NAMOA* safer

    n        = len(diffs)
    n_pos    = int((diffs > 0).sum())  # queries where NAMOA* is safer
    n_neg    = int((diffs < 0).sum())
    n_zero   = int((diffs == 0).sum())
    mean_diff = float(diffs.mean())
    median_diff = float(np.median(diffs))

    # Wilcoxon test (skip zero-difference pairs automatically)
    if n_pos + n_neg < 2:
        return {"label": label, "n": n, "note": "insufficient non-zero differences"}

    stat, p_two = wilcoxon(diffs, alternative='two-sided')
    _,    p_one = wilcoxon(diffs, alternative='greater')

    # Paired t-test
    t_stat, t_p = ttest_rel(dijkstra, namoa)

    result = {
        "label":        label,
        "n":            n,
        "n_namoa_safer": n_pos,
        "n_dijkstra_safer": n_neg,
        "n_tied":       n_zero,
        "mean_norm_gain":   round(mean_diff, 4),
        "median_norm_gain": round(median_diff, 4),
        "wilcoxon_stat":    round(float(stat), 2),
        "p_two_sided":      float(f"{p_two:.6f}"),
        "p_one_sided":      float(f"{p_one:.6f}"),
        "significance":     stars(p_one),
        "t_stat":           round(float(t_stat), 4),
        "t_p":              float(f"{t_p:.6f}"),
        "conclusion":       "SIGNIFICANT" if p_one < 0.05 else "NOT significant"
    }
    return result

def main():
    print("=" * 65)
    print("Wilcoxon Signed-Rank Test -- Vigilant Minds V2.7b")
    print("H1: NAMOA* normalised safety cost < Dijkstra (one-tailed)")
    print("=" * 65)

    records = json.load(open(DATA, encoding="utf-8"))
    pass_records = [r for r in records if r.get("status") == "PASS"]
    print(f"\nLoaded {len(records)} records | {len(pass_records)} PASS\n")

    results = []

    # 1. Overall
    r = run_wilcoxon(pass_records, "Overall (n=600)")
    results.append(r)

    # 2. By mode
    for mode in ["pedestrian", "two_wheeler", "auto_rickshaw", "car"]:
        sub = [r for r in pass_records if r["mode"] == mode]
        label = f"Mode: {mode.replace('_',' ').title()} (n={len(sub)})"
        results.append(run_wilcoxon(sub, label))

    # 3. By TOD
    for tod in ["day", "twilight", "night"]:
        sub = [r for r in pass_records if r["tod"] == tod]
        label = f"TOD: {tod.title()} (n={len(sub)})"
        results.append(run_wilcoxon(sub, label))

    # Print table
    print(f"{'Subset':<38} {'n':>4}  {'NAMOA safer':>11}  {'Mean gain':>9}  {'W stat':>8}  {'p (1-tail)':>10}  {'Sig':>4}  {'Conclusion'}")
    print("-" * 115)
    for r in results:
        if "note" in r:
            print(f"  {r['label']:<36}  -- {r['note']}")
            continue
        print(
            f"  {r['label']:<36}  "
            f"{r['n']:>4}  "
            f"{r['n_namoa_safer']:>5}/{r['n']:>5}  "
            f"{r['mean_norm_gain']:>+9.4f}  "
            f"{r['wilcoxon_stat']:>8.1f}  "
            f"{r['p_one_sided']:>10.6f}  "
            f"{r['significance']:>4}  "
            f"{r['conclusion']}"
        )

    print("\nSignificance codes: *** p<0.001  ** p<0.01  * p<0.05  ns = not significant")

    # Save
    output = {
        "test": "Wilcoxon signed-rank + paired t-test",
        "hypothesis": "H1: median(Dijkstra_norm_cost - NAMOA*_norm_cost) > 0",
        "metric": "namoa_safest_cost_norm vs b1_safety_cost_norm",
        "results": results
    }
    with open(OUT, "w") as f:
        json.dump(output, f, indent=2)
    print(f"\nSaved -> {OUT}")

if __name__ == "__main__":
    main()

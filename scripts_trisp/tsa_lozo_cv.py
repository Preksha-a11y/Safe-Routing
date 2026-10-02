"""
tsa_lozo_cv.py — Leave-One-Zone-Out (LOZO) Cross-Validation for TRISP Journal.
================================================================================
Adapted from: scripts/tsa_lozo_cv.py (re-purposed for pooled 21-file live results)

For each of 8 zones (z00, z01, z02, z10, z11, z12, z20, z22):
  - Test set : queries where src_zone == zone OR tgt_zone == zone
  - Train set: all other queries
  - Metrics on test set:
      * avg_tsa_gain_acr_pct  (TRISP vs Dijkstra)
      * avg_b2_gain_acr_pct   (B2 vs Dijkstra)
      * avg_b3_gain_acr_pct   (B3 vs Dijkstra)
      * short_circuit_rate    (fraction of queries short-circuited)
      * avg_sigma             (mean saturation)
      * std_tsa_gain_pct      (stability)
      * 95% CI: mean ± 1.96 * sem

Input:  data/tsa_live_results_{tod}_{dow}.json (21 files via stat_helpers.load_canonical_results)
Output: data_trisp/tsa_lozo_results.json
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
    load_canonical_results, mean, std_dev, sem, ci95, overlaps_zero
)

DATA_TRISP_DIR = os.path.join(_ROOT, "data_trisp")
OUT_FILE = os.path.join(DATA_TRISP_DIR, "tsa_lozo_results.json")

ZONES = ["z00", "z01", "z02", "z10", "z11", "z12", "z20", "z22"]

def extract_float(query, *keys):
    for k in keys:
        v = query.get(k)
        if v is not None:
            try:
                return float(v)
            except (TypeError, ValueError):
                pass
    return None

def compute_fold_metrics(test_queries, zone_label):
    n = len(test_queries)

    tsa_gains = []
    b2_gains = []
    b3_gains = []
    sigmas = []
    short_circuits = []

    for q in test_queries:
        tg = extract_float(q, "tsa_gain_acr_pct")
        b2g = extract_float(q, "b2_gain_acr_pct")
        b3g = extract_float(q, "b3_gain_acr_pct")
        sg = extract_float(q, "true_sigma", "sigma")
        sc = q.get("short_circuited", False)

        if tg is not None: tsa_gains.append(tg)
        if b2g is not None: b2_gains.append(b2g)
        if b3g is not None: b3_gains.append(b3g)
        if sg is not None: sigmas.append(sg)
        short_circuits.append(1 if sc else 0)

    avg_tsa = mean(tsa_gains)
    std_tsa = std_dev(tsa_gains, ddof=1) if len(tsa_gains) > 1 else float("nan")
    ci_lo, ci_hi = ci95(tsa_gains) if tsa_gains else (float("nan"), float("nan"))

    return {
        "zone": zone_label,
        "n_test": n,
        "avg_trisp_gain_acr_pct": round(avg_tsa, 4) if not math.isnan(avg_tsa) else None,
        "std_trisp_gain_acr_pct": round(std_tsa, 4) if not math.isnan(std_tsa) else None,
        "ci95_lo": round(ci_lo, 4) if not math.isnan(ci_lo) else None,
        "ci95_hi": round(ci_hi, 4) if not math.isnan(ci_hi) else None,
        "ci_overlaps_zero": overlaps_zero(ci_lo, ci_hi),
        "avg_b2_gain_acr_pct": round(mean(b2_gains), 4) if b2_gains else None,
        "avg_b3_gain_acr_pct": round(mean(b3_gains), 4) if b3_gains else None,
        "short_circuit_rate": round(sum(short_circuits) / max(n, 1), 4),
        "avg_sigma": round(mean(sigmas), 4) if sigmas else None,
    }

def run_lozo(queries):
    print("\n=== TRISP LEAVE-ONE-ZONE-OUT (LOZO) CROSS-VALIDATION ===")
    print(f"  Total pooled queries: {len(queries)}")

    fold_results = []

    for zone in ZONES:
        test = [q for q in queries if str(q.get("src_zone", "")).strip() == zone or str(q.get("tgt_zone", "")).strip() == zone]
        train_n = len(queries) - len(test)

        if len(test) == 0:
            print(f"  Zone {zone}: [SKIP] 0 test queries found")
            fold_results.append({"zone": zone, "n_test": 0, "skipped": True})
            continue

        metrics = compute_fold_metrics(test, zone)
        metrics["n_train"] = train_n
        metrics["skipped"] = False
        fold_results.append(metrics)

    return fold_results

def overall_summary(fold_results):
    valid = [f for f in fold_results if not f.get("skipped", False) and f.get("avg_trisp_gain_acr_pct") is not None]

    if not valid:
        return {"mean_fold_trisp_gain": None, "std_fold_trisp_gain": None}

    gains = [f["avg_trisp_gain_acr_pct"] for f in valid]
    n_overlap = sum(1 for f in valid if f.get("ci_overlaps_zero", True))
    m = mean(gains)
    s = std_dev(gains, ddof=1) if len(gains) > 1 else float("nan")

    return {
        "n_valid_folds": len(valid),
        "mean_fold_trisp_gain": round(m, 4) if not math.isnan(m) else None,
        "std_fold_trisp_gain": round(s, 4) if not math.isnan(s) else None,
        "min_fold_gain": round(min(gains), 4),
        "max_fold_gain": round(max(gains), 4),
        "n_folds_ci_overlaps_zero": n_overlap,
        "all_folds_above_zero": all(g > 0 for g in gains),
        "improvement_is_robust": n_overlap == 0 and all(g > 0 for g in gains),
    }

def print_paper_table(fold_results, summary):
    print("\n" + "=" * 95)
    print("  PAPER-READY TABLE — TRISP LOZO Cross-Validation")
    print("=" * 95)
    hdr = (
        f"  {'Zone':<6} {'N_test':>7} {'TRISP_ACR%':>11} {'Std':>7} "
        f"{'CI_lo':>8} {'CI_hi':>8} {'CI_0?':>6} "
        f"{'B2_ACR%':>9} {'B3_ACR%':>9} {'SC_rate':>8} {'sigma':>7}"
    )
    print(hdr)
    print(f"  {'-'*93}")

    for f in fold_results:
        if f.get("skipped"):
            print(f"  {f['zone']:<6} {'SKIPPED':>86}")
            continue

        def fmt(v, decimals=2):
            if v is None: return "  n/a "
            return f"{v:.{decimals}f}"

        ci_flag = "YES" if f.get("ci_overlaps_zero") else "no"
        print(
            f"  {f['zone']:<6} {f['n_test']:>7} "
            f"{fmt(f.get('avg_trisp_gain_acr_pct')):>11} "
            f"{fmt(f.get('std_trisp_gain_acr_pct')):>7} "
            f"{fmt(f.get('ci95_lo')):>8} "
            f"{fmt(f.get('ci95_hi')):>8} "
            f"{ci_flag:>6} "
            f"{fmt(f.get('avg_b2_gain_acr_pct')):>9} "
            f"{fmt(f.get('avg_b3_gain_acr_pct')):>9} "
            f"{fmt(f.get('short_circuit_rate'), 3):>8} "
            f"{fmt(f.get('avg_sigma')):>7}"
        )

    print(f"  {'-'*93}")

    if summary.get("mean_fold_trisp_gain") is not None:
        print(f"\n  LOZO OVERALL SUMMARY:")
        print(f"    Mean TRISP gain across folds : {summary['mean_fold_trisp_gain']:.4f}%")
        print(f"    Std  TRISP gain across folds : {summary['std_fold_trisp_gain']:.4f}%")
        print(f"    Min fold gain                : {summary['min_fold_gain']:.4f}%")
        print(f"    Max fold gain                : {summary['max_fold_gain']:.4f}%")
        print(f"    Folds where CI includes 0    : {summary['n_folds_ci_overlaps_zero']} / {summary['n_valid_folds']}")
        print(f"    All folds > 0                : {'YES' if summary['all_folds_above_zero'] else 'NO'}")
        print(f"    Robust improvement           : {'YES' if summary['improvement_is_robust'] else 'NO'}")
    print("=" * 95)

def main():
    print("=" * 95)
    print("  TRISP LOZO Cross-Validation Analysis")
    print("=" * 95)

    queries = load_canonical_results()
    print(f"  Loaded {len(queries)} pooled queries")

    fold_results = run_lozo(queries)
    summary = overall_summary(fold_results)

    print_paper_table(fold_results, summary)

    results = {
        "fold_results": fold_results,
        "overall_summary": summary,
        "zones_evaluated": ZONES,
    }

    os.makedirs(DATA_TRISP_DIR, exist_ok=True)
    with open(OUT_FILE, "w", encoding="utf-8") as fh:
        json.dump(results, fh, indent=2)

    print(f"\n[OK] Saved results to: {OUT_FILE}")

if __name__ == "__main__":
    main()

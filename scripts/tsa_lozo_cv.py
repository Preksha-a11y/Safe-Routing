"""
tsa_lozo_cv.py  --  Vigilant Minds V2.7b
Leave-One-Zone-Out (LOZO) cross-validation for TSA-NAMOA*.

For each of 8 zones (z00, z01, z02, z10, z11, z12, z20, z22):
  - Test  set: queries where src_zone == zone OR tgt_zone == zone
  - Train set: all other queries
  - Metrics on test set:
      * avg_tsa_gain_pct      (TSA vs Dijkstra)
      * avg_namoa_gain_pct    (NAMOA* vs Dijkstra)
      * avg_tsa_vs_namoa_pct  (TSA vs NAMOA* delta)
      * fallback_rate         (fraction flagged as fallback)
      * avg_sigma             (mean saturation)
      * std_tsa_gain_pct      (stability)
  - 95% CI: mean +/- 1.96 * std / sqrt(n)

Overall LOZO metrics:
  - Mean/std/min/max of fold TSA gains
  - Whether all fold CIs overlap 0

No scipy -- all math manual.
"""

import sys
sys.stdout.reconfigure(encoding='utf-8')

import os
import json
import math

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

DATA_DIR = os.path.join(_ROOT, "data")
EVAL_FILE = os.path.join(DATA_DIR, "tsa_evaluation_results.json")
OUT_FILE = os.path.join(DATA_DIR, "tsa_lozo_results.json")

ZONES = ["z00", "z01", "z02", "z10", "z11", "z12", "z20", "z22"]


# ---------------------------------------------------------------------------
# Math helpers
# ---------------------------------------------------------------------------

def mean(vals):
    if not vals:
        return float("nan")
    return sum(vals) / len(vals)


def std_dev(vals, ddof=1):
    """Sample std dev (ddof=1) or population (ddof=0)."""
    n = len(vals)
    if n <= ddof:
        return float("nan")
    m = mean(vals)
    variance = sum((v - m) ** 2 for v in vals) / (n - ddof)
    return math.sqrt(variance)


def sem(vals):
    """Standard error of the mean."""
    n = len(vals)
    if n == 0:
        return float("nan")
    s = std_dev(vals, ddof=1)
    if math.isnan(s):
        return float("nan")
    return s / math.sqrt(n)


def ci95(vals):
    """Return (lower, upper) 95% CI using normal approximation."""
    m = mean(vals)
    s = sem(vals)
    if math.isnan(m) or math.isnan(s):
        return (float("nan"), float("nan"))
    return (m - 1.96 * s, m + 1.96 * s)


def overlaps_zero(ci_lo, ci_hi):
    """True if CI includes 0."""
    if math.isnan(ci_lo) or math.isnan(ci_hi):
        return True
    return ci_lo <= 0.0 <= ci_hi


# ---------------------------------------------------------------------------
# Load data
# ---------------------------------------------------------------------------

def load_eval():
    if not os.path.exists(EVAL_FILE):
        print(f"[ERROR] {EVAL_FILE} not found. Aborting.")
        sys.exit(1)
    with open(EVAL_FILE, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    queries = data if isinstance(data, list) else data.get("results", data.get("queries", []))
    if len(queries) < 50:
        print(f"[ERROR] tsa_evaluation_results.json has only {len(queries)} queries (need >= 50).")
        sys.exit(1)
    return queries


def get_zone(query):
    """Return (src_zone, tgt_zone) with fallback keys."""
    src = str(query.get("src_zone", query.get("zone_src", query.get("src", "")))).strip()
    tgt = str(query.get("tgt_zone", query.get("zone_tgt", query.get("tgt", "")))).strip()
    return src, tgt


def extract_float(query, *keys):
    for k in keys:
        v = query.get(k)
        if v is not None:
            try:
                return float(v)
            except (TypeError, ValueError):
                pass
    return None


# ---------------------------------------------------------------------------
# Fold metrics
# ---------------------------------------------------------------------------

def compute_fold_metrics(test_queries, zone_label):
    """Compute all metrics for one LOZO fold."""
    n = len(test_queries)

    tsa_gains = []
    namoa_gains = []
    tsa_vs_namoa = []
    sigmas = []
    fallbacks = []

    for q in test_queries:
        tg = extract_float(q, "tsa_gain_pct", "tsa_safety_gain_pct")
        ng = extract_float(q, "namoa_gain_pct", "namoa_star_gain_pct")
        tn = extract_float(q, "tsa_vs_namoa_pct", "tsa_namoa_delta_pct", "namoa_tsa_delta")
        sg = extract_float(q, "sigma", "saturation")
        fb = q.get("fallback", q.get("is_fallback", 0))

        if tg is not None:
            tsa_gains.append(tg)
        if ng is not None:
            namoa_gains.append(ng)
        if tn is not None:
            tsa_vs_namoa.append(tn)
        if sg is not None:
            sigmas.append(sg)
        try:
            fallbacks.append(1 if (fb is True or int(fb) == 1) else 0)
        except (TypeError, ValueError):
            pass

    avg_tsa = mean(tsa_gains)
    std_tsa = std_dev(tsa_gains, ddof=1) if len(tsa_gains) > 1 else float("nan")
    ci_lo, ci_hi = ci95(tsa_gains) if tsa_gains else (float("nan"), float("nan"))

    return {
        "zone": zone_label,
        "n_test": n,
        "n_tsa_gains": len(tsa_gains),
        "avg_tsa_gain_pct": round(avg_tsa, 4) if not math.isnan(avg_tsa) else None,
        "std_tsa_gain_pct": round(std_tsa, 4) if not math.isnan(std_tsa) else None,
        "ci95_tsa_gain_lo": round(ci_lo, 4) if not math.isnan(ci_lo) else None,
        "ci95_tsa_gain_hi": round(ci_hi, 4) if not math.isnan(ci_hi) else None,
        "ci_overlaps_zero": overlaps_zero(ci_lo, ci_hi),
        "avg_namoa_gain_pct": round(mean(namoa_gains), 4) if namoa_gains else None,
        "avg_tsa_vs_namoa_pct": round(mean(tsa_vs_namoa), 4) if tsa_vs_namoa else None,
        "fallback_rate": round(sum(fallbacks) / len(fallbacks), 4) if fallbacks else None,
        "avg_sigma": round(mean(sigmas), 4) if sigmas else None,
    }


# ---------------------------------------------------------------------------
# LOZO cross-validation loop
# ---------------------------------------------------------------------------

def run_lozo(queries):
    print("\n=== LOZO CROSS-VALIDATION ===")
    print(f"  Total queries: {len(queries)}")

    fold_results = []

    for zone in ZONES:
        test = [q for q in queries
                if get_zone(q)[0] == zone or get_zone(q)[1] == zone]
        # train = rest (not used for metrics but logged)
        train_n = len(queries) - len(test)

        if len(test) == 0:
            print(f"  Zone {zone}: [SKIP] 0 test queries found")
            fold_results.append({
                "zone": zone,
                "n_test": 0,
                "skipped": True,
            })
            continue

        metrics = compute_fold_metrics(test, zone)
        metrics["n_train"] = train_n
        metrics["skipped"] = False
        fold_results.append(metrics)

    return fold_results


# ---------------------------------------------------------------------------
# Overall LOZO summary
# ---------------------------------------------------------------------------

def overall_summary(fold_results):
    valid = [f for f in fold_results if not f.get("skipped", False) and f.get("avg_tsa_gain_pct") is not None]

    if not valid:
        return {
            "mean_fold_tsa_gain": None,
            "std_fold_tsa_gain": None,
            "min_fold_tsa_gain": None,
            "max_fold_tsa_gain": None,
            "n_folds_ci_overlaps_zero": None,
            "all_folds_above_zero": None,
        }

    gains = [f["avg_tsa_gain_pct"] for f in valid]
    n_overlap = sum(1 for f in valid if f.get("ci_overlaps_zero", True))
    m = mean(gains)
    s = std_dev(gains, ddof=1) if len(gains) > 1 else float("nan")

    return {
        "n_valid_folds": len(valid),
        "mean_fold_tsa_gain": round(m, 4) if not math.isnan(m) else None,
        "std_fold_tsa_gain": round(s, 4) if not math.isnan(s) else None,
        "min_fold_tsa_gain": round(min(gains), 4),
        "max_fold_tsa_gain": round(max(gains), 4),
        "n_folds_ci_overlaps_zero": n_overlap,
        "all_folds_above_zero": all(g > 0 for g in gains),
        "improvement_is_robust": n_overlap == 0 and all(g > 0 for g in gains),
    }


# ---------------------------------------------------------------------------
# Print paper-ready table
# ---------------------------------------------------------------------------

def print_paper_table(fold_results, summary):
    print("\n" + "=" * 100)
    print("  PAPER-READY TABLE -- Vigilant Minds V2.7b LOZO Cross-Validation")
    print("=" * 100)
    hdr = (
        f"  {'Zone':<6} {'N_test':>7} {'TSA_gain%':>10} {'Std':>8} "
        f"{'CI_lo':>8} {'CI_hi':>8} {'CI_0?':>6} "
        f"{'NAMOA%':>8} {'T_vs_N%':>8} {'Fallbk':>7} {'sigma':>7}"
    )
    print(hdr)
    print(f"  {'-'*98}")

    for f in fold_results:
        if f.get("skipped"):
            print(f"  {f['zone']:<6} {'SKIPPED':>95}")
            continue

        def fmt(v, decimals=2):
            if v is None:
                return "  n/a "
            return f"{v:.{decimals}f}"

        ci_flag = "YES" if f.get("ci_overlaps_zero") else "no"
        print(
            f"  {f['zone']:<6} {f['n_test']:>7} "
            f"{fmt(f.get('avg_tsa_gain_pct')):>10} "
            f"{fmt(f.get('std_tsa_gain_pct')):>8} "
            f"{fmt(f.get('ci95_tsa_gain_lo')):>8} "
            f"{fmt(f.get('ci95_tsa_gain_hi')):>8} "
            f"{ci_flag:>6} "
            f"{fmt(f.get('avg_namoa_gain_pct')):>8} "
            f"{fmt(f.get('avg_tsa_vs_namoa_pct')):>8} "
            f"{fmt(f.get('fallback_rate'), 3):>7} "
            f"{fmt(f.get('avg_sigma')):>7}"
        )

    print(f"  {'-'*98}")

    if summary.get("mean_fold_tsa_gain") is not None:
        print(f"\n  LOZO OVERALL SUMMARY:")
        print(f"    Mean TSA gain across folds : {summary['mean_fold_tsa_gain']:.4f}%")
        print(f"    Std  TSA gain across folds : {summary['std_fold_tsa_gain']:.4f}%  (stability metric)")
        print(f"    Min fold gain              : {summary['min_fold_tsa_gain']:.4f}%")
        print(f"    Max fold gain              : {summary['max_fold_tsa_gain']:.4f}%")
        print(f"    Folds where CI includes 0  : {summary['n_folds_ci_overlaps_zero']} / {summary['n_valid_folds']}")
        all_positive = summary.get("all_folds_above_zero")
        robust = summary.get("improvement_is_robust")
        print(f"    All folds above 0          : {'YES' if all_positive else 'NO'}")
        print(f"    Improvement robust (no CI0): {'YES -- TSA improvement is consistent across zones' if robust else 'NO -- some folds CI spans 0'}")
    print("=" * 100)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    print("Vigilant Minds V2.7b -- tsa_lozo_cv.py")
    print(f"  Eval file: {EVAL_FILE}")

    queries = load_eval()
    print(f"  Loaded {len(queries)} queries from tsa_evaluation_results.json")

    fold_results = run_lozo(queries)
    summary = overall_summary(fold_results)

    print_paper_table(fold_results, summary)

    results = {
        "fold_results": fold_results,
        "overall_summary": summary,
        "zones_evaluated": ZONES,
    }

    os.makedirs(DATA_DIR, exist_ok=True)
    with open(OUT_FILE, "w", encoding="utf-8") as fh:
        json.dump(results, fh, indent=2)
    print(f"\n[OK] Results saved to {OUT_FILE}")


if __name__ == "__main__":
    main()

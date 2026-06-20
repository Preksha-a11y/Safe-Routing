"""
tsa_pearson.py  --  Vigilant Minds V2.7b
Pearson correlation analysis on TSA-NAMOA* evaluation results.

Correlations computed:
  1. sigma vs tsa_gain_pct
  2. dist_m vs tsa_gain_pct
  3. dist_m vs tsa_vs_namoa_pct
  4. sigma vs tsa_vs_namoa_pct
  5. namoa_gain_pct vs tsa_gain_pct
  6. tsa_latency_s vs dist_m

TOD breakdown for correlations 1 and 4 (day / twilight / night).

No scipy -- Pearson r and t-test p-value implemented manually.
"""

import sys
sys.stdout.reconfigure(encoding='utf-8')

import os
import json
import math

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

DATA_DIR = os.path.join(_ROOT, "data")
EVAL_FILE = os.path.join(DATA_DIR, "tsa_evaluation_results.json")
OUT_FILE = os.path.join(DATA_DIR, "tsa_pearson_results.json")


# ---------------------------------------------------------------------------
# Math helpers (no scipy)
# ---------------------------------------------------------------------------

def pearson_r(xs, ys):
    """
    Compute Pearson r for paired lists xs, ys.
    Returns (r, n).  Returns (nan, n) if std is 0.
    """
    n = len(xs)
    if n < 3:
        return float("nan"), n

    mean_x = sum(xs) / n
    mean_y = sum(ys) / n

    num = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys))
    denom_x = math.sqrt(sum((x - mean_x) ** 2 for x in xs))
    denom_y = math.sqrt(sum((y - mean_y) ** 2 for y in ys))

    if denom_x == 0 or denom_y == 0:
        return float("nan"), n

    r = num / (denom_x * denom_y)
    # Clamp due to floating-point rounding
    r = max(-1.0, min(1.0, r))
    return r, n


def t_stat_from_r(r, n):
    """t = r * sqrt(n-2) / sqrt(1 - r^2), df = n-2."""
    if n <= 2 or math.isnan(r):
        return float("nan"), 0
    denom = 1.0 - r * r
    if denom <= 0:
        return float("inf") if r > 0 else float("-inf"), n - 2
    t = r * math.sqrt(n - 2) / math.sqrt(denom)
    return t, n - 2


def t_cdf_approx(t, df):
    """
    Approximate two-tailed p-value for t-distribution using
    an approximation via the normal distribution (good for df >= 30).
    For small df we use a simple rational approximation.
    """
    if df <= 0 or math.isnan(t):
        return float("nan")
    # Use Hill (1970) approximation for t-CDF
    x = df / (df + t * t)
    # Regularized incomplete beta function approximation
    # For simplicity, use the normal approximation scaled by a df correction
    # z-approximation: good for large df
    t_abs = abs(t)
    # Cornish-Fisher style: approximate using chi2 transform
    # p_one_tail using normal CDF for |t|
    # Better: use the formula z = t * (1 - 1/(4*df))^0.5 for correction
    if df >= 30:
        z = t_abs * math.sqrt(1.0 - 1.0 / (4.0 * df))
        p_one_tail = 1.0 - normal_cdf(z)
    else:
        # Simple rational approximation (Abramowitz & Stegun 26.7.8 variant)
        # p_one_tail ~= normal_cdf(-t_abs) but adjusted
        correction = 1.0 + t_abs ** 2 / df
        z = t_abs / math.sqrt(correction) * math.sqrt(df / (df - 2.0)) if df > 2 else t_abs
        p_one_tail = 1.0 - normal_cdf(z)
    p_two_tail = min(1.0, 2.0 * p_one_tail)
    return p_two_tail


def normal_cdf(z):
    """Standard normal CDF via erf."""
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


def significance_label(p):
    if math.isnan(p):
        return "n/a"
    if p < 0.001:
        return "***"
    if p < 0.01:
        return "**"
    if p < 0.05:
        return "*"
    return "ns"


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


def extract_field(query, *keys):
    """Try multiple key names and return first match as float, or None."""
    for k in keys:
        v = query.get(k)
        if v is not None:
            try:
                return float(v)
            except (TypeError, ValueError):
                pass
    return None


def get_paired(queries, key_x, key_y, alt_x=(), alt_y=()):
    """Extract paired (x, y) where both are non-None."""
    xs, ys = [], []
    for q in queries:
        x = extract_field(q, key_x, *alt_x)
        y = extract_field(q, key_y, *alt_y)
        if x is not None and y is not None:
            xs.append(x)
            ys.append(y)
    return xs, ys


# ---------------------------------------------------------------------------
# Compute single correlation record
# ---------------------------------------------------------------------------

def corr_record(label, xs, ys):
    r, n = pearson_r(xs, ys)
    t, df = t_stat_from_r(r, n)
    p = t_cdf_approx(t, df)
    r2 = r * r if not math.isnan(r) else float("nan")
    return {
        "label": label,
        "n": n,
        "r": round(r, 6) if not math.isnan(r) else None,
        "r2": round(r2, 6) if not math.isnan(r2) else None,
        "t": round(t, 4) if not math.isnan(t) else None,
        "df": df,
        "p_value": round(p, 6) if not math.isnan(p) else None,
        "significance": significance_label(p),
    }


def print_corr_row(rec):
    r_str = f"{rec['r']:.4f}" if rec["r"] is not None else "  n/a "
    r2_str = f"{rec['r2']:.4f}" if rec["r2"] is not None else "  n/a "
    p_str = f"{rec['p_value']:.4f}" if rec["p_value"] is not None else "  n/a "
    print(f"  {rec['label']:<42} {rec['n']:>5} {r_str:>8} {r2_str:>8} {p_str:>10} {rec['significance']:>5}")


# ---------------------------------------------------------------------------
# Main correlations
# ---------------------------------------------------------------------------

CORR_DEFS = [
    # (label, x_key, x_alts, y_key, y_alts)
    ("1. sigma vs tsa_gain_pct",
     "sigma", ("saturation",), "tsa_gain_pct", ("tsa_safety_gain_pct",)),
    ("2. dist_m vs tsa_gain_pct",
     "dist_m", ("distance_m", "dist"), "tsa_gain_pct", ("tsa_safety_gain_pct",)),
    ("3. dist_m vs tsa_vs_namoa_pct",
     "dist_m", ("distance_m", "dist"), "tsa_vs_namoa_pct", ("tsa_namoa_delta_pct", "namoa_tsa_delta")),
    ("4. sigma vs tsa_vs_namoa_pct",
     "sigma", ("saturation",), "tsa_vs_namoa_pct", ("tsa_namoa_delta_pct", "namoa_tsa_delta")),
    ("5. namoa_gain_pct vs tsa_gain_pct",
     "namoa_gain_pct", ("namoa_star_gain_pct",), "tsa_gain_pct", ("tsa_safety_gain_pct",)),
    ("6. tsa_latency_s vs dist_m",
     "tsa_latency_s", ("latency_s", "tsa_latency"), "dist_m", ("distance_m", "dist")),
]

TOD_BREAKDOWN_INDICES = {0, 3}  # correlations 1 and 4 (0-indexed)
TOD_VALUES = ["day", "twilight", "night"]


def run_main_correlations(queries):
    print("\n=== MAIN CORRELATIONS ===")
    print(f"  {'Correlation':<42} {'n':>5} {'r':>8} {'r^2':>8} {'p-value':>10} {'sig':>5}")
    print(f"  {'-'*78}")

    records = []
    for i, (label, xk, xa, yk, ya) in enumerate(CORR_DEFS):
        xs, ys = get_paired(queries, xk, yk, xa, ya)
        rec = corr_record(label, xs, ys)
        records.append(rec)
        print_corr_row(rec)

    print(f"  {'-'*78}")
    print("  sig: *** p<0.001  ** p<0.01  * p<0.05  ns = not significant")
    return records


def run_tod_breakdown(queries):
    print("\n=== TOD BREAKDOWN (Correlations 1 and 4) ===")
    print(f"  {'Correlation / TOD':<50} {'n':>5} {'r':>8} {'p-value':>10} {'sig':>5}")
    print(f"  {'-'*78}")

    records = {}
    for i in TOD_BREAKDOWN_INDICES:
        label, xk, xa, yk, ya = CORR_DEFS[i]
        for tod in TOD_VALUES:
            sub = [q for q in queries
                   if str(q.get("tod", q.get("time_of_day", ""))).lower() == tod]
            xs, ys = get_paired(sub, xk, yk, xa, ya)
            full_label = f"{label} [{tod}]"
            rec = corr_record(full_label, xs, ys)
            print_corr_row(rec)
            records[full_label] = rec
    print(f"  {'-'*78}")
    return records


# ---------------------------------------------------------------------------
# Paper-ready correlation table
# ---------------------------------------------------------------------------

def print_paper_table(main_records, tod_records):
    print("\n" + "=" * 80)
    print("  PAPER-READY TABLE -- Vigilant Minds V2.7b Pearson Correlations")
    print("=" * 80)
    print(f"  {'Variable Pair':<42} {'n':>5} {'r':>8} {'r^2':>8} {'p-value':>10} {'sig':>5}")
    print(f"  {'-'*80}")
    for rec in main_records:
        print_corr_row(rec)
    print(f"\n  -- TOD Breakdown --")
    for rec in tod_records.values():
        print_corr_row(rec)
    print(f"  {'-'*80}")
    print("  sig: *** p<0.001  ** p<0.01  * p<0.05  ns not significant")
    print("=" * 80)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    print("Vigilant Minds V2.7b -- tsa_pearson.py")
    print(f"  Eval file: {EVAL_FILE}")

    queries = load_eval()
    print(f"  Loaded {len(queries)} queries from tsa_evaluation_results.json")

    main_records = run_main_correlations(queries)
    tod_records = run_tod_breakdown(queries)

    print_paper_table(main_records, tod_records)

    results = {
        "main_correlations": main_records,
        "tod_breakdown": {k: v for k, v in tod_records.items()},
    }

    os.makedirs(DATA_DIR, exist_ok=True)
    with open(OUT_FILE, "w", encoding="utf-8") as fh:
        json.dump(results, fh, indent=2)
    print(f"\n[OK] Results saved to {OUT_FILE}")


if __name__ == "__main__":
    main()

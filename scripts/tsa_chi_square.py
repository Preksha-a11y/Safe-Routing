"""
tsa_chi_square.py  --  Vigilant Minds V2.7b
Chi-square goodness-of-fit test on crime prediction vs TSA routing performance.

Tests:
  1. Zone-pair query frequency vs expected from crime density
  2. TSA safety-gain distribution vs uniform (5 bins)
  3. NAMOA* vs TSA improvement contingency on twilight queries (Cramer's V)

No scipy -- all math is manual; normal approximation used for p-values.
"""

import sys
sys.stdout.reconfigure(encoding='utf-8')

import os
import json
import math

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

DATA_DIR = os.path.join(_ROOT, "data")
EVAL_FILE = os.path.join(DATA_DIR, "tsa_evaluation_results.json")
BACKTEST_FILE = os.path.join(DATA_DIR, "backtest_results.json")
OUT_FILE = os.path.join(DATA_DIR, "tsa_chi_square_results.json")


# ---------------------------------------------------------------------------
# Math helpers (no scipy)
# ---------------------------------------------------------------------------

def chi2_cdf_approx(x, k):
    """
    Approximate P(chi2(k) <= x) using the Wilson-Hilferty normal approximation.
    Returns the CDF value (i.e. 1 - p_value = CDF).
    For the p-value of a right-tailed test use 1 - chi2_cdf_approx(x, k).
    """
    if x <= 0:
        return 0.0
    # Wilson-Hilferty transformation
    mu = 1.0 - 2.0 / (9.0 * k)
    sigma = math.sqrt(2.0 / (9.0 * k))
    z = ((x / k) ** (1.0 / 3.0) - mu) / sigma
    return normal_cdf(z)


def normal_cdf(z):
    """Standard normal CDF via erf."""
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


def chi2_p_value(chi2_stat, df):
    """Right-tailed p-value for chi-square test."""
    if df <= 0:
        return float("nan")
    return max(0.0, 1.0 - chi2_cdf_approx(chi2_stat, df))


def cramers_v(chi2_stat, n, r, c):
    """Cramer's V from chi2 statistic."""
    if n == 0:
        return float("nan")
    return math.sqrt(chi2_stat / (n * (min(r, c) - 1))) if min(r, c) > 1 else float("nan")


# ---------------------------------------------------------------------------
# Load data
# ---------------------------------------------------------------------------

def load_json(path):
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def load_eval():
    if not os.path.exists(EVAL_FILE):
        print(f"[ERROR] {EVAL_FILE} not found. Aborting.")
        sys.exit(1)
    data = load_json(EVAL_FILE)
    queries = data if isinstance(data, list) else data.get("results", data.get("queries", []))
    if len(queries) < 50:
        print(f"[ERROR] tsa_evaluation_results.json has only {len(queries)} queries (need >= 50).")
        sys.exit(1)
    return queries


def load_backtest():
    if not os.path.exists(BACKTEST_FILE):
        print(f"[WARNING] {BACKTEST_FILE} not found -- skipping zone-pair chi-square section.")
        return None
    return load_json(BACKTEST_FILE)


# ---------------------------------------------------------------------------
# Test 1: Zone-pair query frequency vs crime-density expected
# ---------------------------------------------------------------------------

def run_zone_pair_test(queries, backtest):
    print("\n=== TEST 1: Zone-pair query frequency vs crime density ===")

    if backtest is None:
        print("  [SKIPPED] backtest_results.json unavailable.")
        return None

    # Extract crime density per zone from backtest
    crime_density = {}
    if isinstance(backtest, dict):
        # Try common keys
        for key in ("zone_crime_density", "crime_density", "zones"):
            if key in backtest:
                raw = backtest[key]
                if isinstance(raw, dict):
                    crime_density = {str(k): float(v) for k, v in raw.items()}
                break
        if not crime_density:
            # Fallback: look for list of zone objects
            for key in ("zone_results", "results"):
                if key in backtest and isinstance(backtest[key], list):
                    for item in backtest[key]:
                        zid = str(item.get("zone_id", item.get("zone", "")))
                        dens = item.get("crime_density", item.get("density", 0.0))
                        if zid:
                            crime_density[zid] = float(dens)
                    break

    if not crime_density:
        print("  [WARNING] Could not extract crime_density from backtest_results.json. Skipping.")
        return None

    # Count observed zone-pair frequencies from evaluation results
    pair_counts = {}
    for q in queries:
        src = str(q.get("src_zone", q.get("zone_src", "")))
        tgt = str(q.get("tgt_zone", q.get("zone_tgt", "")))
        if src and tgt:
            pair = f"{src}->{tgt}"
            pair_counts[pair] = pair_counts.get(pair, 0) + 1

    if not pair_counts:
        print("  [WARNING] No src_zone/tgt_zone fields found in evaluation results. Skipping.")
        return None

    # Build expected distribution: expected[pair] proportional to
    # crime_density[src] * crime_density[tgt]
    zones = sorted(crime_density.keys())
    pair_expected_raw = {}
    for s in zones:
        for t in zones:
            if s != t:
                pair_expected_raw[f"{s}->{t}"] = crime_density[s] * crime_density[t]

    total_raw = sum(pair_expected_raw.values())
    if total_raw == 0:
        print("  [WARNING] Total expected density is 0. Skipping.")
        return None

    n_obs = sum(pair_counts.values())
    expected = {p: (v / total_raw) * n_obs for p, v in pair_expected_raw.items()}

    # Restrict to pairs that appear in either observed or expected (with non-zero expected)
    all_pairs = sorted(set(list(pair_counts.keys()) + list(expected.keys())))
    O = []
    E = []
    for p in all_pairs:
        e = expected.get(p, 0.0)
        o = pair_counts.get(p, 0)
        if e > 0:
            O.append(o)
            E.append(e)

    # Chi-square statistic
    chi2 = sum((o - e) ** 2 / e for o, e in zip(O, E))
    df = len(O) - 1
    p_val = chi2_p_value(chi2, df)

    print(f"  Observed pairs : {len(pair_counts)}")
    print(f"  Expected pairs : {len([e for e in E if e > 0])}")
    print(f"  Chi2 statistic : {chi2:.4f}")
    print(f"  Degrees of freedom: {df}")
    print(f"  p-value        : {p_val:.6f}")
    print(f"  Significant    : {'YES (p<0.05)' if p_val < 0.05 else 'NO'}")

    return {
        "chi2": chi2,
        "df": df,
        "p_value": p_val,
        "n_pairs_observed": len(pair_counts),
        "n_total_queries": n_obs,
        "significant_at_0.05": p_val < 0.05,
    }


# ---------------------------------------------------------------------------
# Test 2: TSA safety-gain distribution vs uniform (5 bins)
# ---------------------------------------------------------------------------

GAIN_BINS = [
    ("< 0%", float("-inf"), 0.0),
    ("0-1%", 0.0, 1.0),
    ("1-2%", 1.0, 2.0),
    ("2-3%", 2.0, 3.0),
    ("> 3%", 3.0, float("inf")),
]


def run_safety_gain_uniformity(queries):
    print("\n=== TEST 2: TSA safety-gain distribution vs uniform ===")

    gains = []
    for q in queries:
        v = q.get("tsa_gain_pct", q.get("tsa_safety_gain_pct", None))
        if v is not None:
            gains.append(float(v))

    if not gains:
        print("  [WARNING] No tsa_gain_pct field found. Skipping.")
        return None

    n = len(gains)
    # Bin observed
    O = [0] * len(GAIN_BINS)
    for g in gains:
        for i, (_, lo, hi) in enumerate(GAIN_BINS):
            if lo <= g < hi:
                O[i] += 1
                break

    E_each = n / len(GAIN_BINS)  # uniform
    E = [E_each] * len(GAIN_BINS)

    chi2 = sum((o - e) ** 2 / e for o, e in zip(O, E))
    df = len(GAIN_BINS) - 1
    p_val = chi2_p_value(chi2, df)

    print(f"  {'Bin':<12} {'Observed':>10} {'Expected':>10}")
    print(f"  {'-'*34}")
    for i, (label, _, _) in enumerate(GAIN_BINS):
        print(f"  {label:<12} {O[i]:>10} {E[i]:>10.2f}")
    print(f"  {'-'*34}")
    print(f"  Chi2 statistic : {chi2:.4f}")
    print(f"  Degrees of freedom: {df}")
    print(f"  p-value        : {p_val:.6f}")
    print(f"  Significant    : {'YES -- distribution is non-uniform (p<0.05)' if p_val < 0.05 else 'NO -- cannot reject uniform'}")

    return {
        "bins": [label for label, _, _ in GAIN_BINS],
        "observed": O,
        "expected": [E_each] * len(GAIN_BINS),
        "chi2": chi2,
        "df": df,
        "p_value": p_val,
        "non_uniform_at_0.05": p_val < 0.05,
        "n": n,
    }


# ---------------------------------------------------------------------------
# Test 3: NAMOA* vs TSA improvement contingency on twilight queries
# ---------------------------------------------------------------------------

def run_twilight_contingency(queries):
    print("\n=== TEST 3: NAMOA* vs TSA improvement -- twilight 2x2 contingency ===")

    twilight = [q for q in queries if str(q.get("tod", q.get("time_of_day", ""))).lower() == "twilight"]

    if len(twilight) < 5:
        print(f"  [WARNING] Only {len(twilight)} twilight queries found (need >= 5). Skipping.")
        return None

    # Contingency: rows = algorithm (NAMOA*, TSA), cols = improved / not improved vs Dijkstra
    # improved = gain_pct > 0
    namoa_improved = 0
    namoa_not = 0
    tsa_improved = 0
    tsa_not = 0

    for q in twilight:
        n_gain = float(q.get("namoa_gain_pct", q.get("namoa_star_gain_pct", 0.0)))
        t_gain = float(q.get("tsa_gain_pct", q.get("tsa_safety_gain_pct", 0.0)))
        if n_gain > 0:
            namoa_improved += 1
        else:
            namoa_not += 1
        if t_gain > 0:
            tsa_improved += 1
        else:
            tsa_not += 1

    # 2x2 table
    # [[namoa_improved, namoa_not], [tsa_improved, tsa_not]]
    table = [[namoa_improved, namoa_not], [tsa_improved, tsa_not]]
    n = namoa_improved + namoa_not + tsa_improved + tsa_not

    row_totals = [sum(row) for row in table]
    col_totals = [table[0][j] + table[1][j] for j in range(2)]

    chi2 = 0.0
    for i in range(2):
        for j in range(2):
            e = row_totals[i] * col_totals[j] / n if n > 0 else 0
            if e > 0:
                chi2 += (table[i][j] - e) ** 2 / e

    df = 1
    p_val = chi2_p_value(chi2, df)
    v = cramers_v(chi2, n, 2, 2)

    print(f"  Twilight queries: {len(twilight)}")
    print(f"  {'Algorithm':<12} {'Improved':>10} {'Not Improved':>14}")
    print(f"  {'-'*38}")
    print(f"  {'NAMOA*':<12} {namoa_improved:>10} {namoa_not:>14}")
    print(f"  {'TSA':<12} {tsa_improved:>10} {tsa_not:>14}")
    print(f"  {'-'*38}")
    print(f"  Chi2 statistic   : {chi2:.4f}")
    print(f"  Degrees of freedom: {df}")
    print(f"  p-value          : {p_val:.6f}")
    print(f"  Cramer's V       : {v:.4f}")
    print(f"  Significant      : {'YES (p<0.05)' if p_val < 0.05 else 'NO'}")

    return {
        "twilight_n": len(twilight),
        "contingency_table": table,
        "namoa_improved": namoa_improved,
        "namoa_not_improved": namoa_not,
        "tsa_improved": tsa_improved,
        "tsa_not_improved": tsa_not,
        "chi2": chi2,
        "df": df,
        "p_value": p_val,
        "cramers_v": v,
        "significant_at_0.05": p_val < 0.05,
    }


# ---------------------------------------------------------------------------
# Paper-ready summary table
# ---------------------------------------------------------------------------

def print_paper_table(r1, r2, r3):
    print("\n" + "=" * 70)
    print("  PAPER-READY SUMMARY TABLE -- Vigilant Minds V2.7b Chi-Square Tests")
    print("=" * 70)
    print(f"  {'Test':<40} {'Chi2':>8} {'df':>4} {'p-value':>10} {'Sig':>5}")
    print(f"  {'-'*70}")

    if r1:
        sig = "*" if r1["significant_at_0.05"] else ""
        print(f"  {'Zone-pair freq vs crime density':<40} "
              f"{r1['chi2']:>8.3f} {r1['df']:>4} {r1['p_value']:>10.4f} {sig:>5}")
    else:
        print(f"  {'Zone-pair freq vs crime density':<40} {'SKIPPED':>24}")

    if r2:
        sig = "*" if r2["non_uniform_at_0.05"] else ""
        print(f"  {'Safety gain distribution vs uniform':<40} "
              f"{r2['chi2']:>8.3f} {r2['df']:>4} {r2['p_value']:>10.4f} {sig:>5}")
    else:
        print(f"  {'Safety gain distribution vs uniform':<40} {'SKIPPED':>24}")

    if r3:
        sig = "*" if r3["significant_at_0.05"] else ""
        print(f"  {'NAMOA*/TSA twilight contingency':<40} "
              f"{r3['chi2']:>8.3f} {r3['df']:>4} {r3['p_value']:>10.4f} {sig:>5}")
        print(f"  {'  Cramer V =':<40} {r3['cramers_v']:>8.4f}")
    else:
        print(f"  {'NAMOA*/TSA twilight contingency':<40} {'SKIPPED':>24}")

    print(f"  {'-'*70}")
    print("  * = significant at p < 0.05 (two-tailed)")
    print("=" * 70)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    print("Vigilant Minds V2.7b -- tsa_chi_square.py")
    print(f"  Eval file    : {EVAL_FILE}")
    print(f"  Backtest file: {BACKTEST_FILE}")

    queries = load_eval()
    print(f"  Loaded {len(queries)} queries from tsa_evaluation_results.json")

    backtest = load_backtest()

    r1 = run_zone_pair_test(queries, backtest)
    r2 = run_safety_gain_uniformity(queries)
    r3 = run_twilight_contingency(queries)

    print_paper_table(r1, r2, r3)

    results = {
        "test1_zone_pair_vs_crime_density": r1,
        "test2_safety_gain_uniformity": r2,
        "test3_twilight_contingency": r3,
    }

    os.makedirs(DATA_DIR, exist_ok=True)
    with open(OUT_FILE, "w", encoding="utf-8") as fh:
        json.dump(results, fh, indent=2)
    print(f"\n[OK] Results saved to {OUT_FILE}")


if __name__ == "__main__":
    main()

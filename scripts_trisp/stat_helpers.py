"""
stat_helpers.py — Shared statistical utility module for TRISP journal evaluation.
==================================================================================
Copied and merged from:
  - scripts/tsa_wilcoxon.py   → wilcoxon_signed_rank(), mean(), median()
  - scripts/tsa_chi_square.py → chi2_cdf_approx(), normal_cdf(), cramers_v(), chi2_p_value()
  - scripts/tsa_lozo_cv.py    → std_dev(), sem(), ci95(), overlaps_zero()

Added new:
  - cliffs_delta(x, y)          → effect size δ ∈ [-1, 1]
  - bootstrap_ci(vals, n_boot)  → 95% CI via percentile bootstrap
  - load_canonical_results()    → loads all 21 canonical tsa_live_results files
  - significance_stars(p)       → '***' / '**' / '*' / 'ns'

No scipy dependency.  All math implemented manually.
Output: imported by other scripts_trisp/ modules (no standalone output).
"""

import math
import os
import json
import random

# ── Path helpers ─────────────────────────────────────────────────────────
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(_ROOT, "data")
DATA_TRISP_DIR = os.path.join(_ROOT, "data_trisp")

# Canonical 21-file set: 7 days × 3 TODs
CANONICAL_DAYS = ["thursday", "friday", "saturday", "sunday", "monday", "tuesday", "wednesday"]
CANONICAL_TODS = ["day", "twilight", "night"]
DOW_ABBR_MAP = {
    "thursday": "thurs",
    "friday": "fri",
    "saturday": "sat",
    "sunday": "sun",
    "monday": "mon",
    "tuesday": "tue",
    "wednesday": "wed",
}


# ═══════════════════════════════════════════════════════════════════════════
# Basic descriptive statistics  (from scripts/tsa_lozo_cv.py)
# ═══════════════════════════════════════════════════════════════════════════

def mean(vals):
    """Arithmetic mean.  Returns NaN for empty list."""
    if not vals:
        return float("nan")
    return sum(vals) / len(vals)


def median(xs):
    """Median value.  Returns NaN for empty list."""
    if not xs:
        return float("nan")
    s = sorted(xs)
    n = len(s)
    return (s[n // 2 - 1] + s[n // 2]) / 2 if n % 2 == 0 else s[n // 2]


def std_dev(vals, ddof=1):
    """Sample standard deviation (ddof=1) or population (ddof=0)."""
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


# ═══════════════════════════════════════════════════════════════════════════
# Normal / Chi-square  (from scripts/tsa_chi_square.py)
# ═══════════════════════════════════════════════════════════════════════════

def normal_cdf(z):
    """Standard normal CDF via erf."""
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


def chi2_cdf_approx(x, k):
    """
    Approximate P(chi2(k) <= x) using the Wilson-Hilferty normal approximation.
    For the p-value of a right-tailed test use  1 - chi2_cdf_approx(x, k).
    """
    if x <= 0:
        return 0.0
    mu = 1.0 - 2.0 / (9.0 * k)
    sigma = math.sqrt(2.0 / (9.0 * k))
    z = ((x / k) ** (1.0 / 3.0) - mu) / sigma
    return normal_cdf(z)


def chi2_p_value(chi2_stat, df):
    """Right-tailed p-value for chi-square test."""
    if df <= 0:
        return float("nan")
    return max(0.0, 1.0 - chi2_cdf_approx(chi2_stat, df))


def cramers_v(chi2_stat, n, r, c):
    """Cramér's V from chi2 statistic."""
    if n == 0:
        return float("nan")
    return math.sqrt(chi2_stat / (n * (min(r, c) - 1))) if min(r, c) > 1 else float("nan")


# ═══════════════════════════════════════════════════════════════════════════
# Wilcoxon signed-rank test  (from scripts/tsa_wilcoxon.py)
# ═══════════════════════════════════════════════════════════════════════════

def wilcoxon_signed_rank(x, y):
    """
    Wilcoxon signed-rank test: H0: median(x - y) = 0.
    Returns: (W_plus, p_two_tail, n_effective, tie_correction).
    Uses normal approximation (valid for n >= 10).
    No scipy required.
    """
    diffs = [xi - yi for xi, yi in zip(x, y)]
    nonzero = [(abs(d), d) for d in diffs if d != 0]
    n = len(nonzero)

    if n == 0:
        return 0.0, 1.0, 0, 0.0

    # Rank the absolute differences
    sorted_nonzero = sorted(nonzero, key=lambda t: t[0])
    ranks = list(range(1, n + 1))

    # Handle ties: average rank
    i = 0
    while i < n:
        j = i
        while j < n and sorted_nonzero[j][0] == sorted_nonzero[i][0]:
            j += 1
        avg_rank = (i + 1 + j) / 2.0
        for k in range(i, j):
            ranks[k] = avg_rank
        i = j

    # W+ = sum of ranks where difference > 0
    W_plus = sum(ranks[k] for k, (_, d) in enumerate(sorted_nonzero) if d > 0)

    # Normal approximation with tie correction (FIX-L)
    # Standard formula: Var(W) = n(n+1)(2n+1)/24
    # Tie correction:   subtract sum_i(t_i^3 - t_i) / 48
    # where t_i is the number of observations in each tied group.
    mu_W = n * (n + 1) / 4.0
    var_W = n * (n + 1) * (2 * n + 1) / 24.0

    # Compute tie correction from the assigned ranks
    tie_correction = 0.0
    i_tc = 0
    while i_tc < n:
        j_tc = i_tc
        while j_tc < n and sorted_nonzero[j_tc][0] == sorted_nonzero[i_tc][0]:
            j_tc += 1
        t_size = j_tc - i_tc
        if t_size > 1:
            tie_correction += (t_size ** 3 - t_size) / 48.0
        i_tc = j_tc

    var_W -= tie_correction
    sigma_W = math.sqrt(max(var_W, 0.0))

    if sigma_W == 0:
        return W_plus, 1.0, n, tie_correction

    z = (W_plus - mu_W) / sigma_W

    # Two-tailed p-value: Abramowitz & Stegun approximation for Phi
    def _phi(t):
        a = abs(t)
        b1, b2, b3, b4, b5 = (0.319381530, -0.356563782, 1.781477937,
                                -1.821255978, 1.330274429)
        p_coeff = 0.2316419
        k = 1.0 / (1.0 + p_coeff * a)
        poly = k * (b1 + k * (b2 + k * (b3 + k * (b4 + k * b5))))
        return math.exp(-0.5 * a * a) / math.sqrt(2 * math.pi) * poly

    p_one_tail = _phi(z)
    p_two_tail = min(1.0, 2 * p_one_tail)

    return W_plus, p_two_tail, n, tie_correction


def wilcoxon_effect_size(W, n, tie_correction=0.0):
    """Effect size r = |Z| / sqrt(N) from Wilcoxon W+ and n.

    FIX-J/L: Now accepts an optional tie_correction term (sum of
    (t_i^3 - t_i)/48 for each tied group) to avoid the mathematical
    ceiling artefact at sqrt(3)/2 ≈ 0.866.

    When all non-zero differences share the same sign, r still
    converges near 0.866 — that is the directional-consistency ceiling,
    NOT a measure of practical magnitude.  Report Cliff's delta for
    magnitude.
    """
    if n <= 0:
        return 0.0
    mu_W = n * (n + 1) / 4.0
    var_W = n * (n + 1) * (2 * n + 1) / 24.0 - tie_correction
    sigma_W = math.sqrt(max(var_W, 0.0))
    if sigma_W == 0:
        return 0.0
    z = abs(W - mu_W) / sigma_W
    return z / math.sqrt(n)


def wilcoxon_z_score(W, n, tie_correction=0.0):
    """Raw Z-score from Wilcoxon W+ and n. More informative than p when p underflows to 0.

    FIX-L: Accepts optional tie_correction (same as wilcoxon_effect_size).
    """
    if n <= 0:
        return 0.0
    mu_W = n * (n + 1) / 4.0
    var_W = n * (n + 1) * (2 * n + 1) / 24.0 - tie_correction
    sigma_W = math.sqrt(max(var_W, 0.0))
    if sigma_W == 0:
        return 0.0
    return (W - mu_W) / sigma_W


# ═══════════════════════════════════════════════════════════════════════════
# Cliff's delta  (NEW)
# ═══════════════════════════════════════════════════════════════════════════

def cliffs_delta(x, y):
    """
    Cliff's delta effect size for distributional comparison (unpaired all-pairs).
    δ = (#(xi > yi) - #(xi < yi)) / (nx * ny)
    Returns: (delta, interpretation_str)
      |δ| < 0.147 → negligible
      |δ| < 0.33  → small
      |δ| < 0.474 → medium
      else         → large

    Note: This is an unpaired distributional metric comparing full cost distributions.
    For paired design, also compute paired difference metrics (e.g. mean and median difference).
    """
    n = 0
    more = 0
    less = 0
    for xi in x:
        for yi in y:
            n += 1
            if xi > yi:
                more += 1
            elif xi < yi:
                less += 1

    if n == 0:
        return 0.0, "negligible"

    delta = (more - less) / n

    ad = abs(delta)
    if ad < 0.147:
        interp = "negligible"
    elif ad < 0.33:
        interp = "small"
    elif ad < 0.474:
        interp = "medium"
    else:
        interp = "large"

    return delta, interp


def paired_difference_stats(x, y):
    """
    Paired effect statistics for matched-query design:
    Computes mean difference, median difference, and percentage reduction.
    """
    diffs = [xi - yi for xi, yi in zip(x, y)]
    if not diffs:
        return {"mean_diff": 0.0, "median_diff": 0.0, "paired_win_rate": 0.0}
    
    sorted_d = sorted(diffs)
    n = len(diffs)
    med = sorted_d[n // 2] if n % 2 != 0 else (sorted_d[n // 2 - 1] + sorted_d[n // 2]) / 2.0
    wins = sum(1 for d in diffs if d > 0)
    
    return {
        "mean_diff": sum(diffs) / n,
        "median_diff": med,
        "paired_win_rate": wins / n,
        "n_pairs": n
    }


# ═══════════════════════════════════════════════════════════════════════════
# Bootstrap CI  (NEW)
# ═══════════════════════════════════════════════════════════════════════════

def bootstrap_ci(vals, n_boot=2000, ci=0.95, seed=42):
    """
    Percentile bootstrap confidence interval.
    Returns: (lower, upper).
    """
    if not vals:
        return (float("nan"), float("nan"))

    rng = random.Random(seed)
    n = len(vals)
    boot_means = []
    for _ in range(n_boot):
        sample = [vals[rng.randint(0, n - 1)] for _ in range(n)]
        boot_means.append(sum(sample) / n)

    boot_means.sort()
    alpha = 1.0 - ci
    lo_idx = int(math.floor(alpha / 2.0 * n_boot))
    hi_idx = int(math.ceil((1.0 - alpha / 2.0) * n_boot)) - 1
    return (boot_means[lo_idx], boot_means[hi_idx])


# ═══════════════════════════════════════════════════════════════════════════
# Display helpers  (NEW)
# ═══════════════════════════════════════════════════════════════════════════

def significance_stars(p):
    """Significance star notation: *** p<0.001, ** p<0.01, * p<0.05, ns otherwise."""
    if p < 0.001:
        return "***"
    if p < 0.01:
        return "**"
    if p < 0.05:
        return "*"
    return "ns"


# ═══════════════════════════════════════════════════════════════════════════
# Data loading  (NEW)
# ═══════════════════════════════════════════════════════════════════════════

def load_canonical_results():
    """
    Load all 21 canonical tsa_live_results_{tod}_{dow}.json or *_f.json files.
    Returns: list of all query dicts (expect ~4200).
    """
    all_queries = []
    loaded_files = []

    for tod in CANONICAL_TODS:
        for dow in CANONICAL_DAYS:
            abbr = DOW_ABBR_MAP.get(dow, dow)
            candidates = [
                f"tsa_live_results_{tod}_{abbr}_f.json",
                f"tsa_live_results_{tod}_{dow}_f.json",
                f"tsa_live_results_{tod}_{dow}.json",
                f"tsa_live_results_{tod}_{abbr}.json",
            ]
            fpath = None
            fname = None
            for cand in candidates:
                p = os.path.join(DATA_DIR, cand)
                if os.path.exists(p):
                    fpath = p
                    fname = cand
                    break

            if not fpath:
                print(f"  [WARN] Missing: {tod}_{dow} (tried: {candidates})")
                continue
            with open(fpath, "r", encoding="utf-8") as f:
                data = json.load(f)
            # Tag each query with its source day-of-week and canonical tod cohort
            for q in data:
                q["_dow"] = dow
                q["_source_file"] = fname
                q["tod"] = tod
            all_queries.extend(data)
            loaded_files.append(fname)

    print(f"  Loaded {len(loaded_files)} files, {len(all_queries)} total queries")
    return all_queries


def load_ablation_results():
    """
    Load ablation results from data_trisp/ if they exist.
    Returns: dict { 'no_cell': [...], 'no_police': [...], 'no_hospital': [...] } or None.
    """
    result = {}
    for variant in ["no_cell", "no_police", "no_hospital"]:
        fpath = os.path.join(DATA_TRISP_DIR, f"ablation_results_{variant}.json")
        if os.path.exists(fpath):
            with open(fpath, "r", encoding="utf-8") as f:
                result[variant] = json.load(f)

    return result if result else None

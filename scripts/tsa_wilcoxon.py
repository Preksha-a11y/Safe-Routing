"""
tsa_wilcoxon.py  -  Wilcoxon Signed-Rank Test for TSA-NAMOA*
=============================================================
Vigilant Minds V2.7b

Runs Wilcoxon signed-rank test comparing:
  1. TSA-NAMOA* vs B1 (Dijkstra)       -- overall significance
  2. TSA-NAMOA* vs NAMOA*              -- improvement significance
  3. TSA-NAMOA* twilight vs NAMOA* twilight  -- twilight fix proof

INPUT:  data/tsa_evaluation_results.json
OUTPUT: data/tsa_wilcoxon_results.json
        Prints paper-ready Table 2 update
"""

import sys, os, json
sys.stdout.reconfigure(encoding='utf-8')

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(_ROOT, 'src'))

# ── Load results ─────────────────────────────────────────────────────────
results_path = os.path.join(_ROOT, 'data', 'tsa_evaluation_results.json')
if not os.path.exists(results_path):
    print("ERROR: data/tsa_evaluation_results.json not found.")
    print("Run: python scripts/evaluate_tsa.py")
    sys.exit(1)

with open(results_path) as f:
    results = json.load(f)

print("=" * 65)
print("TSA-NAMOA* Wilcoxon Signed-Rank Test")
print(f"Loaded {len(results)} query results")
print("=" * 65)

def mean(xs): return sum(xs)/len(xs) if xs else 0.0
def median(xs):
    s = sorted(xs)
    n = len(s)
    return (s[n//2-1]+s[n//2])/2 if n%2==0 else s[n//2]

# ── Wilcoxon implementation ───────────────────────────────────────────────
def wilcoxon_signed_rank(x, y):
    """
    Wilcoxon signed-rank test: H0: median(x-y) = 0
    Returns: (W_statistic, p_value_approx, n_effective)
    Uses normal approximation for n > 10.
    """
    import math

    diffs = [xi - yi for xi, yi in zip(x, y)]
    nonzero = [(abs(d), d) for d in diffs if d != 0]
    n = len(nonzero)

    if n == 0:
        return 0.0, 1.0, 0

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

    # Normal approximation (valid for n >= 10)
    mu_W    = n * (n + 1) / 4.0
    sigma_W = math.sqrt(n * (n + 1) * (2 * n + 1) / 24.0)

    if sigma_W == 0:
        return W_plus, 1.0, n

    z = (W_plus - mu_W) / sigma_W

    # Two-tailed p-value from normal distribution
    # Approximation: p = 2 * Phi(-|z|)
    def phi(t):
        # Abramowitz & Stegun approximation
        a = abs(t)
        b1, b2, b3, b4, b5 = 0.319381530, -0.356563782, 1.781477937, -1.821255978, 1.330274429
        p_coeff = 0.2316419
        k = 1.0 / (1.0 + p_coeff * a)
        poly = k * (b1 + k * (b2 + k * (b3 + k * (b4 + k * b5))))
        return math.exp(-0.5 * a * a) / math.sqrt(2 * math.pi) * poly

    p_one_tail = phi(z)
    p_two_tail = min(1.0, 2 * p_one_tail)

    return W_plus, p_two_tail, n


# ── Run tests ─────────────────────────────────────────────────────────────
tests = [
    # (label, x_key, y_key, filter_tod)
    ("TSA vs Dijkstra (all)",       "tsa_cost_norm",   "b1_cost_norm",    None),
    ("NAMOA* vs Dijkstra (all)",    "namoa_cost_norm", "b1_cost_norm",    None),
    ("TSA vs Dijkstra (twilight)",  "tsa_cost_norm",   "b1_cost_norm",    "twilight"),
    ("NAMOA* vs Dijkstra (twilight)","namoa_cost_norm","b1_cost_norm",    "twilight"),
    ("TSA vs NAMOA* (all)",         "namoa_cost_norm", "tsa_cost_norm",   None),
    ("TSA vs NAMOA* (twilight)",    "namoa_cost_norm", "tsa_cost_norm",   "twilight"),
    ("TSA vs Dijkstra (day)",       "tsa_cost_norm",   "b1_cost_norm",    "day"),
    ("TSA vs Dijkstra (night)",     "tsa_cost_norm",   "b1_cost_norm",    "night"),
]

wilcoxon_results = {}
print()
print(f"{'Test':<38} {'W':>8} {'p-val':>8} {'n':>5} {'sig':>6} {'Effect':>8}")
print("-" * 78)

for label, x_key, y_key, tod_filter in tests:
    rows = results if tod_filter is None else [r for r in results if r['tod'] == tod_filter]
    if not rows:
        continue

    x = [r[x_key] for r in rows]
    y = [r[y_key] for r in rows]

    W, p, n = wilcoxon_signed_rank(x, y)

    sig  = "***" if p < 0.001 else "**" if p < 0.01 else "*" if p < 0.05 else "ns"

    # Effect size r = Z / sqrt(N)
    import math
    mu_W    = n*(n+1)/4
    sigma_W = math.sqrt(n*(n+1)*(2*n+1)/24) if n > 0 else 1
    z       = abs(W - mu_W) / max(sigma_W, 1e-6)
    r_eff   = z / math.sqrt(max(n, 1))

    print(f"{label:<38} {W:>8.1f} {p:>8.4f} {n:>5} {sig:>6} {r_eff:>8.3f}")

    avg_gain = mean([(xi - yi)/max(yi,1e-6)*100 for xi, yi in zip(y, x)])  # lower cost = safer

    wilcoxon_results[label] = {
        "W": round(W, 1),
        "p_value": round(p, 6),
        "n": n,
        "significant_05": p < 0.05,
        "effect_size_r": round(r_eff, 4),
        "mean_gain_pct": round(avg_gain, 4),
        "tod_filter": tod_filter,
    }

print("-" * 78)
print("Significance: *** p<0.001  ** p<0.01  * p<0.05  ns = not significant")

# ── TOD breakdown table (for paper) ───────────────────────────────────────
print()
print("=" * 65)
print("PAPER TABLE: TSA-NAMOA* vs NAMOA* vs Dijkstra")
print("=" * 65)
print(f"{'TOD':<10} {'n':>4}  {'NAMOA*(gain)':>13} {'TSA(gain)':>11} {'TSA delta':>11} {'Fallback%':>11}")
print("-" * 55)

for tod_name in ["day", "twilight", "night"]:
    rows = [r for r in results if r['tod'] == tod_name]
    if not rows: continue
    ng = mean([r['namoa_gain_pct'] for r in rows])
    tg = mean([r['tsa_gain_pct']   for r in rows])
    vn = mean([r['tsa_vs_namoa_pct'] for r in rows])
    fb = sum(1 for r in rows if r['fallback_triggered']) / len(rows) * 100
    print(f"{tod_name.upper():<10} {len(rows):>4}  {ng:>+12.2f}%  {tg:>+10.2f}%  {vn:>+10.2f}%  {fb:>10.1f}%")

all_ng = mean([r['namoa_gain_pct']   for r in results])
all_tg = mean([r['tsa_gain_pct']     for r in results])
all_vn = mean([r['tsa_vs_namoa_pct'] for r in results])
all_fb = sum(1 for r in results if r['fallback_triggered']) / len(results) * 100
print("-" * 55)
print(f"{'OVERALL':<10} {len(results):>4}  {all_ng:>+12.2f}%  {all_tg:>+12.2f}%  {all_vn:>+10.2f}%  {all_fb:>10.1f}%")

# ── Twilight highlight ────────────────────────────────────────────────────
twi = [r for r in results if r['tod'] == 'twilight']
print()
print("KEY RESULT -- Twilight Saturation Fix:")
print(f"  NAMOA* twilight gain : {mean([r['namoa_gain_pct'] for r in twi]):+.2f}%")
print(f"  TSA    twilight gain : {mean([r['tsa_gain_pct']   for r in twi]):+.2f}%")
print(f"  Improvement         : {mean([r['tsa_vs_namoa_pct'] for r in twi]):+.2f}%")
print(f"  Fallback rate       : {sum(1 for r in twi if r['fallback_triggered'])/len(twi)*100:.1f}%")
print(f"  Avg sigma           : {mean([r['sigma'] for r in twi]):.3f}")

# ── Save ──────────────────────────────────────────────────────────────────
out_path = os.path.join(_ROOT, 'data', 'tsa_wilcoxon_results.json')
with open(out_path, 'w') as f:
    json.dump(wilcoxon_results, f, indent=2)
print(f"\nWilcoxon results saved: {out_path}")

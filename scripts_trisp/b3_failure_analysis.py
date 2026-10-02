"""
b3_failure_analysis.py — B3 (5F Literature baseline) failure rate analysis.
==========================================================================
Imports from: scripts_trisp/stat_helpers.py

Identifies queries where B3 produces routes WORSE than Dijkstra (b3_gain_acr_pct < 0).
Confirms TRISP never degrades below Dijkstra (tsa_gain_acr_pct >= 0 always).
Stratifies by TOD and distance bucket.

Input:  data/tsa_live_results_*.json (21 files pooled)
Output: data_trisp/b3_failure_analysis.json
        Prints failure rate table to stdout
"""
import sys
import os
import json

sys.stdout.reconfigure(encoding='utf-8')

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(_ROOT, 'scripts_trisp'))

from stat_helpers import load_canonical_results, mean, std_dev


# ── Helpers ───────────────────────────────────────────────────────────────
def distance_bucket(dist_m):
    """Classify distance into buckets."""
    if dist_m < 2000:
        return '<2km'
    elif dist_m < 5000:
        return '2-5km'
    elif dist_m < 10000:
        return '5-10km'
    else:
        return '>10km'


def analyze_failures(queries, label=""):
    """Compute failure counts and degradation stats."""
    n = len(queries)
    if n == 0:
        return {"label": label, "n": 0, "b3_failures": 0, "trisp_failures": 0,
                "b3_failure_rate": 0, "trisp_failure_rate": 0,
                "b3_avg_degradation": 0, "b3_worst_case": 0}

    b3_acr  = [q.get('b3_gain_acr_pct', 0) for q in queries]
    tsa_acr = [q.get('tsa_gain_acr_pct', 0) for q in queries]

    b3_fails  = [a for a in b3_acr if a < 0]
    tsa_fails = [a for a in tsa_acr if a < 0]

    result = {
        "label": label,
        "n": n,
        "b3_failures": len(b3_fails),
        "b3_failure_rate": round(len(b3_fails) / n * 100, 2),
        "trisp_failures": len(tsa_fails),
        "trisp_failure_rate": round(len(tsa_fails) / n * 100, 2),
    }

    if b3_fails:
        result["b3_avg_degradation"] = round(mean(b3_fails), 4)
        result["b3_worst_case"]      = round(min(b3_fails), 4)
        result["b3_std_degradation"] = round(std_dev(b3_fails), 4)
    else:
        result["b3_avg_degradation"] = 0
        result["b3_worst_case"]      = 0

    return result


# ── Main ──────────────────────────────────────────────────────────────────
def main():
    print("=" * 75)
    print("B3 (5F Literature) Failure Rate Analysis")
    print("=" * 75)

    out_dir = os.path.join(_ROOT, 'data_trisp')
    os.makedirs(out_dir, exist_ok=True)

    queries = load_canonical_results()
    print(f"  Total queries: {len(queries)}")

    # ── Overall ──
    overall = analyze_failures(queries, "Overall")

    # ── By TOD ──
    tod_results = {}
    for tod in ["day", "twilight", "night"]:
        tod_q = [q for q in queries if q.get('tod') == tod]
        tod_results[tod] = analyze_failures(tod_q, f"TOD: {tod.title()}")

    # ── By distance bucket ──
    dist_results = {}
    for bucket in ['<2km', '2-5km', '5-10km', '>10km']:
        bq = [q for q in queries if distance_bucket(q.get('dist_m', 0)) == bucket]
        dist_results[bucket] = analyze_failures(bq, f"Distance: {bucket}")

    # ── Print table ──
    print(f"\n### B3 Failure Rate by TOD")
    print(f"| {'Subset':<20} | {'n':>5} | {'B3 Fails':>9} | {'Rate':>6} | {'Avg Deg':>8} | {'Worst':>8} | {'TRISP Fails':>11} |")
    print(f"|{'-'*22}|{'-'*7}|{'-'*11}|{'-'*8}|{'-'*10}|{'-'*10}|{'-'*13}|")

    for s in [overall] + [tod_results[t] for t in ["day", "twilight", "night"]]:
        print(f"| {s['label']:<20} | {s['n']:>5} | {s['b3_failures']:>9} | {s['b3_failure_rate']:>5.1f}% "
              f"| {s.get('b3_avg_degradation',0):>+7.2f}% | {s.get('b3_worst_case',0):>+7.2f}% "
              f"| {s['trisp_failures']:>11} |")

    print(f"\n### B3 Failure Rate by Distance")
    print(f"| {'Bucket':<20} | {'n':>5} | {'B3 Fails':>9} | {'Rate':>6} | {'Avg Deg':>8} | {'Worst':>8} |")
    print(f"|{'-'*22}|{'-'*7}|{'-'*11}|{'-'*8}|{'-'*10}|{'-'*10}|")

    for bucket in ['<2km', '2-5km', '5-10km', '>10km']:
        s = dist_results[bucket]
        print(f"| {s['label']:<20} | {s['n']:>5} | {s['b3_failures']:>9} | {s['b3_failure_rate']:>5.1f}% "
              f"| {s.get('b3_avg_degradation',0):>+7.2f}% | {s.get('b3_worst_case',0):>+7.2f}% |")

    print(f"\n  KEY FINDING: TRISP failure count = {overall['trisp_failures']} "
          f"({'ZERO — TRISP never degrades below Dijkstra' if overall['trisp_failures'] == 0 else 'UNEXPECTED — investigate'})")

    # ── Save JSON ──
    out_file = os.path.join(out_dir, 'b3_failure_analysis.json')
    with open(out_file, 'w', encoding='utf-8') as f:
        json.dump({
            'overall': overall,
            'by_tod': tod_results,
            'by_distance': dist_results,
        }, f, indent=2)
    print(f"\n[OK] Saved: {out_file}")
    print("=" * 75)


if __name__ == '__main__':
    main()

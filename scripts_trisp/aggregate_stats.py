"""
aggregate_stats.py — Pool and statistically analyse all 4,200 live evaluation queries.
=====================================================================================
Imports from: scripts_trisp/stat_helpers.py

Loads all 21 canonical tsa_live_results_{tod}_{dow}.json files (7 days × 3 TODs × 200 queries).
Computes:
  1. Overall aggregate table (n≈4200): Mean ± 95% CI, Wilcoxon p-value, Cliff's delta
     for B1/B2/B3/TRISP on: safety_cost, travel_time, ACR%, latency
  2. TOD-stratified table (Day/Twilight/Night, n≈1400 each)
  3. If data_trisp/ablation_results_*.json exist: ablation summary with Wilcoxon p-values
  4. Stability table: daily ACR% mean±std across 7 days per TOD
  5. B3 failure count summary

Input:  data/tsa_live_results_{tod}_{dow}.json (21 files)
        data_trisp/ablation_results_*.json (optional)
Output: data_trisp/aggregate_statistics.json
        Prints paper-ready markdown tables to stdout
"""
import sys
import os
import json
import math

sys.stdout.reconfigure(encoding='utf-8')

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(_ROOT, 'scripts_trisp'))

from stat_helpers import (
    load_canonical_results, load_ablation_results, wilcoxon_signed_rank,
    wilcoxon_effect_size, wilcoxon_z_score, cliffs_delta, mean, std_dev, ci95,
    bootstrap_ci, significance_stars, CANONICAL_DAYS
)


# ── Per-subset statistics ────────────────────────────────────────────────
def compute_stats(queries, label="Overall"):
    """Compute full suite of stats for a subset of queries."""
    n = len(queries)
    if n == 0:
        return {"label": label, "n": 0}

    b1_costs  = [q.get('b1_safety_cost', 0)        for q in queries]
    b2_costs  = [q.get('b2_safety_cost', 0)        for q in queries]
    b3_costs  = [q.get('b3_safety_cost_eval_8f', 0) for q in queries]
    tsa_costs = [q.get('tsa_safety_cost', 0)       for q in queries]

    b1_times  = [q.get('b1_time_min', 0)   for q in queries]
    b2_times  = [q.get('b2_time_min', 0)   for q in queries]
    b3_times  = [q.get('b3_time_min', 0)   for q in queries]
    tsa_times = [q.get('tsa_time_min', 0)  for q in queries]

    tsa_acr = [q.get('tsa_gain_acr_pct', 0) for q in queries]
    b2_acr  = [q.get('b2_gain_acr_pct', 0)  for q in queries]
    b3_acr  = [q.get('b3_gain_acr_pct', 0)  for q in queries]

    tsa_lat = [q.get('tsa_latency_s', 0) for q in queries]
    b2_lat  = [q.get('b2_latency_s', 0)  for q in queries]
    b3_lat  = [q.get('b3_latency_s', 0)  for q in queries]

    # --- Descriptive per model ---
    stats = {"label": label, "n": n}

    for tag, costs, times, acrs, lats in [
        ("b1", b1_costs, b1_times, None,    None),
        ("b2", b2_costs, b2_times, b2_acr,  b2_lat),
        ("b3", b3_costs, b3_times, b3_acr,  b3_lat),
        ("trisp", tsa_costs, tsa_times, tsa_acr, tsa_lat),
    ]:
        block = {
            "mean_cost":  round(mean(costs), 4),
            "mean_time":  round(mean(times), 3),
        }
        if acrs is not None:
            acr_ci = ci95(acrs)
            block["mean_acr"]     = round(mean(acrs), 4)
            block["acr_ci_lo"]    = round(acr_ci[0], 4)
            block["acr_ci_hi"]    = round(acr_ci[1], 4)
        if lats is not None:
            block["mean_latency"] = round(mean(lats), 4)
        stats[tag] = block

    # --- Pairwise Wilcoxon + Cliff's delta ---
    for versus, base_costs in [("b1", b1_costs), ("b2", b2_costs), ("b3", b3_costs)]:
        W, p, n_eff = wilcoxon_signed_rank(base_costs, tsa_costs)
        r_eff = wilcoxon_effect_size(W, n_eff)
        z_score = wilcoxon_z_score(W, n_eff)
        delta, interp = cliffs_delta(base_costs, tsa_costs)
        wins = sum(1 for b, t in zip(base_costs, tsa_costs) if t < b)
        stats[f"trisp_vs_{versus}"] = {
            "W": round(W, 1), "p": round(p, 8), "z": round(z_score, 2),
            "n_eff": n_eff, "effect_r": round(r_eff, 4),
            "stars": significance_stars(p),
            "cliffs_delta": round(delta, 4), "cliffs_interp": interp,
            "wins": wins, "win_rate": round(wins / max(n, 1) * 100, 1),
        }

    stats["b3_failures"]    = sum(1 for a in b3_acr if a < 0)
    stats["trisp_failures"] = sum(1 for a in tsa_acr if a < 0)

    return stats


# ── Pretty-print tables ──────────────────────────────────────────────────
def print_model_table(stats):
    """Print paper-ready model comparison table."""
    print(f"\n## {stats['label']}  (n={stats['n']})")
    print(f"| Model          | Avg Safety Cost | Avg Time (min) | Avg ACR%       | Avg Latency (s) |")
    print(f"|----------------|-----------------|----------------|----------------|-----------------|")
    for tag, name in [("b1","B1 Dijkstra"), ("b2","B2 Std NAMOA*"), ("b3","B3 5F Lit"), ("trisp","TRISP (8F)")]:
        b = stats.get(tag, {})
        acr_str = f"{b.get('mean_acr',0):+.2f}%" if 'mean_acr' in b else "—"
        ci_str  = f"[{b.get('acr_ci_lo',0):.2f}, {b.get('acr_ci_hi',0):.2f}]" if 'acr_ci_lo' in b else ""
        lat_str = f"{b.get('mean_latency',0):.3f}" if 'mean_latency' in b else "—"
        print(f"| {name:<14} | {b.get('mean_cost',0):>15.4f} | {b.get('mean_time',0):>14.3f} | {acr_str:>14} | {lat_str:>15} |")
    if stats.get("trisp", {}).get("acr_ci_lo") is not None:
        ci = (stats["trisp"]["acr_ci_lo"], stats["trisp"]["acr_ci_hi"])
        print(f"\n  TRISP ACR 95% CI: [{ci[0]:.2f}%, {ci[1]:.2f}%]")


def print_significance_table(stats):
    """Print pairwise significance results."""
    print(f"\n### Pairwise Significance — {stats['label']}")
    print(f"| Comparison     |     W |      z |  p-value | Sig | Effect r | Cliff δ  | Interp    | Wins       |")
    print(f"|----------------|-------|--------|----------|-----|----------|----------|-----------|------------|")
    for versus, name in [("b1","vs B1"), ("b2","vs B2"), ("b3","vs B3")]:
        key = f"trisp_vs_{versus}"
        s = stats.get(key, {})
        print(f"| TRISP {name:<8} | {s.get('W',0):>5.0f} | {s.get('z',0):>+6.2f} | {s.get('p',1):>8.6f} | {s.get('stars','ns'):>3} "
              f"| {s.get('effect_r',0):>8.4f} | {s.get('cliffs_delta',0):>+8.4f} "
              f"| {s.get('cliffs_interp','?'):<9} | {s.get('wins',0):>4}/{stats['n']:<5} |")
    print(f"\n  B3 failures: {stats.get('b3_failures',0)} | TRISP failures: {stats.get('trisp_failures',0)}")


def print_stability_table(queries):
    """Print 7-day stability table."""
    print("\n## 7-Day Stability (TRISP ACR% per day)")
    dow_order = CANONICAL_DAYS
    header = f"| {'TOD':<10} |" + " | ".join(f"{d[:3].title():>5}" for d in dow_order) + " | Mean ± Std |"
    print(header)
    print("|" + "---|" * (len(dow_order) + 2))

    for tod in ["day", "twilight", "night"]:
        vals_per_day = []
        row = f"| {tod.title():<10} |"
        for dow in dow_order:
            dq = [q.get('tsa_gain_acr_pct', 0) for q in queries
                  if q.get('tod') == tod and q.get('_dow') == dow]
            m = mean(dq) if dq else float('nan')
            vals_per_day.append(m)
            row += f" {m:>+5.1f} |" if not math.isnan(m) else "   n/a |"
        valid = [v for v in vals_per_day if not math.isnan(v)]
        row += f" {mean(valid):>+.1f} ± {std_dev(valid):.1f} |" if valid else " n/a |"
        print(row)


# ── Main ──────────────────────────────────────────────────────────────────
def main():
    print("=" * 75)
    print("TRISP Aggregate Statistical Analysis")
    print("=" * 75)

    out_dir = os.path.join(_ROOT, 'data_trisp')
    os.makedirs(out_dir, exist_ok=True)

    queries = load_canonical_results()
    print(f"  Total queries loaded: {len(queries)}")

    # ── Overall stats ──
    overall = compute_stats(queries, "Overall")
    print_model_table(overall)
    print_significance_table(overall)

    # ── TOD-stratified ──
    tod_stats = {}
    for tod in ["day", "twilight", "night"]:
        tod_q = [q for q in queries if q.get('tod') == tod]
        tod_stats[tod] = compute_stats(tod_q, f"TOD: {tod.title()}")
        print_model_table(tod_stats[tod])
        print_significance_table(tod_stats[tod])

    # ── Stability ──
    print_stability_table(queries)

    # ── Ablation (if available) ──
    ablation = load_ablation_results()
    ablation_summary = {}
    if ablation:
        print("\n## Ablation Results")
        for variant, abl_queries in ablation.items():
            orig_costs = [q.get("orig_8f_safety_cost", 0) for q in abl_queries]
            abl_costs  = [q.get("ab_safety_cost_eval_8f", 0)  for q in abl_queries]
            deltas     = [q.get("cost_increase_pct", 0)    for q in abl_queries]
            W, p, n_eff = wilcoxon_signed_rank(abl_costs, orig_costs)
            z_score = wilcoxon_z_score(W, n_eff)
            ablation_summary[variant] = {
                "n": len(abl_queries),
                "mean_delta_pct": round(mean(deltas), 4),
                "ci": [round(x, 4) for x in ci95(deltas)],
                "wilcoxon_p": round(p, 8),
                "wilcoxon_z": round(z_score, 2),
                "stars": significance_stars(p),
            }
            s = ablation_summary[variant]
            print(f"  {variant}: Δ={s['mean_delta_pct']:+.2f}%  CI=[{s['ci'][0]:.2f}, {s['ci'][1]:.2f}]  z={s['wilcoxon_z']:+.2f}  p={s['wilcoxon_p']:.6f} {s['stars']}")
    else:
        print("\n  [INFO] No ablation results found in data_trisp/. Run evaluate_ablation_replay.py first.")

    # ── Save JSON ──
    output = {
        "overall": overall,
        "by_tod": tod_stats,
        "ablation": ablation_summary,
    }

    out_file = os.path.join(out_dir, 'aggregate_statistics.json')
    with open(out_file, 'w', encoding='utf-8') as f:
        json.dump(output, f, indent=2, default=str)
    print(f"\n[OK] Saved: {out_file}")
    print("=" * 75)


if __name__ == '__main__':
    main()

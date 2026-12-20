"""
aggregate_stats.py — Pool and statistically analyse TRISP evaluation queries.
=============================================================================
Phase 9 Statistical Synthesis Engine:
  1. Factorial Ablation Analysis (from data_trisp/factorial_execution_results.json):
     - Disentangles 5F vs 8F and Uniform vs Adaptive penalty.
     - Computes cluster bootstrap intervals and Wilcoxon signed-rank inference by OD pair.
     - Reports descriptive Cliff's delta and paired win rates.
     - Stratifies across 3 TODs (Day, Twilight, Night) and 4 Modes (Pedestrian, Twowheeler, Auto, Car).
     - Reports exact exclusion counts and shared missing target audit records.
  2. Canonical Benchmark Analysis (if canonical 21 files present):
     - Descriptive statistics and comparisons across B1/B2/B3/TRISP.
"""

import sys
import os
import json
import math
import random
from collections import defaultdict, Counter

sys.stdout.reconfigure(encoding='utf-8')

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(_ROOT, 'scripts_trisp'))

from stat_helpers import (
    load_canonical_results, load_ablation_results, wilcoxon_signed_rank,
    wilcoxon_effect_size, wilcoxon_z_score, cliffs_delta, paired_difference_stats,
    mean, std_dev, ci95, bootstrap_ci, significance_stars, CANONICAL_DAYS
)

def _valid_floats(xs):
    """Filter out None, NaN, and Inf, returning a clean list of finite floats."""
    return [float(x) for x in xs if x is not None and not math.isnan(x) and not math.isinf(x)]

def _matched_pairs(xs, ys):
    """Return filtered pairs (x, y) where both x and y are valid finite numbers."""
    pairs = []
    for x, y in zip(xs, ys):
        if x is not None and y is not None and not math.isnan(x) and not math.isnan(y) and not math.isinf(x) and not math.isinf(y):
            pairs.append((float(x), float(y)))
    return pairs

# ── Cluster Bootstrap by OD Pair ─────────────────────────────────────────
def cluster_bootstrap_contrasts(clusters, n_boot=2000, seed=42):
    """
    Cluster bootstrap resampling by OD pair (src, tgt).
    Ensures that all 12 queries for a given OD pair stay grouped together,
    preventing pseudoreplication and yielding statistically valid 95% CIs.
    """
    cluster_keys = list(clusters.keys())
    n_clusters = len(cluster_keys)
    if n_clusters < 2:
        return {
            "n_clusters": n_clusters,
            "factor_me_ci": (None, None),
            "penalty_me_ci": (None, None),
            "interaction_ci": (None, None),
            "gain_pct_ci": (None, None),
        }

    rng = random.Random(seed)
    boot_f_me = []
    boot_p_me = []
    boot_inter = []
    boot_gain = []

    for _ in range(n_boot):
        sampled_keys = [cluster_keys[rng.randint(0, n_clusters - 1)] for _ in range(n_clusters)]
        sample = [q for k in sampled_keys for q in clusters[k]]

        b3_a = [q["B3-A_cost"] for q in sample]
        b3_b = [q["B3-B_cost"] for q in sample]
        tr_a = [q["TRISP-A_cost"] for q in sample]
        tr_b = [q["TRISP-B_cost"] for q in sample]

        m_b3a = sum(b3_a) / len(b3_a)
        m_b3b = sum(b3_b) / len(b3_b)
        m_tra = sum(tr_a) / len(tr_a)
        m_trb = sum(tr_b) / len(tr_b)

        f_me  = ((m_tra + m_trb) - (m_b3a + m_b3b)) / 2.0
        p_me  = ((m_b3b + m_trb) - (m_b3a + m_tra)) / 2.0
        inter = (m_trb - m_tra) - (m_b3b - m_b3a)
        gain  = ((m_b3a - m_trb) / m_b3a * 100.0) if m_b3a != 0 else 0.0

        boot_f_me.append(f_me)
        boot_p_me.append(p_me)
        boot_inter.append(inter)
        boot_gain.append(gain)

    def get_ci(arr):
        s = sorted(arr)
        lo = s[int(0.025 * len(s))]
        hi = s[int(0.975 * len(s)) - 1]
        return (round(lo, 4), round(hi, 4))

    return {
        "n_clusters": n_clusters,
        "factor_me_ci": get_ci(boot_f_me),
        "penalty_me_ci": get_ci(boot_p_me),
        "interaction_ci": get_ci(boot_inter),
        "gain_pct_ci": get_ci(boot_gain),
    }

# ── Phase 9: 2x2 Factorial Analysis ─────────────────────────────────────
def analyze_factorial_execution(factorial_file):
    """
    Loads full per-query factorial results and computes publication-ready Table 3 synthesis.
    """
    if not os.path.exists(factorial_file):
        return None

    with open(factorial_file, "r", encoding="utf-8") as f:
        data = json.load(f)

    if data.get("execution_mode") != "live_graph_traversal":
        return None
    if data.get("smoke_test") or data.get("dry_run"):
        print("  [INFO] Factorial synthesis requires full-run results.")
        return None

    queries = data.get("queries", [])
    if not queries:
        return None

    print("\n" + "=" * 75)
    print("PHASE 9: 2x2 FACTORIAL ABLATION SYNTHESIS & STATISTICAL ANALYSIS")
    print("=" * 75)

    n_total = len(queries)
    valid = [q for q in queries if q.get("all_cells_matched", False)]
    n_matched = len(valid)
    n_excluded = n_total - n_matched

    print(f"  Total Queries Processed: {n_total}")
    print(f"  Valid Matched (All 4 Cells): {n_matched}")
    print(f"  Excluded Queries: {n_excluded}")

    exclusion_counts = Counter(q.get("exclusion_reason") for q in queries if q.get("excluded", False))
    print("\n  Exclusion Breakdown:")
    for reason, count in exclusion_counts.items():
        print(f"    - {reason}: {count} queries")

    if n_matched == 0:
        print("\n  [INFO] No matched queries found for statistics.")
        return None

    b3_a = [q["B3-A_cost"] for q in valid]
    b3_b = [q["B3-B_cost"] for q in valid]
    tr_a = [q["TRISP-A_cost"] for q in valid]
    tr_b = [q["TRISP-B_cost"] for q in valid]

    m_b3a = mean(b3_a)
    m_b3b = mean(b3_b)
    m_tra = mean(tr_a)
    m_trb = mean(tr_b)

    # Factorial Decomposition
    f_me  = ((m_tra + m_trb) - (m_b3a + m_b3b)) / 2.0
    p_me  = ((m_b3b + m_trb) - (m_b3a + m_tra)) / 2.0
    inter = (m_trb - m_tra) - (m_b3b - m_b3a)

    # Primary Comparison (TRISP-B vs B3-A)
    comp_full = paired_difference_stats(b3_a, tr_b)
    clusters = defaultdict(list)
    for query in valid:
        clusters[(query["src"], query["tgt"])].append(query)
    od_b3 = [mean([q["B3-A_cost"] for q in rows]) for rows in clusters.values()]
    od_trisp = [mean([q["TRISP-B_cost"] for q in rows]) for rows in clusters.values()]
    W_full, p_full, n_eff_full, tc_full = wilcoxon_signed_rank(od_b3, od_trisp)
    z_full = wilcoxon_z_score(W_full, n_eff_full, tie_correction=tc_full)
    delta_full, interp_full = cliffs_delta(b3_a, tr_b)
    gain_pct = (m_b3a - m_trb) / m_b3a * 100.0

    # Cluster Bootstrap for 95% CIs
    cluster_stats = cluster_bootstrap_contrasts(clusters)
    f_ci = cluster_stats.get("factor_me_ci", ("n/a", "n/a"))
    p_ci = cluster_stats.get("penalty_me_ci", ("n/a", "n/a"))
    i_ci = cluster_stats.get("interaction_ci", ("n/a", "n/a"))
    g_ci = cluster_stats.get("gain_pct_ci", ("n/a", "n/a"))

    print("\n## Table 3A: 2x2 Factorial Design Matrix (Safety Cost Means)")
    print(f"| Penalty Policy | 5-Factor Baseline (B3) | 8-Factor Proposed (TRISP) | Row Mean |")
    print(f"|---|---|---|---|")
    print(f"| Uniform (4.0) | {m_b3a:.2f} (B3-A) | {m_tra:.2f} (TRISP-A) | {((m_b3a + m_tra)/2):.2f} |")
    print(f"| Adaptive (4.0/6.0) | {m_b3b:.2f} (B3-B) | {m_trb:.2f} (TRISP-B) | {((m_b3b + m_trb)/2):.2f} |")
    print(f"| **Col Mean** | {((m_b3a + m_b3b)/2):.2f} | {((m_tra + m_trb)/2):.2f} | **Overall: {((m_b3a+m_b3b+m_tra+m_trb)/4):.2f}** |")

    print("\n## Table 3B: Factorial Effects Decomposition")
    print(f"| Effect | Delta | 95% Cluster CI (OD Pairs, N={cluster_stats.get('n_clusters', 0)}) | Interpretation |")
    print(f"|---|---|---|---|")
    print(f"| Factor Main Effect (8F vs 5F) | {f_me:+.2f} | [{f_ci[0]}, {f_ci[1]}] | Safety impact of 3 additional infrastructure layers |")
    print(f"| Penalty Main Effect (Adaptive vs Uniform) | {p_me:+.2f} | [{p_ci[0]}, {p_ci[1]}] | Safety impact of dynamic TOD night multiplier |")
    print(f"| Interaction Effect (Δ_int) | {inter:+.2f} | [{i_ci[0]}, {i_ci[1]}] | Synergy between 8F features and adaptive scaling |")

    print("\n## Primary Benchmark Contrast: TRISP-B vs. B3-A")
    print(f"- **Mean Safety Cost Reduction**: {gain_pct:+.2f}% (95% Cluster CI: [{g_ci[0]}%, {g_ci[1]}%])")
    print(f"- **Paired Win Rate**: {comp_full['paired_win_rate']*100:.2f}%")
    if n_eff_full >= 10:
        print(f"- **OD-pair Wilcoxon Signed-Rank**: W = {W_full}, z = {z_full:+.2f}, p = {p_full:.4e} ({n_eff_full} nonzero paired differences)")
    else:
        print(f"- **OD-pair Wilcoxon Signed-Rank**: {n_eff_full} nonzero differences, below the normal approximation threshold.")
    print(f"- **Cliff's Delta**: δ = {delta_full:+.4f} ({interp_full})")

    # TOD Stratification
    print("\n## Table 3C: Factorial Contrasts by Time-of-Day (TOD)")
    print(f"| TOD | Matched | B3-A Mean | B3-B Mean | TRISP-A Mean | TRISP-B Mean | TRISP Gain% | Win Rate% |")
    print(f"|---|---|---|---|---|---|---|---|")
    tod_data = {}
    for tod in ["day", "twilight", "night"]:
        tod_v = [q for q in valid if q.get("tod") == tod]
        if tod_v:
            t_b3a = [q["B3-A_cost"] for q in tod_v]
            t_b3b = [q["B3-B_cost"] for q in tod_v]
            t_tra = [q["TRISP-A_cost"] for q in tod_v]
            t_trb = [q["TRISP-B_cost"] for q in tod_v]
            c_tod = paired_difference_stats(t_b3a, t_trb)
            g_tod = (mean(t_b3a) - mean(t_trb)) / mean(t_b3a) * 100.0
            print(f"| {tod.title():<9} | {len(tod_v):>7} | {mean(t_b3a):>9.2f} | {mean(t_b3b):>9.2f} | {mean(t_tra):>12.2f} | {mean(t_trb):>12.2f} | {g_tod:>+10.2f}% | {c_tod['paired_win_rate']*100:>8.2f}% |")
            tod_data[tod] = {
                "n_matched": len(tod_v),
                "b3_a": round(mean(t_b3a), 4),
                "b3_b": round(mean(t_b3b), 4),
                "trisp_a": round(mean(t_tra), 4),
                "trisp_b": round(mean(t_trb), 4),
                "gain_pct": round(g_tod, 4),
                "win_rate_pct": round(c_tod["paired_win_rate"] * 100, 2)
            }

    # Mode Stratification
    print("\n## Table 3D: Factorial Contrasts by Transport Mode")
    print(f"| Mode | Matched | B3-A Mean | TRISP-B Mean | TRISP Gain% | Win Rate% |")
    print(f"|---|---|---|---|---|---|")
    mode_data = {}
    for m in ["pedestrian", "twowheeler", "auto", "car"]:
        mod_v = [q for q in valid if q.get("mode") == m]
        if mod_v:
            mode_b3 = [q["B3-A_cost"] for q in mod_v]
            mode_trisp = [q["TRISP-B_cost"] for q in mod_v]
            c_mod = paired_difference_stats(mode_b3, mode_trisp)
            mode_b3_mean = mean(mode_b3)
            mode_trisp_mean = mean(mode_trisp)
            g_mod = (mode_b3_mean - mode_trisp_mean) / mode_b3_mean * 100.0
            print(f"| {m.title():<10} | {len(mod_v):>7} | {mode_b3_mean:>9.2f} | {mode_trisp_mean:>12.2f} | {g_mod:>+10.2f}% | {c_mod['paired_win_rate']*100:>8.2f}% |")
            mode_data[m] = {
                "n_matched": len(mod_v),
                "b3_a": round(mode_b3_mean, 4),
                "trisp_b": round(mode_trisp_mean, 4),
                "gain_pct": round(g_mod, 4),
                "win_rate_pct": round(c_mod["paired_win_rate"] * 100, 2)
            }

    out_summary = {
        "n_total": n_total,
        "n_matched": n_matched,
        "n_excluded": n_excluded,
        "n_matched_od_pairs": len(clusters),
        "exclusions_by_reason": dict(exclusion_counts),
        "cell_means": {
            "B3-A": round(m_b3a, 4),
            "B3-B": round(m_b3b, 4),
            "TRISP-A": round(m_tra, 4),
            "TRISP-B": round(m_trb, 4),
        },
        "factorial_effects": {
            "factor_main_effect": round(f_me, 4),
            "factor_me_95ci": f_ci,
            "penalty_main_effect": round(p_me, 4),
            "penalty_me_95ci": p_ci,
            "interaction_effect": round(inter, 4),
            "interaction_95ci": i_ci,
        },
        "primary_contrast": {
            "gain_pct": round(gain_pct, 4),
            "gain_pct_95ci": g_ci,
            "paired_win_rate_pct": round(comp_full["paired_win_rate"] * 100, 2),
            "wilcoxon_w": W_full,
            "wilcoxon_unit": "od_pair_mean",
            "wilcoxon_nonzero_od_pairs": n_eff_full,
            "wilcoxon_z": round(z_full, 2) if n_eff_full >= 10 else None,
            "wilcoxon_p": p_full if n_eff_full >= 10 else None,
            "cliffs_delta": round(delta_full, 4),
            "cliffs_interp": interp_full,
        },
        "by_tod": tod_data,
        "by_mode": mode_data
    }

    out_file = os.path.join(os.path.dirname(factorial_file), "factorial_aggregate_statistics.json")
    with open(out_file, "w", encoding="utf-8") as f:
        json.dump(out_summary, f, indent=2)
    print(f"\n[OK] Factorial aggregate statistics saved to: {out_file}")
    return out_summary


# ── Canonical 4,200 Benchmark Functions ──────────────────────────────────
def compute_stats(queries, label="Overall"):
    n = len(queries)
    if n == 0:
        return {"label": label, "n": 0}

    raw_data = {
        "b1": {"cost": [q.get('b1_safety_cost') for q in queries], "time": [q.get('b1_time_min') for q in queries], "acr": None, "lat": None},
        "b2": {"cost": [q.get('b2_safety_cost') for q in queries], "time": [q.get('b2_time_min') for q in queries], "acr": [q.get('b2_gain_acr_pct') for q in queries], "lat": [q.get('b2_latency_s') for q in queries]},
        "b3": {"cost": [q.get('b3_safety_cost_eval_8f') for q in queries], "time": [q.get('b3_time_min') for q in queries], "acr": [q.get('b3_gain_acr_pct') for q in queries], "lat": [q.get('b3_latency_s') for q in queries]},
        "trisp": {"cost": [q.get('tsa_safety_cost') for q in queries], "time": [q.get('tsa_time_min') for q in queries], "acr": [q.get('tsa_gain_acr_pct') for q in queries], "lat": [q.get('tsa_latency_s') for q in queries]}
    }

    stats = {"label": label, "n": n, "n_total": n}

    for tag in ["b1", "b2", "b3", "trisp"]:
        v_costs = _valid_floats(raw_data[tag]["cost"])
        v_times = _valid_floats(raw_data[tag]["time"])

        block = {
            "n_valid": len(v_costs),
            "n_excluded": n - len(v_costs),
            "mean_cost": round(mean(v_costs), 4) if v_costs else float('nan'),
            "mean_time": round(mean(v_times), 3) if v_times else float('nan'),
        }

        if raw_data[tag]["acr"] is not None:
            v_acrs = _valid_floats(raw_data[tag]["acr"])
            if v_acrs:
                acr_ci = ci95(v_acrs)
                block["mean_acr"]  = round(mean(v_acrs), 4)
                block["acr_ci_lo"] = round(acr_ci[0], 4)
                block["acr_ci_hi"] = round(acr_ci[1], 4)

        if raw_data[tag]["lat"] is not None:
            v_lats = _valid_floats(raw_data[tag]["lat"])
            block["mean_latency"] = round(mean(v_lats), 4) if v_lats else float('nan')

        stats[tag] = block

    tsa_raw_costs = raw_data["trisp"]["cost"]
    for versus in ["b1", "b2", "b3"]:
        base_raw_costs = raw_data[versus]["cost"]
        matched = _matched_pairs(base_raw_costs, tsa_raw_costs)
        n_matched = len(matched)
        if n_matched > 0:
            m_base = [p[0] for p in matched]
            m_tsa  = [p[1] for p in matched]
            W, p, n_eff, tc = wilcoxon_signed_rank(m_base, m_tsa)
            r_eff = wilcoxon_effect_size(W, n_eff, tie_correction=tc)
            z_score = wilcoxon_z_score(W, n_eff, tie_correction=tc)
            delta, interp = cliffs_delta(m_base, m_tsa)
            paired_stats = paired_difference_stats(m_base, m_tsa)
            wins = sum(1 for b, t in matched if t < b)

            stats[f"trisp_vs_{versus}"] = {
                "n_matched": n_matched,
                "n_excluded": n - n_matched,
                "W": round(W, 1), "p": round(p, 8), "z": round(z_score, 2),
                "n_eff": n_eff, "effect_r": round(r_eff, 4),
                "stars": significance_stars(p),
                "paired_mean_diff": round(paired_stats["mean_diff"], 4),
                "paired_median_diff": round(paired_stats["median_diff"], 4),
                "paired_win_rate": round(paired_stats["paired_win_rate"] * 100, 2),
                "cliffs_delta": round(delta, 4), "cliffs_interp": interp,
                "wins": wins, "win_rate": round(wins / max(n_matched, 1) * 100, 1),
            }

    return stats


def main():
    print("=" * 75)
    print("TRISP Aggregate Statistical Analysis (Canonical & Factorial)")
    print("=" * 75)

    out_dir = os.path.join(_ROOT, 'data_trisp')
    os.makedirs(out_dir, exist_ok=True)

    # 1. Check for Factorial Execution Results
    factorial_file = os.path.join(out_dir, "factorial_execution_results.json")
    fact_res = analyze_factorial_execution(factorial_file)

    # 2. Check for Canonical Live Results
    queries = load_canonical_results()
    if queries:
        print(f"\n[CANONICAL BENCHMARK] Total queries loaded: {len(queries)}")
        overall = compute_stats(queries, "Overall")
        tod_stats = {}
        for tod in ["day", "twilight", "night"]:
            tod_q = [q for q in queries if q.get('tod') == tod]
            tod_stats[tod] = compute_stats(tod_q, f"TOD: {tod.title()}")

        output = {
            "overall": overall,
            "by_tod": tod_stats,
            "factorial_synthesis": fact_res
        }
        out_file = os.path.join(out_dir, 'aggregate_statistics.json')
        with open(out_file, 'w', encoding='utf-8') as f:
            json.dump(output, f, indent=2, default=str)
        print(f"\n[OK] Canonical aggregate stats saved: {out_file}")

    print("=" * 75)

if __name__ == '__main__':
    main()

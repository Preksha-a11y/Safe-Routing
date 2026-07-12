"""
generate_figures.py -- Day 20: Visualization & Paper Figures
CRISP v1.0

Reads evaluation_results.json and generates all paper figures:

  Fig 1: Algorithm comparison bar chart (NAMOA* vs B1 vs B2)
  Fig 2: Pareto frontier scatter plot (safety vs time)
  Fig 3: Safety gain distribution histogram
  Fig 4: Per-mode comparison bar chart
  Fig 5: Per-TOD comparison bar chart
  Fig 6: Safety gain heatmap by zone pair
  Fig 7: Pareto size distribution bar chart
  Fig 8: Latency CDF (p50/p95/p99)

Also exports:
  data/evaluation_results.csv  -- CSV version for reproducibility

Usage:
  python scripts/generate_figures.py
  python scripts/generate_figures.py --results data/evaluation_results.json
"""

import os
import sys
import json
import csv
import math
import argparse
from collections import defaultdict

# ── MATPLOTLIB SETUP ─────────────────────────────────────────────────────────
try:
    import matplotlib
    matplotlib.use("Agg")           # non-interactive backend
    import matplotlib.pyplot as plt
    import matplotlib.patches as mpatches
    HAS_MPL = True
except ImportError:
    print("WARNING: matplotlib not installed. Install with: pip install matplotlib")
    print("         CSV export will still work.")
    HAS_MPL = False

RESULTS_PATH = "data/evaluation_results.json"
FIGURES_DIR  = "figures"
CSV_PATH     = "data/evaluation_results.csv"

# Paper-quality style
COLORS = {
    "namoa":  "#2563EB",   # blue
    "b1":     "#DC2626",   # red
    "b2":     "#16A34A",   # green
    "pedestrian": "#7C3AED",
    "twowheeler": "#D97706",
    "auto":       "#0891B2",
    "car":        "#059669",
    "day":      "#F59E0B",
    "twilight": "#6366F1",
    "night":    "#1E3A5F",
}


# ── DATA LOADING ──────────────────────────────────────────────────────────────

def load_results(path: str):
    live_files = [
        os.path.join("data", f"tsa_live_results_{tod}.json")
        for tod in ["day", "twilight", "night"]
    ]
    existing_live_files = [f for f in live_files if os.path.exists(f)]

    if path == RESULTS_PATH and existing_live_files:
        print("Loading live evaluation results from evaluate_tsa_live.py:")
        data = []
        for filepath in existing_live_files:
            print(f"  -> Loading {filepath}")
            with open(filepath) as f:
                t_data = json.load(f)
                if isinstance(t_data, list):
                    data.extend(t_data)
    else:
        with open(path) as f:
            data = json.load(f)

    # Normalize keys so both evaluation_results.json and live results work identically
    for r in data:
        if "namoa_safest_cost" not in r:
            r["namoa_safest_cost"] = r.get("tsa_safety_cost", r.get("b2_safety_cost", r.get("b1_safety_cost", 0)))
        if "b1_safety_cost" not in r:
            r["b1_safety_cost"] = r.get("b1_safety_cost", 0)
        if "b2_safety_cost" not in r:
            r["b2_safety_cost"] = r.get("b2_safety_cost", r["namoa_safest_cost"])
        if "b3_safety_cost_eval_8f" not in r:
            r["b3_safety_cost_eval_8f"] = r.get("b3_safety_cost_eval_8f", r.get("namoa_safest_cost", 0))
        if "b3_time_min" not in r:
            r["b3_time_min"] = r.get("b3_time_min", r.get("namoa_balanced_time_min", 0))
        if "b3_latency_s" not in r:
            r["b3_latency_s"] = r.get("b3_latency_s", 0)
        if "b3_gain_pct_eval_8f" not in r:
            r["b3_gain_pct_eval_8f"] = r.get("b3_gain_pct_eval_8f", 0)
        if "tsa_safety_cost" not in r:
            r["tsa_safety_cost"] = r.get("tsa_safety_cost", r.get("namoa_safest_cost", 0))
        if "tsa_time_min" not in r:
            r["tsa_time_min"] = r.get("tsa_time_min", r.get("namoa_balanced_time_min", 0))
        if "tsa_latency_s" not in r:
            r["tsa_latency_s"] = r.get("tsa_latency_s", r.get("namoa_time_s", 0))
        if "tsa_gain_pct" not in r:
            r["tsa_gain_pct"] = r.get("tsa_gain_pct", r.get("safety_gain_pct", 0))
        if "namoa_balanced_time_min" not in r:
            r["namoa_balanced_time_min"] = r.get("tsa_time_min", r.get("b2_time_min", r.get("b1_time_min", 0)))
        if "namoa_time_s" not in r:
            r["namoa_time_s"] = r.get("tsa_latency_s", r.get("b2_latency_s", 0))
        if "b1_time_s" not in r:
            r["b1_time_s"] = r.get("b1_time_s", 0.5)
        if "b2_time_s" not in r:
            r["b2_time_s"] = r.get("b2_time_s", r.get("b2_latency_s", r["namoa_time_s"]))
        if "safety_gain_pct" not in r:
            r["safety_gain_pct"] = r.get("tsa_gain_pct", r.get("b2_gain_pct", 0))
        if "namoa_pareto_size" not in r:
            r["namoa_pareto_size"] = r.get("tsa_pareto_size", r.get("b2_pareto_size", 1))

    passed = [r for r in data if r.get("status", "PASS") in ("PASS", None)]
    print(f"Loaded {len(data)} queries, {len(passed)} valid/passed.")
    return data, passed


# ── CSV EXPORT ────────────────────────────────────────────────────────────────

def export_csv(results, path: str):
    """Export results to CSV for paper supplementary material."""
    if not results:
        return
    fieldnames = list(results[0].keys())
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(results)
    print(f"CSV exported: {path} ({len(results)} rows)")


# ── HELPER FUNCTIONS ──────────────────────────────────────────────────────────

def safe_avg(lst):
    return sum(lst) / len(lst) if lst else 0.0

def safe_pct(lst, threshold=0):
    return sum(1 for x in lst if x > threshold) / len(lst) * 100 if lst else 0.0

def percentile(sorted_lst, p):
    if not sorted_lst:
        return 0
    idx = int(math.ceil(p / 100 * len(sorted_lst))) - 1
    return sorted_lst[max(0, min(idx, len(sorted_lst)-1))]


# ── FIGURE 1: Algorithm Comparison Bar Chart ──────────────────────────────────

def fig_algorithm_comparison(passed, out_dir):
    namoa_costs = [r.get("namoa_safest_cost", 0) for r in passed]
    b1_costs    = [r.get("b1_safety_cost",   0) for r in passed]
    b2_costs    = [r.get("b2_safety_cost",   0) for r in passed]
    b3_costs    = [r.get("b3_safety_cost_eval_8f", 0) for r in passed]
    tsa_costs   = [r.get("tsa_safety_cost",  0) for r in passed]

    b1_times    = [r.get("b1_time_min",  0) for r in passed]
    b2_times    = [r.get("b2_time_min",  0) for r in passed]
    b3_times    = [r.get("b3_time_min",  0) for r in passed]
    tsa_times   = [r.get("tsa_time_min", r.get("namoa_balanced_time_min", 0)) for r in passed]

    b1_lat      = [r.get("b1_time_s",   0.5) for r in passed]
    b2_lat      = [r.get("b2_latency_s", r.get("b2_time_s", 0)) for r in passed]
    b3_lat      = [r.get("b3_latency_s", 0) for r in passed]
    tsa_lat     = [r.get("tsa_latency_s", r.get("namoa_time_s", 0)) for r in passed]

    algos  = ["B1: Dijkstra", "B2: Std NAMOA*", "B3: 5F Model", "CRISP (8F)"]
    clrs   = [COLORS["b1"], COLORS["b2"], "#9333EA", COLORS["namoa"]]
    x      = range(len(algos))

    # 1. Figure 1 without Latency comparison (2 subplots)
    fig, axes = plt.subplots(1, 2, figsize=(12, 5))
    fig.suptitle("Algorithm Comparison: B1 vs B2 vs B3 vs CRISP", fontsize=14, fontweight="bold")

    # Safety cost
    ax = axes[0]
    ax.bar(x, [safe_avg(b1_costs), safe_avg(b2_costs), safe_avg(b3_costs), safe_avg(tsa_costs)],
           color=clrs, alpha=0.85, edgecolor="white", linewidth=1.2)
    ax.set_title("Avg Safety Cost\n(lower = safer)", fontsize=11)
    ax.set_xticks(x); ax.set_xticklabels(algos, rotation=15, ha="right", fontsize=10)
    ax.set_ylabel("Safety cost (a.u.)")
    ax.grid(axis="y", alpha=0.3)

    # Travel time
    ax = axes[1]
    ax.bar(x, [safe_avg(b1_times), safe_avg(b2_times), safe_avg(b3_times), safe_avg(tsa_times)],
           color=clrs, alpha=0.85, edgecolor="white", linewidth=1.2)
    ax.set_title("Avg Travel Time (min)", fontsize=11)
    ax.set_xticks(x); ax.set_xticklabels(algos, rotation=15, ha="right", fontsize=10)
    ax.set_ylabel("Minutes")
    ax.grid(axis="y", alpha=0.3)

    plt.tight_layout()
    path = os.path.join(out_dir, "fig1_algorithm_comparison.png")
    plt.savefig(path, dpi=150, bbox_inches="tight")
    path_no_lat = os.path.join(out_dir, "fig1_algorithm_comparison_no_latency.png")
    plt.savefig(path_no_lat, dpi=150, bbox_inches="tight")
    plt.close()
    print(f"  Saved: {path} (without latency)")
    print(f"  Saved: {path_no_lat} (without latency copy)")

    # 2. Also save a version with latency just in case
    fig, axes = plt.subplots(1, 3, figsize=(15, 5))
    fig.suptitle("Algorithm Comparison: B1 vs B2 vs B3 vs CRISP (with Latency)", fontsize=14, fontweight="bold")

    ax = axes[0]
    ax.bar(x, [safe_avg(b1_costs), safe_avg(b2_costs), safe_avg(b3_costs), safe_avg(tsa_costs)],
           color=clrs, alpha=0.85, edgecolor="white", linewidth=1.2)
    ax.set_title("Avg Safety Cost\n(lower = safer)", fontsize=11)
    ax.set_xticks(x); ax.set_xticklabels(algos, rotation=15, ha="right", fontsize=9)
    ax.set_ylabel("Safety cost (a.u.)")
    ax.grid(axis="y", alpha=0.3)

    ax = axes[1]
    ax.bar(x, [safe_avg(b1_times), safe_avg(b2_times), safe_avg(b3_times), safe_avg(tsa_times)],
           color=clrs, alpha=0.85, edgecolor="white", linewidth=1.2)
    ax.set_title("Avg Travel Time (min)", fontsize=11)
    ax.set_xticks(x); ax.set_xticklabels(algos, rotation=15, ha="right", fontsize=9)
    ax.set_ylabel("Minutes")
    ax.grid(axis="y", alpha=0.3)

    ax = axes[2]
    ax.bar(x, [safe_avg(b1_lat), safe_avg(b2_lat), safe_avg(b3_lat), safe_avg(tsa_lat)],
           color=clrs, alpha=0.85, edgecolor="white", linewidth=1.2)
    ax.set_title("Avg Query Latency (s)", fontsize=11)
    ax.set_xticks(x); ax.set_xticklabels(algos, rotation=15, ha="right", fontsize=9)
    ax.set_ylabel("Seconds")
    ax.grid(axis="y", alpha=0.3)

    plt.tight_layout()
    path_with_lat = os.path.join(out_dir, "fig1_algorithm_comparison_with_latency.png")
    plt.savefig(path_with_lat, dpi=150, bbox_inches="tight")
    plt.close()
    print(f"  Saved: {path_with_lat}")


# ── FIGURE 2: Safety Gain Distribution Histogram ──────────────────────────────

def fig_safety_gain_histogram(passed, out_dir):
    gains = [r.get("safety_gain_pct", 0) for r in passed]
    if not gains:
        return

    fig, ax = plt.subplots(figsize=(8, 5))
    ax.hist(gains, bins=40, color=COLORS["namoa"], alpha=0.8, edgecolor="white")
    ax.axvline(x=0, color="red", linestyle="--", linewidth=1.5, label="Break-even")
    ax.axvline(x=safe_avg(gains), color="orange", linestyle="-",
               linewidth=2, label=f"Mean ({safe_avg(gains):.2f}%)")
    ax.set_xlabel("Safety Gain vs Dijkstra (%)", fontsize=12)
    ax.set_ylabel("Number of Queries", fontsize=12)
    ax.set_title("Distribution of Safety Gains: CRISP vs Dijkstra\n"
                 f"(n={len(passed)}, {safe_pct(gains):.1f}% of queries CRISP is safer)",
                 fontsize=12)
    ax.legend(fontsize=10)
    ax.grid(alpha=0.3)

    path = os.path.join(out_dir, "fig2_safety_gain_histogram.png")
    plt.savefig(path, dpi=150, bbox_inches="tight")
    plt.close()
    print(f"  Saved: {path}")


# ── FIGURE 3: Per-Mode Comparison ────────────────────────────────────────────

def fig_mode_comparison(passed, out_dir):
    modes = ["pedestrian", "twowheeler", "auto", "car"]
    mode_labels = ["Pedestrian", "Two-Wheeler", "Auto", "Car"]
    mode_gains  = []
    mode_pareto = []
    mode_counts = []

    for m in modes:
        mr = [r for r in passed if r.get("mode") == m]
        gains = [r.get("safety_gain_pct", 0) for r in mr]
        pars  = [r.get("namoa_pareto_size", 1) for r in mr]
        mode_gains.append(safe_avg(gains))
        mode_pareto.append(safe_avg(pars))
        mode_counts.append(len(mr))

    if not any(mode_counts):
        print("  No mode data found - skipping mode comparison figure")
        return

    fig, axes = plt.subplots(1, 2, figsize=(12, 5))
    fig.suptitle("CRISP Safety Performance by Transport Mode (vs Dijkstra Baseline)", fontsize=13, fontweight="bold")

    x     = range(len(modes))
    clrs  = [COLORS.get(m, "#6B7280") for m in modes]

    ax = axes[0]
    bars = ax.bar(x, mode_gains, color=clrs, alpha=0.85, edgecolor="white")
    ax.axhline(y=0, color="black", linewidth=0.8, linestyle="--")
    ax.set_title("CRISP Avg Safety Gain vs Dijkstra (%)", fontsize=11)
    ax.set_xticks(x)
    ax.set_xticklabels([f"{l}\n(n={c})" for l, c in zip(mode_labels, mode_counts)],
                       fontsize=9)
    ax.set_ylabel("Safety Gain (%)")
    ax.grid(axis="y", alpha=0.3)
    for bar, val in zip(bars, mode_gains):
        ax.text(bar.get_x() + bar.get_width()/2, bar.get_height() + 0.02,
                f"{val:+.2f}%", ha="center", va="bottom", fontsize=9)

    ax = axes[1]
    ax.bar(x, mode_pareto, color=clrs, alpha=0.85, edgecolor="white")
    ax.set_title("CRISP Avg Pareto Frontier Size", fontsize=11)
    ax.set_xticks(x)
    ax.set_xticklabels(mode_labels, fontsize=9)
    ax.set_ylabel("# of Pareto-optimal routes")
    ax.grid(axis="y", alpha=0.3)

    plt.tight_layout()
    path = os.path.join(out_dir, "fig3_mode_comparison.png")
    plt.savefig(path, dpi=150, bbox_inches="tight")
    plt.close()
    print(f"  Saved: {path}")


# ── FIGURE 4: Per-TOD Comparison ─────────────────────────────────────────────

def fig_tod_comparison(passed, out_dir):
    tods        = ["day", "twilight", "night"]
    tod_labels  = ["Day (08:00–17:00)", "Twilight (17:00–20:00)", "Night (20:00–08:00)"]
    tod_gains   = []
    tod_pareto  = []
    tod_counts  = []

    for t in tods:
        tr = [r for r in passed if r.get("tod") == t]
        gains = [r.get("safety_gain_pct", 0) for r in tr]
        pars  = [r.get("namoa_pareto_size", 1) for r in tr]
        tod_gains.append(safe_avg(gains))
        tod_pareto.append(safe_avg(pars))
        tod_counts.append(len(tr))

    if not any(tod_counts):
        print("  No TOD data found - skipping TOD comparison figure")
        return

    fig, axes = plt.subplots(1, 2, figsize=(12, 5))
    fig.suptitle("CRISP Safety Performance by Time of Day (vs Dijkstra Baseline)", fontsize=13, fontweight="bold")

    x    = range(len(tods))
    clrs = [COLORS.get(t, "#6B7280") for t in tods]

    ax = axes[0]
    bars = ax.bar(x, tod_gains, color=clrs, alpha=0.85, edgecolor="white")
    ax.axhline(y=0, color="black", linewidth=0.8, linestyle="--")
    ax.set_title("CRISP Avg Safety Gain vs Dijkstra (%)", fontsize=11)
    ax.set_xticks(x)
    ax.set_xticklabels([f"{l}\n(n={c})" for l, c in zip(tod_labels, tod_counts)],
                       fontsize=8)
    ax.set_ylabel("Safety Gain (%)")
    ax.grid(axis="y", alpha=0.3)
    for bar, val in zip(bars, tod_gains):
        ax.text(bar.get_x() + bar.get_width()/2, bar.get_height() + 0.02,
                f"{val:+.2f}%", ha="center", va="bottom", fontsize=9)

    ax = axes[1]
    ax.bar(x, tod_pareto, color=clrs, alpha=0.85, edgecolor="white")
    ax.set_title("CRISP Avg Pareto Frontier Size", fontsize=11)
    ax.set_xticks(x)
    ax.set_xticklabels(tod_labels, fontsize=8)
    ax.set_ylabel("# of Pareto-optimal routes")
    ax.grid(axis="y", alpha=0.3)

    plt.tight_layout()
    path = os.path.join(out_dir, "fig4_tod_comparison.png")
    plt.savefig(path, dpi=150, bbox_inches="tight")
    plt.close()
    print(f"  Saved: {path}")


# ── FIGURE 5: Safety Gain Heatmap by Zone Pair ───────────────────────────────

def fig_zone_heatmap(passed, out_dir):
    zone_data = defaultdict(list)
    for r in passed:
        key = (r.get("src_zone", "?"), r.get("tgt_zone", "?"))
        zone_data[key].append(r.get("safety_gain_pct", 0))

    if not zone_data:
        return

    zones = sorted(set(z for pair in zone_data for z in pair))
    n = len(zones)
    matrix = [[0.0] * n for _ in range(n)]
    count  = [[0] * n for _ in range(n)]

    for (sz, tz), gains in zone_data.items():
        if sz in zones and tz in zones:
            i, j = zones.index(sz), zones.index(tz)
            matrix[i][j] = safe_avg(gains)
            matrix[j][i] = safe_avg(gains)
            count[i][j]  = len(gains)
            count[j][i]  = len(gains)

    fig, ax = plt.subplots(figsize=(9, 7))
    im = ax.imshow(matrix, cmap="RdYlGn", aspect="auto", vmin=-2, vmax=5)
    plt.colorbar(im, ax=ax, label="Avg Safety Gain (%)")

    ax.set_xticks(range(n)); ax.set_xticklabels(zones, rotation=45, ha="right", fontsize=8)
    ax.set_yticks(range(n)); ax.set_yticklabels(zones, fontsize=8)
    ax.set_title("Safety Gain Heatmap by Zone Pair (CRISP vs Dijkstra)\n"
                 "Green = CRISP safer, Red = Dijkstra safer", fontsize=11)

    for i in range(n):
        for j in range(n):
            if count[i][j] > 0:
                ax.text(j, i, f"{matrix[i][j]:.1f}%", ha="center", va="center",
                        fontsize=7, color="black")

    plt.tight_layout()
    path = os.path.join(out_dir, "fig5_zone_heatmap.png")
    plt.savefig(path, dpi=150, bbox_inches="tight")
    plt.close()
    print(f"  Saved: {path}")


# ── FIGURE 6: Pareto Size Distribution ───────────────────────────────────────

def fig_pareto_distribution(passed, out_dir):
    sizes = [r.get("namoa_pareto_size", 1) for r in passed]
    max_size = max(sizes) if sizes else 5

    bins  = list(range(1, int(max_size) + 2))
    counts = [sizes.count(b) for b in bins[:-1]]

    fig, ax = plt.subplots(figsize=(8, 5))
    ax.bar(bins[:-1], counts, color=COLORS["namoa"], alpha=0.85,
           edgecolor="white", align="center")
    ax.set_xlabel("CRISP Pareto Frontier Size (# of routes)", fontsize=12)
    ax.set_ylabel("Number of Queries", fontsize=12)
    avg_size = safe_avg(sizes)
    multi = sum(1 for s in sizes if s > 1)
    ax.set_title(f"Distribution of CRISP Pareto Frontier Sizes\n"
                 f"Mean={avg_size:.2f} | {multi/max(len(sizes),1)*100:.1f}% of queries "
                 f"have multiple Pareto routes", fontsize=11)
    ax.set_xticks(bins[:-1])
    ax.grid(axis="y", alpha=0.3)

    plt.tight_layout()
    path = os.path.join(out_dir, "fig6_pareto_distribution.png")
    plt.savefig(path, dpi=150, bbox_inches="tight")
    plt.close()
    print(f"  Saved: {path}")


# ── FIGURE 7: Latency CDF ────────────────────────────────────────────────────

def fig_latency_cdf(passed, out_dir):
    latencies = sorted([r.get("namoa_time_s", 0) for r in passed])
    if not latencies:
        return

    n = len(latencies)
    cdf = [(i + 1) / n for i in range(n)]

    p50 = percentile(latencies, 50)
    p95 = percentile(latencies, 95)
    p99 = percentile(latencies, 99)

    fig, ax = plt.subplots(figsize=(8, 5))
    ax.plot(latencies, cdf, color=COLORS["namoa"], linewidth=2, label="CRISP")
    ax.axvline(x=p50, color="green",  linestyle="--", alpha=0.7, label=f"p50 = {p50:.2f}s")
    ax.axvline(x=p95, color="orange", linestyle="--", alpha=0.7, label=f"p95 = {p95:.2f}s")
    ax.axvline(x=p99, color="red",    linestyle="--", alpha=0.7, label=f"p99 = {p99:.2f}s")
    ax.set_xlabel("Query Latency (seconds)", fontsize=12)
    ax.set_ylabel("Cumulative Fraction", fontsize=12)
    ax.set_title("CRISP Query Latency CDF", fontsize=12)
    ax.legend(fontsize=10)
    ax.grid(alpha=0.3)
    ax.set_xlim(left=0)

    plt.tight_layout()
    path = os.path.join(out_dir, "fig7_latency_cdf.png")
    plt.savefig(path, dpi=150, bbox_inches="tight")
    plt.close()
    print(f"  Saved: {path}")


# ── SUMMARY STATS PRINT ───────────────────────────────────────────────────────

def print_summary(passed, all_results):
    n = len(passed)
    gains   = [r.get("safety_gain_pct", 0) for r in passed]
    paretos = [r.get("namoa_pareto_size", 1) for r in passed]
    lats    = sorted([r.get("namoa_time_s", 0) for r in passed])

    print("\n" + "=" * 65)
    print(f"EVALUATION RESULTS — Paper Table (n={n} / {len(all_results)} queries)")
    print("=" * 65)
    print(f"\n  {'Algorithm':<28} {'Avg Safety Cost':<18} {'Avg Time (min)':>16}")
    print(f"  {'-'*28} {'-'*18} {'-'*16}")
    b1_cost = safe_avg([r.get("b1_safety_cost", 0) for r in passed])
    b2_cost = safe_avg([r.get("b2_safety_cost", 0) for r in passed])
    b3_cost = safe_avg([r.get("b3_safety_cost_eval_8f", 0) for r in passed])
    nm_cost = safe_avg([r.get("tsa_safety_cost", r.get("namoa_safest_cost", 0)) for r in passed])
    b1_time = safe_avg([r.get("b1_time_min", 0) for r in passed])
    b2_time = safe_avg([r.get("b2_time_min", 0) for r in passed])
    b3_time = safe_avg([r.get("b3_time_min", 0) for r in passed])
    nm_time = safe_avg([r.get("tsa_time_min", r.get("namoa_balanced_time_min", 0)) for r in passed])
    print(f"  {'B1: Dijkstra':<28} {b1_cost:<18.4f} {b1_time:>16.2f}")
    print(f"  {'B2: Std NAMOA*':<28} {b2_cost:<18.4f} {b2_time:>16.2f}")
    print(f"  {'B3: 5F Literature Model':<28} {b3_cost:<18.4f} {b3_time:>16.2f}")
    print(f"  {'CRISP (8F Live Model)':<28} {nm_cost:<18.4f} {nm_time:>16.2f}")
    print(f"\n  KEY FINDINGS:")
    print(f"    Avg safety gain vs Dijkstra : {safe_avg(gains):+.2f}%")
    print(f"    Queries where CRISP safer   : {safe_pct(gains):.1f}%")
    print(f"    Max safety gain             : {max(gains):.2f}%")
    print(f"    Avg Pareto frontier size    : {safe_avg(paretos):.2f} routes")
    print(f"    Multi-route queries         : "
          f"{sum(1 for p in paretos if p > 1)/max(n,1)*100:.1f}%")
    print(f"    p50 latency                 : {percentile(lats,50):.2f}s")
    print(f"    p95 latency                 : {percentile(lats,95):.2f}s")
    print(f"    p99 latency                 : {percentile(lats,99):.2f}s")

    # Per-mode
    print(f"\n  BY MODE:")
    for m in ["pedestrian", "twowheeler", "auto", "car"]:
        mr = [r for r in passed if r.get("mode") == m]
        if mr:
            g = [r.get("safety_gain_pct", 0) for r in mr]
            p = [r.get("namoa_pareto_size", 1) for r in mr]
            print(f"    {m:<12}: n={len(mr):3d} | gain={safe_avg(g):+.2f}% | "
                  f"pareto={safe_avg(p):.2f}")

    # Per-TOD
    print(f"\n  BY TIME OF DAY:")
    for t in ["day", "twilight", "night"]:
        tr = [r for r in passed if r.get("tod") == t]
        if tr:
            g = [r.get("safety_gain_pct", 0) for r in tr]
            p = [r.get("namoa_pareto_size", 1) for r in tr]
            print(f"    {t:<10}: n={len(tr):3d} | gain={safe_avg(g):+.2f}% | "
                  f"pareto={safe_avg(p):.2f}")

    print("=" * 65)


# ── MAIN ──────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Day 20: Generate paper figures")
    parser.add_argument("--results", default=RESULTS_PATH)
    parser.add_argument("--out-dir", default=FIGURES_DIR)
    parser.add_argument("--csv-only", action="store_true",
                        help="Only export CSV, skip figures")
    args = parser.parse_args()

    # Load
    all_results, passed = load_results(args.results)

    # Print summary stats
    print_summary(passed, all_results)

    # Export CSV
    export_csv(all_results, CSV_PATH)

    if args.csv_only:
        sys.exit(0)

    if not HAS_MPL:
        print("\nERROR: matplotlib required for figures. Install: pip install matplotlib")
        sys.exit(1)

    # Create output directory
    os.makedirs(args.out_dir, exist_ok=True)
    print(f"\nGenerating figures in: {args.out_dir}/")

    fig_algorithm_comparison(passed, args.out_dir)
    fig_safety_gain_histogram(passed, args.out_dir)
    fig_mode_comparison(passed, args.out_dir)
    fig_tod_comparison(passed, args.out_dir)
    fig_zone_heatmap(passed, args.out_dir)
    fig_pareto_distribution(passed, args.out_dir)
    fig_latency_cdf(passed, args.out_dir)

    print(f"\nDONE: All figures saved to {args.out_dir}/")
    print("   fig1_algorithm_comparison.png")
    print("   fig2_safety_gain_histogram.png")
    print("   fig3_mode_comparison.png")
    print("   fig4_tod_comparison.png")
    print("   fig5_zone_heatmap.png")
    print("   fig6_pareto_distribution.png")
    print("   fig7_latency_cdf.png")

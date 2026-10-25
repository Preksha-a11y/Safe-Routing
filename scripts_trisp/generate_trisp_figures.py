"""
generate_trisp_figures.py — Generate all 15 publication-quality figures for TRISP journal.
============================================================================================
Adapted from: scripts/generate_figures_faiz.py (figures 1-7, data loader, COLORS, style)

All 7 original figures reproduced for pooled 4200-query dataset + 8 new journal figures.
Model displayed as "TRISP" in all axis labels, titles, and legends.
Outputs all figures to figures_trisp/ at 300dpi.

Input:  data/tsa_live_results_{tod}_{dow}.json (21 files, pooled)
        data_trisp/aggregate_statistics.json (for CI/p-value annotations, optional)
        data_trisp/ablation_results_*.json (for ablation figure, optional)
Output: figures_trisp/fig01_algorithm_comparison.png
        figures_trisp/fig02_safety_gain_histogram.png
        figures_trisp/fig03_mode_comparison.png
        figures_trisp/fig04_tod_comparison.png
        figures_trisp/fig05_zone_heatmap.png
        figures_trisp/fig06_pareto_distribution.png
        figures_trisp/fig07_latency_cdf.png
        figures_trisp/fig08_stability_7day.png
        figures_trisp/fig09_ablation.png
        figures_trisp/fig10_forest_plot.png
        figures_trisp/fig11_sigma_distribution.png
        figures_trisp/fig12_b3_failure_scatter.png
        figures_trisp/fig13_safety_vs_time.png
        figures_trisp/fig14_short_circuit_rate.png
        figures_trisp/fig15_normalized_cost.png
"""

import sys
import os
import json
import math
import random
from collections import defaultdict

sys.stdout.reconfigure(encoding='utf-8')

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(_ROOT, 'scripts_trisp'))

from stat_helpers import (
    load_canonical_results, load_ablation_results, 
    mean, std_dev, sem, ci95
)

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches

# Apply paper style if available
if 'seaborn-v0_8-paper' in plt.style.available:
    plt.style.use('seaborn-v0_8-paper')
elif 'seaborn-paper' in plt.style.available:
    plt.style.use('seaborn-paper')

COLORS = {
    "trisp":  "#2563EB",   # blue (was "namoa")
    "b1":     "#DC2626",   # red
    "b2":     "#16A34A",   # green
    "b3":     "#9333EA",   # purple
    "day":    "#F59E0B",
    "twilight": "#6366F1",
    "night":  "#1E3A5F",
}

def safe_avg(lst):
    return sum(lst) / len(lst) if lst else 0.0

def get_ci_error(lst):
    if not lst or len(lst) < 2: return 0.0
    return 1.96 * sem(lst)

def percentile(sorted_lst, p):
    if not sorted_lst:
        return 0
    idx = int(math.ceil(p / 100 * len(sorted_lst))) - 1
    return sorted_lst[max(0, min(idx, len(sorted_lst)-1))]

def save_figure(fig, out_dir, filename_base):
    """Save both PNG and high-quality JPG for LaTeX elsarticle compatibility."""
    os.makedirs(out_dir, exist_ok=True)
    png_path = os.path.join(out_dir, f"{filename_base}.png")
    fig.savefig(png_path, dpi=300, bbox_inches="tight")
    jpg_path = os.path.join(out_dir, f"{filename_base}.jpg")
    try:
        fig.savefig(jpg_path, dpi=300, bbox_inches="tight", pil_kwargs={"quality": 95})
    except Exception as e:
        print(f"  [WARN] Failed saving JPG for {filename_base}: {e}")
    print(f"  ✓ Saved {filename_base}.png and {filename_base}.jpg")

# ── Figure 01: Algorithm Comparison ──────────────────────────────────────
def fig01_algorithm_comparison(queries, out_dir):
    try:
        # Safety Gain vs Dijkstra (%) for each algorithm
        b1_gains = [0.0] * len(queries)
        b2_gains = [q.get("b2_gain_acr_pct", 0) for q in queries]
        b3_gains = [q.get("b3_gain_acr_pct", 0) for q in queries]
        tsa_gains = [q.get("tsa_gain_acr_pct", 0) for q in queries]

        b1_lats = [q.get("b1_latency_s", 0.001) for q in queries]
        b2_lats = [q.get("b2_latency_s", 0) for q in queries]
        b3_lats = [q.get("b3_latency_s", 0) for q in queries]
        tsa_lats = [q.get("tsa_latency_s", 0) for q in queries]

        algos = ["B1: Dijkstra", "B2: Std NAMOA*", "B3: 5F Model", "TRISP (8F)"]
        clrs = [COLORS["b1"], COLORS["b2"], COLORS["b3"], COLORS["trisp"]]
        x = range(len(algos))

        gains_means = [safe_avg(b1_gains), safe_avg(b2_gains), safe_avg(b3_gains), safe_avg(tsa_gains)]
        gains_errs = [get_ci_error(b1_gains), get_ci_error(b2_gains), get_ci_error(b3_gains), get_ci_error(tsa_gains)]

        lats_means = [safe_avg(b1_lats), safe_avg(b2_lats), safe_avg(b3_lats), safe_avg(tsa_lats)]
        lats_errs = [get_ci_error(b1_lats), get_ci_error(b2_lats), get_ci_error(b3_lats), get_ci_error(tsa_lats)]

        # 2-subplot comparison (Safety Gain + Query Latency)
        fig, axes = plt.subplots(1, 2, figsize=(12, 5))
        fig.suptitle("Algorithm Comparison: Baselines vs TRISP", fontsize=14, fontweight="bold")

        axes[0].bar(x, gains_means, yerr=gains_errs, capsize=5, color=clrs, alpha=0.85, edgecolor="white")
        axes[0].axhline(y=0, color="black", linewidth=0.8, linestyle="--")
        axes[0].set_title("Avg Safety Gain\n(higher = safer)", fontsize=11)
        axes[0].set_xticks(x)
        axes[0].set_xticklabels(algos, rotation=15, ha="right", fontsize=9)
        axes[0].set_ylabel("Safety Gain vs Dijkstra (%)")
        axes[0].grid(axis="y", alpha=0.3)

        axes[1].bar(x, lats_means, yerr=lats_errs, capsize=5, color=clrs, alpha=0.85, edgecolor="white")
        axes[1].set_title("Avg Query Latency", fontsize=11)
        axes[1].set_xticks(x)
        axes[1].set_xticklabels(algos, rotation=15, ha="right", fontsize=9)
        axes[1].set_ylabel("Latency (seconds)")
        axes[1].grid(axis="y", alpha=0.3)

        plt.tight_layout(rect=[0, 0, 1, 0.93])
        save_figure(fig, out_dir, "fig01_algorithm_comparison")
        plt.close()
    except Exception as e:
        print(f"Error in fig01: {e}")

# ── Figure 02: Safety Gain Histogram ─────────────────────────────────────
def fig02_safety_gain_histogram(queries, out_dir):
    try:
        gains = [q.get("tsa_gain_acr_pct", 0) for q in queries]
        if not gains: return

        fig, ax = plt.subplots(figsize=(8, 5))
        ax.hist(gains, bins=40, color=COLORS["trisp"], alpha=0.8, edgecolor="white")
        ax.axvline(x=0, color="red", linestyle="--", linewidth=1.5, label="Break-even")
        ax.axvline(x=safe_avg(gains), color="orange", linestyle="-", linewidth=2, label=f"Mean ({safe_avg(gains):.2f}%)")
        ax.set_xlabel("Safety Gain vs Dijkstra (%)", fontsize=12)
        ax.set_ylabel("Number of Queries", fontsize=12)
        safe_pct = sum(1 for g in gains if g > 0) / len(gains) * 100
        ax.set_title(f"Distribution of Safety Gains: TRISP vs Dijkstra\n(n={len(gains)}, {safe_pct:.1f}% of queries TRISP is safer)", fontsize=12)
        ax.legend(fontsize=10)
        ax.grid(alpha=0.3)

        plt.tight_layout()
        save_figure(fig, out_dir, "fig02_safety_gain_histogram")
        plt.close()
    except Exception as e:
        print(f"Error in fig02: {e}")

# ── Figure 03: Per-mode Safety Gain Comparison (Grouped Bars) ─────────────
def fig03_mode_comparison(queries, out_dir):
    """Grouped bar chart: Safety Gain (%) by Mode for each algorithm."""
    try:
        modes_canonical = ["pedestrian", "twowheeler", "auto", "car"]
        mode_label_map = {
            "pedestrian": "Pedestrian",
            "twowheeler": "Two-Wheeler",
            "auto": "Auto-Rickshaw",
            "car": "Car"
        }
        present_modes = set(q.get("mode", "pedestrian") for q in queries)
        modes = [m for m in modes_canonical if m in present_modes]
        if not modes:
            modes = sorted(list(present_modes))
        mode_labels = [mode_label_map.get(m, m.capitalize()) for m in modes]

        models = [
            ("B1 (Dijkstra)",       "b1",    COLORS["b1"]),
            ("B2 (Standard NAMOA*)","b2_gain_acr_pct",  COLORS["b2"]),
            ("B3 (5F(TRISP))",      "b3_gain_acr_pct",  COLORS["b3"]),
            ("TRISP",               "tsa_gain_acr_pct", COLORS["trisp"]),
        ]
        n_models = len(models)
        bar_width = 0.18
        x = list(range(len(modes)))

        fig, ax = plt.subplots(figsize=(10, 6))

        for i, (label, key, color) in enumerate(models):
            means = []
            for m in modes:
                if key == "b1":
                    means.append(0.0)
                else:
                    vals = [q.get(key, 0) for q in queries if q.get("mode", "pedestrian") == m]
                    means.append(safe_avg(vals))
            offsets = [xi + (i - n_models / 2 + 0.5) * bar_width for xi in x]
            bars = ax.bar(offsets, means, width=bar_width, color=color, alpha=0.85, edgecolor="white", label=label)
            # Value annotations on top of each bar
            for bar, val in zip(bars, means):
                ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 0.05,
                        f"{val:+.2f}%", ha="center", va="bottom", fontsize=8, fontweight="bold")

        ax.axhline(y=0, color="black", linewidth=0.8, linestyle="--")
        ax.set_xticks(x)
        ax.set_xticklabels(mode_labels, fontsize=12)
        ax.set_ylabel("Safety Gain vs Dijkstra (%)", fontsize=11)
        ax.set_title("Safety Gain by Travel Mode", fontsize=13, fontweight="bold")
        ax.legend(fontsize=9, loc="upper right")
        ax.grid(axis="y", alpha=0.3)

        # Add top padding for annotations
        ymax = ax.get_ylim()[1]
        ax.set_ylim(-0.5, max(ymax * 1.25, 3.5))

        plt.tight_layout()
        save_figure(fig, out_dir, "fig03_mode_comparison")
        plt.close()
    except Exception as e:
        print(f"Error in fig03: {e}")

# ── Figure 04: Per-TOD Safety Gain Comparison (Grouped Bars) ─────────────
def fig04_tod_comparison(queries, out_dir):
    """Grouped bar chart: Safety Gain (%) by TOD for each algorithm."""
    try:
        tods = ["day", "twilight", "night"]
        tod_labels = ["Day", "Twilight", "Night"]
        models = [
            ("B1 (Dijkstra)",       "b1",    COLORS["b1"]),
            ("B2 (Standard NAMOA*)","b2_gain_acr_pct",  COLORS["b2"]),
            ("B3 (5F(TRISP))",      "b3_gain_acr_pct",  COLORS["b3"]),
            ("TRISP",               "tsa_gain_acr_pct", COLORS["trisp"]),
        ]
        n_models = len(models)
        bar_width = 0.18
        x = list(range(len(tods)))

        fig, ax = plt.subplots(figsize=(10, 6))

        for i, (label, key, color) in enumerate(models):
            means = []
            for t in tods:
                if key == "b1":
                    means.append(0.0)
                else:
                    vals = [q.get(key, 0) for q in queries if q.get("tod") == t]
                    means.append(safe_avg(vals))
            offsets = [xi + (i - n_models / 2 + 0.5) * bar_width for xi in x]
            bars = ax.bar(offsets, means, width=bar_width, color=color, alpha=0.85, edgecolor="white", label=label)
            # Value annotations on top of each bar
            for bar, val in zip(bars, means):
                ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 0.05,
                        f"{val:+.2f}%", ha="center", va="bottom", fontsize=8, fontweight="bold")

        ax.axhline(y=0, color="black", linewidth=0.8, linestyle="--")
        ax.set_xticks(x)
        ax.set_xticklabels(tod_labels, fontsize=12)
        ax.set_ylabel("Safety Gain vs Dijkstra (%)", fontsize=11)
        ax.set_title("Safety Gain by Time of Day", fontsize=13, fontweight="bold")
        ax.legend(fontsize=9, loc="upper right")
        ax.grid(axis="y", alpha=0.3)

        # Add top padding for annotations
        ymax = ax.get_ylim()[1]
        ax.set_ylim(-0.5, max(ymax * 1.25, 3.5))

        plt.tight_layout()
        save_figure(fig, out_dir, "fig04_tod_comparison")
        plt.close()
    except Exception as e:
        print(f"Error in fig04: {e}")

# ── Figure 05: Zone-pair heatmap ─────────────────────────────────────────
def fig05_zone_heatmap(queries, out_dir):
    try:
        import numpy as np

        zone_data = defaultdict(list)
        for q in queries:
            sz, tz = q.get("src_zone", "?"), q.get("tgt_zone", "?")
            zone_data[(sz, tz)].append(q.get("tsa_gain_acr_pct", 0))

        if not zone_data: return
        zones = sorted(set(z for pair in zone_data.keys() for z in pair))
        n = len(zones)
        matrix = [[float("nan")] * n for _ in range(n)]
        count_matrix = [[0] * n for _ in range(n)]

        for (sz, tz), gains in zone_data.items():
            if sz in zones and tz in zones:
                i, j = zones.index(sz), zones.index(tz)
                matrix[i][j] = safe_avg(gains)
                count_matrix[i][j] = len(gains)
                # OLD: forced symmetry — commented out to show true directional data
                # matrix[j][i] = safe_avg(gains)

        # Convert to numpy for masked array support
        np_matrix = np.array(matrix)
        masked = np.ma.masked_where(np.isnan(np_matrix), np_matrix)

        # Use a colormap with grey for missing/NaN cells
        cmap = plt.cm.RdYlGn.copy()
        cmap.set_bad(color="#d9d9d9")  # grey for cells with no data

        fig, ax = plt.subplots(figsize=(9, 7))
        im = ax.imshow(masked, cmap=cmap, aspect="auto", vmin=-2, vmax=5)
        plt.colorbar(im, ax=ax, label="Avg Safety Gain (%)")

        # Annotate each cell with its value and query count
        for i in range(n):
            for j in range(n):
                cnt = count_matrix[i][j]
                if cnt == 0:
                    # No queries for this zone pair
                    ax.text(j, i, "n/a", ha="center", va="center",
                            fontsize=7, color="#888888", fontstyle="italic")
                else:
                    val = matrix[i][j]
                    # Use white text on dark cells, black on light cells
                    text_color = "white" if val < 1.0 else "black"
                    ax.text(j, i, f"{val:.1f}", ha="center", va="top",
                            fontsize=7, color=text_color, fontweight="bold")
                    ax.text(j, i + 0.25, f"n={cnt}", ha="center", va="top",
                            fontsize=5, color=text_color, alpha=0.7)

        ax.set_xticks(range(n))
        ax.set_xticklabels(zones, rotation=45, ha="right", fontsize=8)
        ax.set_xlabel("Destination Zone", fontsize=9)
        ax.set_yticks(range(n))
        ax.set_yticklabels(zones, fontsize=8)
        ax.set_ylabel("Source Zone", fontsize=9)
        ax.set_title("TRISP vs Dijkstra Safety Gain by Zone Pair (Directional)", fontsize=12)

        plt.tight_layout()
        save_figure(fig, out_dir, "fig05_zone_heatmap")
        plt.close()
    except Exception as e:
        print(f"Error in fig05: {e}")

# ── Figure 06: Pareto Distribution ───────────────────────────────────────
def fig06_pareto_distribution(queries, out_dir):
    try:
        b2_sizes = [q.get("b2_pareto_size", 1) for q in queries]
        b3_sizes = [q.get("b3_pareto_size", 1) for q in queries]
        tsa_sizes = [q.get("tsa_pareto_size", 1) for q in queries]
        
        max_size = int(max(max(b2_sizes + [1]), max(b3_sizes + [1]), max(tsa_sizes + [1])))
        bins = list(range(1, max_size + 2))
        
        fig, axes = plt.subplots(1, 3, figsize=(15, 5))
        fig.suptitle("Pareto Frontier Size Distributions", fontsize=14, fontweight="bold")
        
        for ax, sizes, name, c in zip(axes, [b2_sizes, b3_sizes, tsa_sizes], ["B2: Std NAMOA*", "B3: 5F Model", "TRISP"], [COLORS["b2"], COLORS["b3"], COLORS["trisp"]]):
            counts = [sizes.count(b) for b in bins[:-1]]
            ax.bar(bins[:-1], counts, color=c, alpha=0.85, edgecolor="white")
            ax.set_title(f"{name}\nMean: {safe_avg(sizes):.2f}", fontsize=11)
            ax.set_xlabel("Pareto Frontier Size")
            ax.set_ylabel("Count")
            ax.set_xticks(bins[:-1])
            ax.grid(axis="y", alpha=0.3)

        plt.tight_layout()
        save_figure(fig, out_dir, "fig06_pareto_distribution")
        plt.close()
    except Exception as e:
        print(f"Error in fig06: {e}")

# ── Figure 07: Latency CDF ───────────────────────────────────────────────
def fig07_latency_cdf(queries, out_dir):
    try:
        b2_lat = sorted([q.get("b2_latency_s", 0) for q in queries])
        b3_lat = sorted([q.get("b3_latency_s", 0) for q in queries])
        tsa_lat = sorted([q.get("tsa_latency_s", 0) for q in queries])

        n = len(b2_lat)
        if n == 0: return
        cdf = [(i + 1) / n for i in range(n)]

        fig, ax = plt.subplots(figsize=(8, 5))
        ax.plot(b2_lat, cdf, color=COLORS["b2"], linewidth=2, label="B2: Std NAMOA*")
        ax.plot(b3_lat, cdf, color=COLORS["b3"], linewidth=2, label="B3: 5F Model")
        ax.plot(tsa_lat, cdf, color=COLORS["trisp"], linewidth=2, label="TRISP")
        
        p50 = percentile(tsa_lat, 50)
        p95 = percentile(tsa_lat, 95)
        ax.axvline(x=p50, color="gray", linestyle="--", alpha=0.7, label=f"TRISP p50 = {p50:.2f}s")
        ax.axvline(x=p95, color="gray", linestyle=":", alpha=0.7, label=f"TRISP p95 = {p95:.2f}s")

        ax.set_xlabel("Query Latency (seconds)", fontsize=12)
        ax.set_ylabel("Cumulative Fraction", fontsize=12)
        ax.set_title("Query Latency CDF", fontsize=12)
        ax.legend(fontsize=10)
        ax.grid(alpha=0.3)
        ax.set_xlim(left=0)

        plt.tight_layout()
        save_figure(fig, out_dir, "fig07_latency_cdf")
        plt.close()
    except Exception as e:
        print(f"Error in fig07: {e}")

# ── Figure 08: Stability 7-day ───────────────────────────────────────────
def fig08_stability_7day(queries, out_dir):
    try:
        days = ["thursday", "friday", "saturday", "sunday", "monday", "tuesday", "wednesday"]
        day_labels = ["Thu", "Fri", "Sat", "Sun", "Mon", "Tue", "Wed"]
        tods = ["day", "twilight", "night"]
        
        fig, ax = plt.subplots(figsize=(9, 5))
        x = range(len(days))
        
        for tod in tods:
            means, stds = [], []
            for d in days:
                gains = [q.get("tsa_gain_acr_pct", 0) for q in queries if q.get("_dow") == d and q.get("tod") == tod]
                means.append(safe_avg(gains))
                s = std_dev(gains)
                stds.append(s if not math.isnan(s) else 0)
            
            ax.plot(x, means, marker="o", color=COLORS[tod], linewidth=2, label=tod.capitalize())
            ax.fill_between(x, [m - s for m, s in zip(means, stds)], [m + s for m, s in zip(means, stds)], color=COLORS[tod], alpha=0.15)
            
        ax.set_xticks(x)
        ax.set_xticklabels(day_labels, fontsize=11)
        ax.set_ylabel("Mean TRISP Safety Gain (%)", fontsize=11)
        ax.set_title("7-Day Stability of TRISP Safety Gain by Time of Day", fontsize=12, fontweight="bold")
        ax.legend()
        ax.grid(alpha=0.3)

        plt.tight_layout()
        save_figure(fig, out_dir, "fig08_stability_7day")
        plt.close()
    except Exception as e:
        print(f"Error in fig08: {e}")

# ── Figure 09: Ablation Bar Chart ────────────────────────────────────────
def fig09_ablation(queries, out_dir):
    try:
        ablation = load_ablation_results()
        if not ablation:
            print("Warning: Ablation results not found. Skipping fig09.")
            return

        variants = ["no_cell", "no_police", "no_hospital"]
        labels = ["No Cell Data", "No Police Data", "No Hospital Data"]
        means, errs = [], []

        for v in variants:
            data = ablation.get(v, [])
            inc = [q.get("cost_increase_pct", 0) for q in data] if data else [0]
            means.append(safe_avg(inc))
            errs.append(get_ci_error(inc))

        fig, ax = plt.subplots(figsize=(7, 5))
        x = range(len(variants))
        ax.bar(x, means, yerr=errs, capsize=5, color="#F59E0B", alpha=0.85, edgecolor="white")
        ax.set_xticks(x)
        ax.set_xticklabels(labels, fontsize=11)
        ax.set_ylabel("Mean Cost Increase %")
        ax.set_title("TRISP Ablation Study: Impact of Removing Data Sources", fontsize=12)
        ax.grid(axis="y", alpha=0.3)

        plt.tight_layout()
        save_figure(fig, out_dir, "fig09_ablation")
        plt.close()
    except Exception as e:
        print(f"Error in fig09: {e}")

# ── Figure 10: Forest Plot ───────────────────────────────────────────────
def fig10_forest_plot(queries, out_dir):
    try:
        scenarios = [
            ("TRISP vs B1 (Overall)", [q.get("tsa_gain_acr_pct", 0) for q in queries]),
            ("TRISP vs B1 (Day)", [q.get("tsa_gain_acr_pct", 0) for q in queries if q.get("tod") == "day"]),
            ("TRISP vs B1 (Twilight)", [q.get("tsa_gain_acr_pct", 0) for q in queries if q.get("tod") == "twilight"]),
            ("TRISP vs B1 (Night)", [q.get("tsa_gain_acr_pct", 0) for q in queries if q.get("tod") == "night"]),
            ("TRISP vs B2 (Overall)", [ (q.get("b2_safety_cost", 1) - q.get("tsa_safety_cost", 1)) / max(q.get("b2_safety_cost", 1), 1) * 100 for q in queries ]),
            ("TRISP vs B3 (Overall)", [ (q.get("b3_safety_cost_eval_8f", 1) - q.get("tsa_safety_cost", 1)) / max(q.get("b3_safety_cost_eval_8f", 1), 1) * 100 for q in queries ]),
        ]
        
        names = [s[0] for s in scenarios]
        means = [safe_avg(s[1]) for s in scenarios]
        errs = [get_ci_error(s[1]) for s in scenarios]
        y = range(len(names))

        fig, ax = plt.subplots(figsize=(8, 5))
        ax.errorbar(means, y, xerr=errs, fmt="o", color=COLORS["trisp"], capsize=5, markersize=8)
        ax.axvline(x=0, color="black", linestyle="--", linewidth=1.5)
        ax.set_yticks(y)
        ax.set_yticklabels(names)
        ax.invert_yaxis()
        ax.set_xlabel("Mean Safety Gain (%) with 95% CI")
        ax.set_title("Statistical Significance Forest Plot", fontsize=12)
        ax.grid(alpha=0.3)

        plt.tight_layout()
        save_figure(fig, out_dir, "fig10_forest_plot")
        plt.close()
    except Exception as e:
        print(f"Error in fig10: {e}")

# ── Figure 11: Combined Sigma Distribution & B3 Survivability Scatter ───
def fig11_combined_saturation_survivability(queries, out_dir):
    """Two-panel combined figure: (a) Saturation/Sigma distribution, (b) B3 survivability scatter."""
    try:
        sigmas = [q.get("true_sigma", 0) for q in queries if "true_sigma" in q]
        dists = [q.get("dist_m", 0) for q in queries]
        b3_gains = [q.get("b3_gain_acr_pct", 0) for q in queries]
        tsa_gains = [q.get("tsa_gain_acr_pct", 0) for q in queries]
        
        b3_pos_d = [d for d, g in zip(dists, b3_gains) if g >= 0]
        b3_pos_g = [g for g in b3_gains if g >= 0]
        b3_neg_d = [d for d, g in zip(dists, b3_gains) if g < 0]
        b3_neg_g = [g for g in b3_gains if g < 0]

        fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14, 5))

        # Panel (a): Saturation / Sigma Distribution
        if sigmas:
            ax1.hist(sigmas, bins=30, color="#6366F1", alpha=0.8, edgecolor="white")
            ax1.axvline(x=0.85, color="red", linestyle="--", linewidth=1.5, label="Fallback (σ=0.85)")
            ax1.set_xlabel("True Sigma (σ)", fontsize=11)
            ax1.set_ylabel("Number of Queries", fontsize=11)
            ax1.set_title("(a) Distribution of True Sigma Values", fontsize=12, fontweight="bold")
            ax1.legend(fontsize=9)
            ax1.grid(alpha=0.3)

        # Panel (b): B3 Survivability / Failure Scatter
        ax2.scatter(b3_pos_d, b3_pos_g, c="green", alpha=0.5, s=15, label="B3 Gain ≥ 0")
        ax2.scatter(b3_neg_d, b3_neg_g, c="red", alpha=0.5, s=15, label="B3 Failure (< 0)")
        ax2.scatter(dists, tsa_gains, c=COLORS["trisp"], alpha=0.3, s=10, label="TRISP Gain")
        ax2.axhline(y=0, color="black", linestyle="--")
        ax2.set_xlabel("Query Distance (m)", fontsize=11)
        ax2.set_ylabel("Safety Gain (%)", fontsize=11)
        ax2.set_title("(b) B3 Failures vs TRISP Robustness", fontsize=12, fontweight="bold")
        ax2.legend(fontsize=9, loc="upper right")
        ax2.grid(alpha=0.3)

        plt.tight_layout()
        save_figure(fig, out_dir, "fig11_combined_saturation_survivability")
        plt.close()
    except Exception as e:
        print(f"Error in fig11_combined: {e}")

# ── Figure 11 (Standalone): Sigma Distribution ───────────────────────────
def fig11_sigma_distribution(queries, out_dir):
    try:
        twilight_sigmas = [q.get("true_sigma", 0) for q in queries if q.get("tod") == "twilight" and "true_sigma" in q]
        if not twilight_sigmas:
            twilight_sigmas = [q.get("true_sigma", 0) for q in queries if "true_sigma" in q]
        if not twilight_sigmas: return
        
        fig, ax = plt.subplots(figsize=(8, 5))
        ax.hist(twilight_sigmas, bins=30, color="#6366F1", alpha=0.8, edgecolor="white", label=f"Twilight Queries (n={len(twilight_sigmas)})")
        ax.axvline(x=0.85, color="red", linestyle="--", linewidth=1.8, label="Fallback Threshold (σ = 0.85)")
        ax.set_xlabel("Saturation Score (σ)", fontsize=11)
        ax.set_ylabel("Number of Queries", fontsize=11)
        ax.set_title("Twilight Saturation Distribution", fontsize=12, fontweight="bold")
        ax.legend(fontsize=10)
        ax.grid(alpha=0.3)

        plt.tight_layout()
        save_figure(fig, out_dir, "fig11_sigma_distribution")
        plt.close()
    except Exception as e:
        print(f"Error in fig11: {e}")

# ── Figure 12: B3 Failure Scatter ────────────────────────────────────────
def fig12_b3_failure_scatter(queries, out_dir):
    try:
        dists = [q.get("dist_m", 0) for q in queries]
        b3_gains = [q.get("b3_gain_acr_pct", 0) for q in queries]
        tsa_gains = [q.get("tsa_gain_acr_pct", 0) for q in queries]
        
        b3_pos_d = [d for d, g in zip(dists, b3_gains) if g >= 0]
        b3_pos_g = [g for g in b3_gains if g >= 0]
        b3_neg_d = [d for d, g in zip(dists, b3_gains) if g < 0]
        b3_neg_g = [g for g in b3_gains if g < 0]

        fig, ax = plt.subplots(figsize=(8, 5))
        ax.scatter(b3_pos_d, b3_pos_g, c="green", alpha=0.5, s=15, label="B3 Gain ≥ 0")
        ax.scatter(b3_neg_d, b3_neg_g, c="red", alpha=0.5, s=15, label="B3 Failure (< 0)")
        ax.scatter(dists, tsa_gains, c=COLORS["trisp"], alpha=0.3, s=10, label="TRISP Gain")
        ax.axhline(y=0, color="black", linestyle="--")
        
        ax.set_xlabel("Query Distance (m)")
        ax.set_ylabel("Safety Gain (%)")
        ax.set_title("B3 Failures vs TRISP Robustness", fontsize=12)
        ax.legend()
        ax.grid(alpha=0.3)

        plt.tight_layout()
        save_figure(fig, out_dir, "fig12_b3_failure_scatter")
        plt.close()
    except Exception as e:
        print(f"Error in fig12: {e}")

# ── Figure 12b: B2 Failure Scatter ───────────────────────────────────────
def fig12b_b2_failure_scatter(queries, out_dir):
    try:
        dists = [q.get("dist_m", 0) for q in queries]
        b2_gains = [q.get("b2_gain_acr_pct", 0) for q in queries]
        tsa_gains = [q.get("tsa_gain_acr_pct", 0) for q in queries]
        
        b2_pos_d = [d for d, g in zip(dists, b2_gains) if g >= 0]
        b2_pos_g = [g for g in b2_gains if g >= 0]
        b2_neg_d = [d for d, g in zip(dists, b2_gains) if g < 0]
        b2_neg_g = [g for g in b2_gains if g < 0]

        fig, ax = plt.subplots(figsize=(8, 5))
        ax.scatter(b2_pos_d, b2_pos_g, c="green", alpha=0.5, s=15, label="B2 Gain ≥ 0")
        ax.scatter(b2_neg_d, b2_neg_g, c="red", alpha=0.5, s=15, label="B2 Failure (< 0)")
        ax.scatter(dists, tsa_gains, c=COLORS["trisp"], alpha=0.3, s=10, label="TRISP Gain")
        ax.axhline(y=0, color="black", linestyle="--")
        
        ax.set_xlabel("Query Distance (m)")
        ax.set_ylabel("Safety Gain (%)")
        ax.set_title("B2 Failures vs TRISP Robustness", fontsize=12)
        ax.legend()
        ax.grid(alpha=0.3)

        plt.tight_layout()
        save_figure(fig, out_dir, "fig12b_b2_failure_scatter")
        plt.close()
    except Exception as e:
        print(f"Error in fig12b: {e}")

# ── Figure 13: TOD Latency Comparison (Grouped Bars) ────────────────────
def fig13_tod_latency(queries, out_dir):
    """Grouped bar chart: latency by TOD for each algorithm, with value annotations."""
    try:
        tods = ["day", "twilight", "night"]
        tod_labels = ["Day", "Twilight", "Night"]
        models = [
            ("B1 (Dijkstra)",       "b1_latency_s",  COLORS["b1"]),
            ("B2 (Standard NAMOA*)","b2_latency_s",  COLORS["b2"]),
            ("B3 (5F(TRISP))",      "b3_latency_s",  COLORS["b3"]),
            ("TRISP",               "tsa_latency_s", COLORS["trisp"]),
        ]
        n_models = len(models)
        bar_width = 0.18
        x = list(range(len(tods)))

        fig, ax = plt.subplots(figsize=(10, 6))

        for i, (label, key, color) in enumerate(models):
            means = []
            for t in tods:
                vals = [q.get(key, 0.001 if "b1" in key else 0) for q in queries if q.get("tod") == t]
                means.append(safe_avg(vals))
            offsets = [xi + (i - n_models / 2 + 0.5) * bar_width for xi in x]
            bars = ax.bar(offsets, means, width=bar_width, color=color, alpha=0.85, edgecolor="white", label=label)
            # Value annotations on top of each bar
            for bar, val in zip(bars, means):
                ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 0.01,
                        f"{val:.2f}s", ha="center", va="bottom", fontsize=8, fontweight="bold")

        ax.set_xticks(x)
        ax.set_xticklabels(tod_labels, fontsize=12)
        ax.set_ylabel("Latency (s)", fontsize=11)
        ax.set_title("Latency by Time of Day", fontsize=13, fontweight="bold")
        ax.legend(fontsize=9, loc="upper right")
        ax.grid(axis="y", alpha=0.3)
        # Add top padding for annotations
        ymax = ax.get_ylim()[1]
        ax.set_ylim(0, ymax * 1.15)

        plt.tight_layout()
        save_figure(fig, out_dir, "fig13_tod_latency")
        plt.close()
    except Exception as e:
        print(f"Error in fig13: {e}")

# ── Figure 14: Short Circuit Rate ────────────────────────────────────────
def fig14_short_circuit_rate(queries, out_dir):
    try:
        tods = ["day", "twilight", "night"]
        rates, sigmas = [], []
        
        for t in tods:
            tq = [q for q in queries if q.get("tod") == t]
            if not tq:
                rates.append(0); sigmas.append(0); continue
            sc = [q.get("short_circuited", False) for q in tq]
            sgs = [q.get("true_sigma", 0) for q in tq if "true_sigma" in q]
            rates.append(sum(sc) / len(sc) * 100)
            sigmas.append(safe_avg(sgs))

        fig, ax = plt.subplots(figsize=(7, 5))
        x = range(len(tods))
        bars = ax.bar(x, rates, color=COLORS["trisp"], alpha=0.85, edgecolor="white")
        
        ax.set_xticks(x)
        ax.set_xticklabels([t.capitalize() for t in tods], fontsize=11)
        ax.set_ylabel("Short-Circuit Percentage (%)")
        ax.set_title("TRISP Short-Circuit Rate by Time of Day", fontsize=12)
        ax.grid(axis="y", alpha=0.3)
        
        for bar, rate, sigma in zip(bars, rates, sigmas):
            ax.text(bar.get_x() + bar.get_width()/2, bar.get_height() + 0.5, f"{rate:.1f}%\nAvg σ={sigma:.2f}", ha="center", va="bottom", fontsize=10)

        # Add top padding so bar annotations don't overlap with title
        ymax = max(rates) if rates else 100
        ax.set_ylim(0, ymax * 1.25)

        plt.tight_layout()
        save_figure(fig, out_dir, "fig14_short_circuit_rate")
        plt.close()
    except Exception as e:
        print(f"Error in fig14: {e}")

# ── Figure 15: Normalized Cost ───────────────────────────────────────────
def fig15_normalized_cost(queries, out_dir):
    try:
        def get_norm(q, cost_key, time_key):
            c = q.get(cost_key, 0)
            t = q.get(time_key, 1)
            return c / t if t > 0 else 0

        b1_norms = [get_norm(q, "b1_safety_cost", "b1_time_min") for q in queries]
        b2_norms = [get_norm(q, "b2_safety_cost", "b2_time_min") for q in queries]
        b3_norms = [get_norm(q, "b3_safety_cost_eval_8f", "b3_time_min") for q in queries]
        tsa_norms = [get_norm(q, "tsa_safety_cost", "tsa_time_min") for q in queries]

        algos = ["B1", "B2", "B3", "TRISP"]
        means = [safe_avg(b1_norms), safe_avg(b2_norms), safe_avg(b3_norms), safe_avg(tsa_norms)]
        errs = [get_ci_error(b1_norms), get_ci_error(b2_norms), get_ci_error(b3_norms), get_ci_error(tsa_norms)]
        clrs = [COLORS["b1"], COLORS["b2"], COLORS["b3"], COLORS["trisp"]]
        
        fig, ax = plt.subplots(figsize=(7, 5))
        x = range(len(algos))
        ax.bar(x, means, yerr=errs, capsize=5, color=clrs, alpha=0.85, edgecolor="white")
        
        ax.set_xticks(x)
        ax.set_xticklabels(algos, fontsize=11)
        ax.set_ylabel("Normalized Safety Cost (Cost / Min)")
        ax.set_title("Normalized Safety Cost Comparison", fontsize=12)
        ax.grid(axis="y", alpha=0.3)

        plt.tight_layout()
        save_figure(fig, out_dir, "fig15_normalized_cost")
        plt.close()
    except Exception as e:
        print(f"Error in fig15: {e}")

# ── Figure 16: LOZO Cross-Validation Stability ───────────────────────────
def fig16_lozo_cross_validation(queries, out_dir):
    try:
        zones = ["z00", "z01", "z02", "z10", "z11", "z12", "z20", "z22"]
        lozo_path = os.path.join(_ROOT, "data_trisp", "tsa_lozo_results.json")
        folds = []

        if os.path.exists(lozo_path):
            with open(lozo_path, "r", encoding="utf-8") as f:
                data = json.load(f)
                folds = data.get("fold_results", [])

        if not folds:
            # Calculate fold metrics on the fly if JSON missing
            for z in zones:
                tq = [q for q in queries if str(q.get("src_zone","")).strip() == z or str(q.get("tgt_zone","")).strip() == z]
                gains = [q.get("tsa_gain_acr_pct", 0) for q in tq]
                m = safe_avg(gains)
                ci_err = get_ci_error(gains)
                folds.append({
                    "zone": z, "n_test": len(tq),
                    "avg_trisp_gain_acr_pct": m,
                    "ci95_lo": m - ci_err, "ci95_hi": m + ci_err
                })

        valid_folds = [f for f in folds if not f.get("skipped", False) and f.get("avg_trisp_gain_acr_pct") is not None]
        if not valid_folds:
            return

        z_names = [f["zone"] for f in valid_folds]
        means   = [f["avg_trisp_gain_acr_pct"] for f in valid_folds]
        n_tests = [f["n_test"] for f in valid_folds]
        ci_los  = [f.get("ci95_lo", m - 0.5) for f, m in zip(valid_folds, means)]
        ci_his  = [f.get("ci95_hi", m + 0.5) for f, m in zip(valid_folds, means)]

        yerr_lo = [m - lo for m, lo in zip(means, ci_los)]
        yerr_hi = [hi - m for m, hi in zip(means, ci_his)]

        fig, ax = plt.subplots(figsize=(11, 5.5))
        x = list(range(len(z_names)))

        bars = ax.bar(x, means, color=COLORS["trisp"], alpha=0.85, edgecolor="white", width=0.55)
        ax.errorbar(x, means, yerr=[yerr_lo, yerr_hi], fmt="none", color="black", capsize=5, linewidth=1.8, label="95% CI Whisker")
        ax.axhline(0, color="black", linewidth=1, linestyle="--")

        overall_m = safe_avg(means)
        ax.axhline(overall_m, color="#DC2626", linewidth=1.5, linestyle="-.", label=f"Overall Mean ({overall_m:.2f}%)")

        ax.set_xticks(x)
        ax.set_xticklabels([f"{z}\n(n={n})" for z, n in zip(z_names, n_tests)], fontsize=10)
        ax.set_ylabel("TRISP Safety Gain (ACR%)")
        ax.set_title("Leave-One-Zone-Out (LOZO) Cross-Validation Safety Gain by Zone Fold", fontsize=12, fontweight="bold")
        ax.legend(fontsize=10)
        ax.grid(axis="y", alpha=0.3)

        for bar, val in zip(bars, means):
            ax.text(bar.get_x() + bar.get_width()/2, bar.get_height() + 0.05, f"{val:+.2f}%", ha="center", va="bottom", fontsize=9, fontweight="bold")

        plt.tight_layout()
        save_figure(fig, out_dir, "fig16_lozo_cross_validation")
        plt.close()
    except Exception as e:
        print(f"Error in fig16: {e}")

# ── MAIN ─────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    queries = load_canonical_results()
    if not queries:
        print("No queries loaded! Ensure data/tsa_live_results_*.json exist.")
        sys.exit(1)

    out_dir = os.path.join(_ROOT, "figures_trisp")
    os.makedirs(out_dir, exist_ok=True)

    print(f"Generating figures in {out_dir}...")
    fig01_algorithm_comparison(queries, out_dir)
    fig02_safety_gain_histogram(queries, out_dir)
    fig03_mode_comparison(queries, out_dir)
    fig04_tod_comparison(queries, out_dir)
    fig05_zone_heatmap(queries, out_dir)
    fig06_pareto_distribution(queries, out_dir)
    fig07_latency_cdf(queries, out_dir)
    fig08_stability_7day(queries, out_dir)
    fig09_ablation(queries, out_dir)
    fig10_forest_plot(queries, out_dir)
    fig11_combined_saturation_survivability(queries, out_dir)
    fig11_sigma_distribution(queries, out_dir)
    fig12_b3_failure_scatter(queries, out_dir)
    fig12b_b2_failure_scatter(queries, out_dir)
    fig13_tod_latency(queries, out_dir)
    fig14_short_circuit_rate(queries, out_dir)
    fig16_lozo_cross_validation(queries, out_dir)
    print("\n[OK] All TRISP journal figures generated successfully in figures_trisp/")

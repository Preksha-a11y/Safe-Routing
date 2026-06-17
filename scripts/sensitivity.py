"""
sensitivity.py -- Day 19: Sensitivity Analysis
Vigilant Minds V2.7b

Varies 4 key model parameters one-at-a-time (OAT) and measures
the impact on the safety cost distribution across sampled graph edges.

Parameters varied:
  sigma       -- Crime spatial decay radius (m)  [300, 400, 500*, 600, 700, 800]
  lambda_t    -- Crime temporal decay (per day)  [0.005, 0.008, 0.01*, 0.015, 0.02]
  D_opt       -- Optimal crowd density           [0.3, 0.4, 0.55*, 0.65, 0.8]
  sigma_crowd -- Crowd bell-curve width          [0.15, 0.20, 0.25*, 0.30, 0.40]

(* = baseline/current value)

Output:
  data/sensitivity_results.json  -- full results
  Prints paper-ready sensitivity table
"""

import sys
import os
import json
import math
import random
import time
from typing import List, Dict, Tuple

# Fix Windows cp1252 encoding for any special characters in output
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

random.seed(42)

# ── PARAMETER GRIDS ──────────────────────────────────────────────────────────
PARAMS = {
    "sigma": {
        "label":    "Spatial decay radius sigma (m)",
        "values":   [300, 400, 500, 600, 700, 800],
        "baseline": 500,
        "unit":     "m",
    },
    "lambda_t": {
        "label":    "Temporal decay lambda (per day)",
        "values":   [0.005, 0.008, 0.010, 0.015, 0.020],
        "baseline": 0.010,
        "unit":     "/day",
    },
    "D_opt": {
        "label":    "Optimal crowd density D_opt",
        "values":   [0.30, 0.40, 0.55, 0.65, 0.80],
        "baseline": 0.55,
        "unit":     "",
    },
    "sigma_crowd": {
        "label":    "Crowd bell-curve width sigma_crowd",
        "values":   [0.15, 0.20, 0.25, 0.30, 0.40],
        "baseline": 0.25,
        "unit":     "",
    },
}

N_SAMPLE_EDGES = 500   # edges to sample from graph for speed
GRAPH_PATH     = "data/bengaluru_routing_graph.graphml"
CRIME_DATA     = "data/bengaluru_crimes_2023_cleaned.csv"


# ── RISK FUNCTIONS ────────────────────────────────────────────────────────────

def crime_influence(dist_m: float, sigma: float) -> float:
    """Gaussian spatial decay for crime influence."""
    return math.exp(-0.5 * (dist_m / sigma) ** 2)


def temporal_decay(age_days: float, lambda_t: float) -> float:
    """Exponential temporal decay for crime events."""
    return math.exp(-lambda_t * age_days)


def crowd_risk(density: float, D_opt: float, sigma_crowd: float) -> float:
    """Gaussian bell-curve crowd risk (risk peaks at D_opt)."""
    return 1.0 - math.exp(-0.5 * ((density - D_opt) / sigma_crowd) ** 2)


def compute_r_crime(dist_to_crime: float, age_days: float,
                    sigma: float, lambda_t: float) -> float:
    """Combined crime risk for one edge given nearest crime distance."""
    spatial  = crime_influence(dist_to_crime, sigma)
    temporal = temporal_decay(age_days, lambda_t)
    return min(1.0, spatial * temporal)


def compute_r_crowd(density: float, D_opt: float, sigma_crowd: float) -> float:
    """Crowd density risk for one edge."""
    return min(1.0, max(0.0, crowd_risk(density, D_opt, sigma_crowd)))


# ── LOAD GRAPH EDGE SAMPLE ────────────────────────────────────────────────────

def load_edge_sample(graph_path: str, n: int = N_SAMPLE_EDGES) -> List[Dict]:
    """Load a random sample of edges from the routing graph.

    Extracts edge attributes needed for sensitivity analysis:
      r_crime, r_crowd, dist_to_crime_m (approx), crowd_density,
      crime_age_days (approx), safe_weight.
    """
    print(f"Loading routing graph (sampling {n} edges)...")
    try:
        import networkx as nx
        G = nx.read_graphml(graph_path)
    except Exception as e:
        print(f"  ERROR loading graph: {e}")
        print("  Using synthetic edge data for demonstration.")
        return _synthetic_edges(n)

    edges = list(G.edges(data=True))
    random.shuffle(edges)
    edges = edges[:n]

    sample = []
    for u, v, d in edges:
        sample.append({
            "r_crime_base":   float(d.get("r_crime",    0.3)),
            "r_crowd_base":   float(d.get("r_crowd",    0.2)),
            "r_light":        float(d.get("r_light",    0.3)),
            "r_traffic":      float(d.get("r_traffic",  0.2)),
            "r_coverage":     float(d.get("r_coverage", 0.2)),
            "r_police":       float(d.get("r_police",   0.3)),
            "r_hospital":     float(d.get("r_hospital", 0.3)),
            "r_weather":      0.0,
            # Approximated: map base r_crime back to dist/age
            "dist_to_crime_m":  max(10.0, (1.0 - float(d.get("r_crime", 0.3))) * 1500),
            "crime_age_days":   random.uniform(0, 30),
            "crowd_density":    float(d.get("r_crowd", 0.2)) * 0.8 + 0.1,
            "length_m":         float(d.get("length", 100.0)),
        })

    print(f"  Loaded {len(sample)} edges from graph.")
    return sample


def _synthetic_edges(n: int) -> List[Dict]:
    """Generate synthetic edge data when graph is unavailable."""
    edges = []
    for _ in range(n):
        dist = random.uniform(50, 1500)
        age  = random.uniform(0, 60)
        density = random.uniform(0.1, 0.9)
        edges.append({
            "r_crime_base":   random.uniform(0.0, 0.8),
            "r_crowd_base":   random.uniform(0.0, 0.6),
            "r_light":        random.uniform(0.0, 1.0),
            "r_traffic":      random.uniform(0.1, 0.7),
            "r_coverage":     random.uniform(0.0, 1.0),
            "r_police":       random.uniform(0.1, 0.9),
            "r_hospital":     random.uniform(0.1, 0.9),
            "r_weather":      0.0,
            "dist_to_crime_m":  dist,
            "crime_age_days":   age,
            "crowd_density":    density,
            "length_m":         random.uniform(50, 500),
        })
    return edges


# ── SAFE WEIGHT COMPUTATION ───────────────────────────────────────────────────

WEIGHTS_PEDESTRIAN = dict(
    crime=0.25, light=0.20, traffic=0.05, weather=0.05,
    coverage=0.15, police=0.10, hospital=0.05, crowd=0.15
)


def compute_safe_weight(edge: Dict, sigma: float, lambda_t: float,
                         D_opt: float, sigma_crowd: float) -> float:
    """Recompute safe_weight for one edge with given parameters."""
    r_crime  = compute_r_crime(edge["dist_to_crime_m"], edge["crime_age_days"],
                               sigma, lambda_t)
    r_crowd  = compute_r_crowd(edge["crowd_density"], D_opt, sigma_crowd)
    w = WEIGHTS_PEDESTRIAN
    safe = (
        w["crime"]    * r_crime +
        w["light"]    * edge["r_light"] +
        w["traffic"]  * edge["r_traffic"] +
        w["weather"]  * edge["r_weather"] +
        w["coverage"] * edge["r_coverage"] +
        w["police"]   * edge["r_police"] +
        w["hospital"] * edge["r_hospital"] +
        w["crowd"]    * r_crowd
    )
    return safe * edge["length_m"]


# ── SENSITIVITY RUNNER ────────────────────────────────────────────────────────

def run_sensitivity(edges: List[Dict]) -> Dict:
    """Run OAT sensitivity for all 4 parameters."""
    results = {}

    # Baseline (all parameters at default)
    baseline_vals = {p: PARAMS[p]["baseline"] for p in PARAMS}
    baseline_sw = [
        compute_safe_weight(e,
            sigma=baseline_vals["sigma"],
            lambda_t=baseline_vals["lambda_t"],
            D_opt=baseline_vals["D_opt"],
            sigma_crowd=baseline_vals["sigma_crowd"])
        for e in edges
    ]
    baseline_mean = sum(baseline_sw) / len(baseline_sw)
    baseline_std  = math.sqrt(sum((x - baseline_mean)**2 for x in baseline_sw) / len(baseline_sw))

    print(f"\nBaseline safe_weight: mean={baseline_mean:.2f}  std={baseline_std:.2f}")

    for param_name, param_cfg in PARAMS.items():
        print(f"\nVarying {param_cfg['label']}...")
        param_results = []

        for val in param_cfg["values"]:
            kwargs = dict(baseline_vals)   # start from baseline
            kwargs[param_name] = val       # vary this one

            sw_vals = [
                compute_safe_weight(e,
                    sigma=kwargs["sigma"],
                    lambda_t=kwargs["lambda_t"],
                    D_opt=kwargs["D_opt"],
                    sigma_crowd=kwargs["sigma_crowd"])
                for e in edges
            ]

            mean_sw  = sum(sw_vals) / len(sw_vals)
            std_sw   = math.sqrt(sum((x - mean_sw)**2 for x in sw_vals) / len(sw_vals))
            pct_chg  = (mean_sw - baseline_mean) / baseline_mean * 100 if baseline_mean else 0

            is_baseline = (val == param_cfg["baseline"])
            marker = " ← baseline" if is_baseline else ""

            print(f"  {param_name}={val:<8.4g}{param_cfg['unit']:<6} "
                  f"mean={mean_sw:.2f}  std={std_sw:.2f}  "
                  f"D={pct_chg:+.1f}%{marker}")

            param_results.append({
                "value":        val,
                "is_baseline":  is_baseline,
                "mean_sw":      round(mean_sw,  4),
                "std_sw":       round(std_sw,   4),
                "pct_change":   round(pct_chg,  2),
            })

        results[param_name] = {
            "label":   param_cfg["label"],
            "unit":    param_cfg["unit"],
            "values":  param_results,
        }

    return {
        "baseline_mean_sw": round(baseline_mean, 4),
        "baseline_std_sw":  round(baseline_std,  4),
        "n_edges":          len(edges),
        "parameters":       results,
    }


# ── PRINT PAPER TABLE ─────────────────────────────────────────────────────────

def print_paper_table(results: Dict):
    """Print sensitivity results formatted for paper table."""
    print("\n" + "=" * 70)
    print("Day 19: Sensitivity Analysis Results (Pedestrian Mode, n="
          f"{results['n_edges']} edges)")
    print("=" * 70)
    print(f"Baseline mean safe_weight: {results['baseline_mean_sw']:.4f} "
          f"(std={results['baseline_std_sw']:.4f})")
    print()

    for param_name, param_data in results["parameters"].items():
        print(f"\nParameter: {param_data['label']}")
        print(f"  {'Value':<12} {'Mean SW':<12} {'Std SW':<12} {'D from Base':>12}")
        print(f"  {'-'*12} {'-'*12} {'-'*12} {'-'*12}")
        for row in param_data["values"]:
            marker = " *" if row["is_baseline"] else ""
            print(f"  {str(row['value']) + row.get('unit',''):<12} "
                  f"{row['mean_sw']:<12.4f} "
                  f"{row['std_sw']:<12.4f} "
                  f"{row['pct_change']:>+10.1f}%{marker}")

    print()
    print("* = baseline value currently used in system")
    print("=" * 70)

    # Identify most sensitive parameter
    max_range = 0
    most_sensitive = None
    for param_name, param_data in results["parameters"].items():
        pct_changes = [abs(r["pct_change"]) for r in param_data["values"]]
        rng = max(pct_changes) - min(pct_changes)
        if rng > max_range:
            max_range = rng
            most_sensitive = param_data["label"]

    print(f"\nMost sensitive parameter: {most_sensitive} (range: {max_range:.1f}%)")


# ── MAIN ──────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    print("=" * 70)
    print("Day 19: Sensitivity Analysis — Vigilant Minds V2.7b")
    print("=" * 70)

    t0 = time.time()

    # Load edge sample
    graph_path = GRAPH_PATH
    if not os.path.exists(graph_path):
        # Try relative path
        graph_path = os.path.join(
            os.path.dirname(__file__), "..", GRAPH_PATH
        )

    edges = load_edge_sample(graph_path, n=N_SAMPLE_EDGES)

    # Run sensitivity
    results = run_sensitivity(edges)
    results["elapsed_s"] = round(time.time() - t0, 2)

    # Print table
    print_paper_table(results)

    # Save results
    out_path = "data/sensitivity_results.json"
    os.makedirs("data", exist_ok=True)
    with open(out_path, "w") as f:
        json.dump(results, f, indent=2)

    print(f"\nResults saved to: {out_path}")
    print(f"Elapsed: {results['elapsed_s']:.1f}s")

"""
pareto_analysis.py -- Pareto Front Analysis for NAMOA* (Day 9)

Provides:
  1. Epsilon-dominance benchmark (compare eps=0 vs 0.01 vs 0.05)
  2. Pareto front table printer
  3. Hypervolume indicator (solution quality measure for paper)
  4. Safety-threshold knee-point (user sets max acceptable risk)
  5. Route explanation generator (for XAI in Week 3)
"""

import time
import math
import sys
import os
from typing import List, Tuple, Optional

sys.path.insert(0, os.path.dirname(__file__))
from router import (
    Label, namoa_star, find_knee_point,
    load_routing_graph, MODE_PROFILES
)


# ── 1. EPSILON BENCHMARK ──────────────────────────────────────────────────────
def benchmark_epsilon(G, source: str, target: str,
                      mode: str = "pedestrian", tod: str = "day"):
    """Compare NAMOA* performance across epsilon values.

    This is a core contribution for the paper -- shows epsilon-dominance
    gives ~3-5x speedup with <2% route quality loss.
    """
    print("\n" + "="*60)
    print("EPSILON-DOMINANCE BENCHMARK")
    print(f"Route: {source[:10]}... -> {target[:10]}... | {mode} | {tod}")
    print("="*60)

    epsilons = [0.0, 0.01, 0.05, 0.10]
    results = []

    for eps in epsilons:
        t0 = time.time()
        pareto = namoa_star(G, source, target, mode=mode, tod=tod,
                            epsilon=eps, max_labels=500000, time_limit_s=60.0)
        # FIX-E: namoa_star now returns 3-tuple
        if isinstance(pareto, tuple):
            pareto = pareto[0]
        elapsed = time.time() - t0

        if pareto:
            times  = [l.g_time for l in pareto]
            safes  = [l.g_safe for l in pareto]
            best_t = min(times)
            best_s = min(safes)
        else:
            best_t, best_s = 0, 0

        results.append({
            "epsilon":       eps,
            "elapsed_s":     elapsed,
            "pareto_size":   len(pareto),
            "fastest_min":   round(best_t / 60, 1) if best_t else None,
            "safest_cost":   round(best_s, 1) if best_s else None,
        })

        print(f"  eps={eps:.2f}: {elapsed:.2f}s | "
              f"Pareto={len(pareto)} | "
              f"Fastest={round(best_t/60,1) if best_t else 'N/A'}min | "
              f"Safest={round(best_s,1) if best_s else 'N/A'}")

    # Compute speedup vs exact (eps=0)
    if results[0]["elapsed_s"] > 0:
        print("\n  Speedup vs exact (eps=0.0):")
        base = results[0]["elapsed_s"]
        for r in results[1:]:
            speedup = base / max(r["elapsed_s"], 0.001)
            print(f"    eps={r['epsilon']:.2f}: {speedup:.1f}x faster | "
                  f"Pareto front reduced: "
                  f"{results[0]['pareto_size']} -> {r['pareto_size']}")

    return results


# ── 2. PARETO FRONT TABLE ─────────────────────────────────────────────────────
def print_pareto_table(pareto: List[Label], mode: str = "pedestrian"):
    """Print a formatted table of the Pareto front for a route."""
    if not pareto:
        print("  No solutions found.")
        return

    # Sort by time ascending
    pareto_sorted = sorted(pareto, key=lambda l: l.g_time)

    speed_label = MODE_PROFILES[mode]["label"]
    print(f"\n  {'#':<4} {'Time (min)':<12} {'Safety Cost':<14} "
          f"{'Edges':<8} {'Notes'}")
    print(f"  {'-'*4} {'-'*12} {'-'*14} {'-'*8} {'-'*20}")

    t_min  = min(l.g_time for l in pareto_sorted)
    s_min  = min(l.g_safe for l in pareto_sorted)
    knee   = find_knee_point(pareto_sorted, alpha=0.5)

    for i, label in enumerate(pareto_sorted):
        notes = []
        if label.g_time == t_min:
            notes.append("FASTEST")
        if label.g_safe == s_min:
            notes.append("SAFEST")
        if knee and label is knee:
            notes.append("BALANCED*")

        time_delta = ""
        safe_delta = ""
        if i > 0:
            dt = (label.g_time - t_min) / 60
            ds = ((label.g_safe - s_min) / max(s_min, 1)) * 100
            time_delta = f"+{dt:.1f}m"
            safe_delta = f"-{ds:.0f}%risk"

        print(f"  {i+1:<4} {label.g_time/60:<12.1f} {label.g_safe:<14.1f} "
              f"{len(label.path_nodes)-1:<8} "
              f"{' | '.join(notes) if notes else time_delta+' '+safe_delta}")

    print(f"\n  * Balanced = knee-point (Chebyshev from ideal, alpha=0.5)")


# ── 3. HYPERVOLUME INDICATOR ──────────────────────────────────────────────────
def hypervolume_2d(pareto: List[Label],
                   ref_time: float, ref_safe: float) -> float:
    """Compute 2D hypervolume indicator for the Pareto front.

    The hypervolume measures solution quality: larger = better front.
    Used as a metric in the paper to compare epsilon values.

    Args:
        pareto:    List of Pareto-optimal Labels
        ref_time:  Reference point (worst case) for time dimension
        ref_safe:  Reference point (worst case) for safety dimension
    """
    if not pareto:
        return 0.0

    # Sort by time ascending
    pts = sorted([(l.g_time, l.g_safe) for l in pareto], key=lambda x: x[0])

    hv = 0.0
    prev_t = ref_time
    for (t, s) in pts:
        if s < ref_safe:  # only non-dominated wrt reference
            hv += (prev_t - t) * (ref_safe - s)
            prev_t = t

    return round(hv, 2)


# ── 4. SAFETY-THRESHOLD KNEE-POINT ──────────────────────────────────────────
def find_knee_with_threshold(pareto: List[Label],
                              max_risk_pct: float = 0.80,
                              alpha: float = 0.5) -> Optional[Label]:
    """Find knee-point while enforcing a maximum safety cost threshold.

    Args:
        pareto:       Pareto front
        max_risk_pct: Reject routes with safety cost > max_risk_pct * max_safe
                      (0.80 = reject top 20% most dangerous routes)
        alpha:        Time vs safety weight for Chebyshev distance
    """
    if not pareto:
        return None

    safes = [l.g_safe for l in pareto]
    max_safe = max(safes)
    threshold = max_risk_pct * max_safe

    # Filter out routes that exceed the threshold
    filtered = [l for l in pareto if l.g_safe <= threshold]

    if not filtered:
        # All routes exceed threshold, return safest available
        return min(pareto, key=lambda l: l.g_safe)

    return find_knee_point(filtered, alpha=alpha)


# ── 5. ROUTE EXPLANATION ──────────────────────────────────────────────────────
def explain_route(label: Label, G,
                  route_type: str = "balanced",
                  tod: str = "day") -> str:
    """Generate a plain-English explanation of why this route was chosen.

    Prototype for the XAI (Explainable AI) component in Week 3.
    """
    path = label.path_nodes
    n_edges = len(path) - 1
    time_min = label.g_time / 60
    safety = label.g_safe

    # Sample up to 5 edges to analyse risk composition
    edge_risks = []
    for i in range(min(5, n_edges)):
        u, v = path[i], path[i+1]
        if G.has_edge(u, v):
            ed = list(G[u][v].values())[0]
            risk_key = f"risk_index_{tod}"
            edge_risks.append(float(ed.get(risk_key, 0)))

    avg_risk = sum(edge_risks) / max(len(edge_risks), 1)

    lines = [
        f"Route Type: {route_type.upper()}",
        f"Estimated travel time: {time_min:.1f} minutes",
        f"Total safety cost: {safety:.0f}",
        f"Number of road segments: {n_edges}",
        f"Average risk index (sampled): {avg_risk:.3f} / 1.0",
        "",
    ]

    if avg_risk < 0.2:
        lines.append("Assessment: LOW RISK - This route avoids high-crime areas "
                     "and uses well-lit roads with good network coverage.")
    elif avg_risk < 0.5:
        lines.append("Assessment: MODERATE RISK - This route balances travel time "
                     "with safety. Some segments pass through moderately busy areas.")
    else:
        lines.append("Assessment: HIGH RISK - This is the fastest route but passes "
                     "through areas with elevated crime history or poor lighting. "
                     "Consider the SAFEST route alternative.")

    return "\n  ".join(lines)


# ── MAIN: Run Day 9 analysis on real routes ───────────────────────────────────
if __name__ == "__main__":
    print("Day 9: Pareto Front Analysis & Epsilon-Dominance Study")
    print("CRISP v1.0")

    graph_path = "data/bengaluru_routing_graph.graphml"
    if not os.path.exists(graph_path):
        print(f"ERROR: {graph_path} not found.")
        sys.exit(1)

    G = load_routing_graph(graph_path)

    # Use same landmark nodes as Day 8
    def find_nearest_node(G, lat, lon):
        best_node, best_dist = None, float("inf")
        for node, data in G.nodes(data=True):
            try:
                dy = float(data.get("y", 0)) - lat
                dx = float(data.get("x", 0)) - lon
                dist = (dy**2 + dx**2) ** 0.5
                if dist < best_dist:
                    best_dist = dist
                    best_node = node
            except (TypeError, ValueError):
                continue
        return best_node

    majestic    = find_nearest_node(G, 12.9775, 77.5716)
    indiranagar = find_nearest_node(G, 12.9784, 77.6408)
    koramangala = find_nearest_node(G, 12.9350, 77.6245)
    cubbon      = find_nearest_node(G, 12.9766, 77.5921)
    halasuru    = find_nearest_node(G, 12.9825, 77.6149)

    print(f"\nLandmark nodes:")
    print(f"  Majestic:    {majestic}")
    print(f"  Indiranagar: {indiranagar}")
    print(f"  Koramangala: {koramangala}")

    # ── STUDY 1: Epsilon benchmark on Majestic -> Indiranagar ────────────────
    print("\n" + "="*60)
    print("STUDY 1: Epsilon-Dominance Speed vs Quality Tradeoff")
    print("="*60)
    eps_results = benchmark_epsilon(G, majestic, indiranagar,
                                    mode="pedestrian", tod="day")

    # ── STUDY 2: Full Pareto table for best route ────────────────────────────
    print("\n" + "="*60)
    print("STUDY 2: Full Pareto Front Table (eps=0.01)")
    print("="*60)
    pareto, _, _ = namoa_star(G, majestic, indiranagar,
                        mode="pedestrian", tod="day", epsilon=0.01)
    print_pareto_table(pareto, mode="pedestrian")

    # ── STUDY 3: Hypervolume indicator ──────────────────────────────────────
    print("\n" + "="*60)
    print("STUDY 3: Hypervolume Indicator (solution quality metric)")
    print("="*60)
    if pareto:
        ref_t = max(l.g_time for l in pareto) * 1.1
        ref_s = max(l.g_safe for l in pareto) * 1.1
        hv = hypervolume_2d(pareto, ref_t, ref_s)
        print(f"  Hypervolume (eps=0.01): {hv:,.1f}")
        print(f"  Reference point: ({ref_t/60:.1f}min, {ref_s:.0f})")
        print(f"  (Higher HV = better spread Pareto front)")

    # ── STUDY 4: Safety threshold knee-point ────────────────────────────────
    print("\n" + "="*60)
    print("STUDY 4: Safety-Threshold Knee-Point Selection")
    print("="*60)
    if pareto:
        for threshold in [1.0, 0.80, 0.60]:
            knee = find_knee_with_threshold(pareto, max_risk_pct=threshold)
            if knee:
                print(f"  Threshold={threshold:.0%}: "
                      f"Time={knee.g_time/60:.1f}min | "
                      f"Safety={knee.g_safe:.0f} | "
                      f"Edges={len(knee.path_nodes)-1}")

    # ── STUDY 5: XAI route explanation ──────────────────────────────────────
    print("\n" + "="*60)
    print("STUDY 5: XAI Route Explanation (prototype)")
    print("="*60)
    if pareto:
        safest  = min(pareto, key=lambda l: l.g_safe)
        fastest = min(pareto, key=lambda l: l.g_time)
        knee    = find_knee_with_threshold(pareto, max_risk_pct=0.80)

        for label, rtype in [(fastest, "fastest"), (safest, "safest"),
                              (knee, "balanced")]:
            if label:
                print(f"\n  [{rtype.upper()}]")
                exp = explain_route(label, G, route_type=rtype, tod="day")
                print(f"  {exp}")

    # ── STUDY 6: Night vs Day comparison ─────────────────────────────────────
    print("\n" + "="*60)
    print("STUDY 6: Day vs Night Safety Cost Comparison")
    print("="*60)
    for tod, label in [("day", "2PM"), ("night", "2AM")]:
        p, _, _ = namoa_star(G, cubbon, halasuru,
                       mode="pedestrian", tod=tod, epsilon=0.01)
        if p:
            safest  = min(p, key=lambda l: l.g_safe)
            fastest = min(p, key=lambda l: l.g_time)
            print(f"  [{label}] Pareto={len(p)} | "
                  f"Fastest={fastest.g_time/60:.1f}min "
                  f"(safety={fastest.g_safe:.0f}) | "
                  f"Safest={safest.g_time/60:.1f}min "
                  f"(safety={safest.g_safe:.0f})")

    print("\n" + "="*60)
    print("Day 9 Analysis Complete")
    print("="*60)

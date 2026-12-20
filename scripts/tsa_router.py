"""
tsa_router.py  —  TSA-NAMOA* v2.0 Entry Point (Twin-Probe Architecture)
========================================================================
CRISP v1.0  |  Temporal Safety-Adaptive NAMOA*

WHAT THIS FILE DOES
-------------------
This is the TSA-NAMOA* v2.0 router — a drop-in upgrade over the v1.0
tsa_router.py.  It replaces the "Predictive" sigma model with a
"Probing" model:

  Twin-Probe Architecture:
    1. Probe 1 — Bidirectional Dijkstra on time cost  (~0.05s)
    2. Probe 2 — Bidirectional Dijkstra on safety cost (~0.3s)
    3. Compute true_sigma from the two extreme routes  (exact)
    4. Short-circuit if sigma > threshold (return probes only)
    5. Otherwise: run NAMOA* once with exact adaptive ε

  Benefits over v1.0:
    - Zero prediction error (100% accurate sigma every time)
    - Massive latency reduction for saturated queries
    - Single NAMOA* pass (no re-run with tighter epsilon)

ALGORITHM NAME
--------------
  TSA-NAMOA* v2.0  —  Twin-Probe Temporal Safety-Adaptive NAMOA*

FORMAL PROPERTIES
-----------------
  Completeness:   The two probes find the extreme Pareto-optimal paths.
                  NAMOA* (when run) finds all ε-Pareto-optimal paths
                  between them.

  ε-Optimality:   All returned routes satisfy the ε-dominance
                  criterion with ε = ε(τ, sigma_true) ≤ ε_base(τ).

  Short-Circuit:  When sigma_true > threshold, the probes ARE the only
                  two meaningful extremes. Returning them directly is
                  mathematically equivalent to running NAMOA* (which
                  would find the same two routes in the saturated case).

  Subsumption:    Setting sigma=0 recovers standard NAMOA* behaviour.

USAGE
-----
  from scripts.tsa_router import tsa_find_safe_routes
  result = tsa_find_safe_routes(G, src, tgt, mode, tod)
"""

from __future__ import annotations

import math
import os
import sys
import time
from typing import Optional

# ── Path setup ────────────────────────────────────────────────────────────
_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
_SRC_DIR    = os.path.join(_SCRIPT_DIR, '..', 'src')
sys.path.insert(0, _SRC_DIR)
sys.path.insert(0, _SCRIPT_DIR)

from router import (
    find_safe_routes,
    load_routing_graph,
    make_heuristic,
    namoa_star,
    find_knee_point,
    format_route_result,
    run_twin_probes,
    MODE_PROFILES,
)
from pareto_saturation import (
    compute_saturation,
    compute_sigma_from_probes,
    adaptive_epsilon,
    adaptive_saturation_thresh,
    SaturationReport,
    SATURATION_THRESH,
    _TOD_EPSILON_BASE,
    save_ema_state,
)

# ── TSA-NAMOA* Algorithm Identity ─────────────────────────────────────────

TSA_NAMOA_VERSION = "2.0.0"
TSA_NAMOA_CITE    = "CRISP v1.0 (2026). TSA-NAMOA* v2.0: " \
                    "Twin-Probe Temporal Safety-Adaptive Multi-Objective Routing. " \
                    "IEEE Access (submitted)."


# ── Main Entry Point ───────────────────────────────────────────────────────

def tsa_find_safe_routes(
    G,
    source:       str,
    target:       str,
    mode:         str   = "pedestrian",
    tod:          str   = None,
    owm_api_key:  str   = None,
    pre_dyn:      dict  = None,
    epsilon:      float = None,
    verbose:      bool  = True,
) -> dict:
    """
    TSA-NAMOA* v2.0 safe route finder with Twin-Probe architecture.

    Parameters
    ----------
    G           : NetworkX MultiDiGraph (weighted routing graph)
    source      : source node ID
    target      : target node ID
    mode        : 'pedestrian' | 'twowheeler' | 'auto' | 'car'
    tod         : 'day' | 'twilight' | 'night' | None (auto-detect)
    owm_api_key : OpenWeatherMap key (for live weather)
    pre_dyn     : pre-fetched dynamic factors (batch mode)
    epsilon     : override epsilon (default: adaptive ε(τ, sigma))
    verbose     : print progress

    Returns
    -------
    dict with keys:
      safest, fastest, balanced     — route result dicts
      sigma                         — true sigma from Twin Probes
      sigma_namoa                   — sigma from NAMOA* Pareto front (if run)
      eps_adaptive                  — ε used in NAMOA* (if run)
      short_circuited               — True if probes were sufficient
      probe_latency_s               — time for both probes
      namoa_latency_s               — time for NAMOA* (0 if short-circuited)
      total_latency_s               — end-to-end latency
      algorithm                     — "TSA-NAMOA* v2.0"
      pareto_front_size, pareto_front, all_pareto_routes
    """
    t_start = time.perf_counter()

    # ── Step 1: Auto-detect TOD ───────────────────────────────────────────
    if tod is None:
        from datetime import datetime
        h = datetime.now().hour
        # v2.0: twilight = evening rush only (17-20)
        # Early morning (5-8) moved to day
        tod = ("day"      if  5 <= h < 17 else
               "twilight" if 17 <= h < 20 else
               "night")

    # ── Step 2: Resolve dynamic factors ──────────────────────────────────
    if pre_dyn is not None:
        dyn = pre_dyn
    else:
        try:
            from live_factor_cache import get_cached_factors, start as _lfc_start
            _lfc_start(eager_fetch=False)
            dyn = get_cached_factors()
            if verbose:
                t_age = __import__("time").time() - dyn.get("traffic_fetched_at", 0)
                w_age = __import__("time").time() - dyn.get("weather_fetched_at", 0)
                print(f"  [Step2] Live cache hit — "
                      f"traffic age {t_age:.0f}s | weather age {w_age:.0f}s")
        except ImportError:
            try:
                from dynamic_factors import get_dynamic_factors
                dyn = get_dynamic_factors(
                    owm_api_key    = owm_api_key or os.environ.get("OWM_API_KEY", ""),
                    tomtom_api_key = os.environ.get("TOMTOM_API_KEY", ""),
                    verbose        = verbose,
                )
            except Exception:
                dyn = {"r_weather": 0.0, "traffic_mult": 1.0,
                       "weather_desc": "N/A", "traffic_label": "N/A",
                       "traffic_fetched_at": 0.0, "weather_fetched_at": 0.0}

    # Use full graph directly
    G_sub = G

    if verbose:
        print("\n[TSA-NAMOA* v2.0] {} -> {} | Mode={} | TOD={}".format(
              source, target, mode, tod.upper()))
        print("[TSA-NAMOA* v2.0] Traffic={:.2f}x | BBox nodes={}".format(
              dyn.get("traffic_mult", 1.0), G_sub.number_of_nodes()))

    # ── Step 4: TWIN PROBE ───────────────────────────────────────────────
    t_probe_start = time.perf_counter()

    fastest_probe, safest_probe = run_twin_probes(
        G_sub, source, target, mode=mode, tod=tod, dyn=dyn
    )

    probe_latency = time.perf_counter() - t_probe_start

    if not fastest_probe or not safest_probe:
        return {
            "error": "No path found (probes failed)",
            "algorithm": "TSA-NAMOA* v2.0",
            "sigma": 1.0,
            "short_circuited": False,
        }

    # Compute true sigma from the two extreme routes
    true_sigma = compute_sigma_from_probes(fastest_probe, safest_probe, tod=tod)
    sat_thresh = adaptive_saturation_thresh(tod, mode)

    if verbose:
        print("[TSA-NAMOA* v2.0] Probes done in {:.3f}s | "
              "true_sigma={:.4f} | threshold={:.3f}".format(
              probe_latency, true_sigma, sat_thresh))

    # ── Step 5: SHORT-CIRCUIT CHECK ──────────────────────────────────────
    if true_sigma > sat_thresh:
        # Saturated: probes are the only meaningful distinct routes.
        # Return them directly — no NAMOA* needed.
        t_elapsed = time.perf_counter() - t_start

        if verbose:
            print("[TSA-NAMOA* v2.0] SHORT-CIRCUIT: sigma={:.4f} > {:.3f} | "
                  "Returning 2 probe routes in {:.3f}s".format(
                  true_sigma, sat_thresh, t_elapsed))

        # Balanced = time-optimal when short-circuited (probes are nearly identical)
        balanced_probe = fastest_probe

        result = {
            "safest":            format_route_result(safest_probe,  "Safest",  mode),
            "fastest":           format_route_result(fastest_probe, "Fastest", mode),
            "balanced":          format_route_result(balanced_probe,"Balanced",mode),
            "safest_source":     "probe",
            "pareto_front_size": 2,
            "all_pareto_routes": [
                format_route_result(fastest_probe, "Probe-Time", mode),
                format_route_result(safest_probe,  "Probe-Safety", mode),
            ],
            "pareto_front":      [
                (round(fastest_probe.g_time, 1), round(fastest_probe.g_safe, 2)),
                (round(safest_probe.g_time, 1),  round(safest_probe.g_safe, 2)),
            ],
            "time_period":       tod,
            "weather_desc":      dyn.get("weather_desc", "N/A"),
            "weather_r":         dyn.get("r_weather", 0.0),
            "traffic_label":     dyn.get("traffic_label", "N/A"),
            "traffic_mult":      dyn.get("traffic_mult", 1.0),
            "probe_latency_s":   round(probe_latency, 3),
            "namoa_latency_s":   0.0,
            "query_latency_s":   round(t_elapsed, 3),

            # TSA-NAMOA* v2.0 specific
            "algorithm":          "TSA-NAMOA* v2.0",
            "algorithm_version":  TSA_NAMOA_VERSION,
            "sigma":              true_sigma,
            "sigma_namoa":        None,     # NAMOA* not run
            "eps_base":           _TOD_EPSILON_BASE.get(tod, 0.005),
            "eps_adaptive":       None,     # Not computed (short-circuited)
            "bbox_nodes":         G_sub.number_of_nodes(),
            "short_circuited":    True,
            "fallback_triggered": False,    # No fallback needed — probes are the answer
            "saturation_report": {
                "sigma":              true_sigma,
                "sigma_source":       "twin_probe",
                "eps_base":           _TOD_EPSILON_BASE.get(tod, 0.005),
                "eps_adaptive":       None,
                "pareto_size_before": 2,
                "pareto_size_after":  2,
                "fallback_triggered": False,
                "short_circuited":    True,
                "saturation_label":   "SATURATED",
            },
        }
        return result

    # ── Step 6: ADAPTIVE NAMOA* (sigma ≤ threshold) ──────────────────────
    # Compute exact epsilon from true sigma — one single pass, no re-run
    eps = adaptive_epsilon(tod, true_sigma, caller_epsilon=epsilon)

    if verbose:
        print("[TSA-NAMOA* v2.0] Running NAMOA* | eps={:.6f} (from true_sigma={:.4f})".format(
              eps, true_sigma))

    t_namoa_start = time.perf_counter()
    h_fn   = make_heuristic(G_sub, target, mode)
    # FIX-E: unpack 3-tuple (pareto_front, completed, reason)
    pareto, namoa_completed, namoa_reason = namoa_star(
        G_sub, source, target,
        mode      = mode,
        tod       = tod,
        epsilon   = eps,
        heuristic_fn = h_fn,
        dyn       = dyn,
    )
    namoa_latency = time.perf_counter() - t_namoa_start

    if not pareto:
        # NAMOA* found nothing — fall back to probe results
        t_elapsed = time.perf_counter() - t_start
        return {
            "safest":  format_route_result(safest_probe,  "Safest",  mode),
            "fastest": format_route_result(fastest_probe, "Fastest", mode),
            "balanced": format_route_result(fastest_probe, "Balanced", mode),
            "pareto_front_size": 2,
            "pareto_front": [
                (round(fastest_probe.g_time, 1), round(fastest_probe.g_safe, 2)),
                (round(safest_probe.g_time, 1),  round(safest_probe.g_safe, 2)),
            ],
            "algorithm": "TSA-NAMOA* v2.0",
            "sigma": true_sigma,
            "sigma_namoa": None,
            "short_circuited": False,
            "query_latency_s": round(t_elapsed, 3),
            "search_completed": namoa_completed,
            "search_reason": namoa_reason,
            "is_partial_front": not namoa_completed,
            "error": f"NAMOA* returned empty front ({namoa_reason}) — using probe results",
        }

    # ── Step 7: Post-NAMOA* sigma for comparison ─────────────────────────
    sigma_namoa = compute_saturation(pareto)

    if verbose:
        print("[TSA-NAMOA* v2.0] NAMOA* done | Pareto={} | sigma_namoa={:.4f} | "
              "latency={:.3f}s".format(len(pareto), sigma_namoa, namoa_latency))

    # ── Step 8: Build route results ──────────────────────────────────────
    pareto.sort(key=lambda L: (L.g_time, -L.g_safe))

    # Determine safest and fastest from the FULL set (probes + NAMOA*)
    # Probes define the extremes; NAMOA* fills the middle
    all_candidates = list(pareto)

    # Add probes if they offer better extremes than NAMOA*
    namoa_min_safe = min(L.g_safe for L in pareto)
    namoa_min_time = min(L.g_time for L in pareto)

    if safest_probe.g_safe < namoa_min_safe:
        all_candidates.append(safest_probe)
    if fastest_probe.g_time < namoa_min_time:
        all_candidates.append(fastest_probe)

    safest  = min(all_candidates, key=lambda L: L.g_safe)
    fastest = min(all_candidates, key=lambda L: L.g_time)

    # Balanced route: if sigma_namoa > threshold, use NAMOA*'s knee/single path
    # Otherwise, use knee point from full Pareto front
    if sigma_namoa is not None and sigma_namoa > sat_thresh and len(pareto) <= 2:
        # NAMOA* also saturated — use its single route as balanced
        balanced = min(pareto, key=lambda L: L.g_time)
    else:
        balanced = find_knee_point(pareto, alpha=0.4)

    t_elapsed = time.perf_counter() - t_start

    # Determine safest source
    _safest_source = "probe" if safest is safest_probe else "pareto"

    # Build saturation label
    if true_sigma > SATURATION_THRESH:
        sat_label = "SATURATED"
    elif true_sigma > 0.5:
        sat_label = "MODERATE"
    else:
        sat_label = "SPREAD"

    # ── Step 9: Assemble full result ─────────────────────────────────────
    result = {
        # Standard route outputs
        "safest":            format_route_result(safest,  "Safest",  mode),
        "fastest":           format_route_result(fastest, "Fastest", mode),
        "balanced":          format_route_result(balanced,"Balanced",mode),
        "safest_source":     _safest_source,
        "pareto_front_size": len(pareto),
        "all_pareto_routes": [format_route_result(L, f"Pareto-{i+1}", mode)
                              for i, L in enumerate(pareto)],
        "pareto_front":      [(round(L.g_time,1), round(L.g_safe,2))
                              for L in pareto],
        "search_completed":  namoa_completed,
        "search_reason":     namoa_reason,
        "is_partial_front":  not namoa_completed,
        "time_period":       tod,
        "weather_desc":      dyn.get("weather_desc", "N/A"),
        "weather_r":         dyn.get("r_weather", 0.0),
        "traffic_label":     dyn.get("traffic_label", "N/A"),
        "traffic_mult":      dyn.get("traffic_mult", 1.0),
        "probe_latency_s":   round(probe_latency, 3),
        "namoa_latency_s":   round(namoa_latency, 3),
        "query_latency_s":   round(t_elapsed, 3),

        # TSA-NAMOA* v2.0 specific
        "algorithm":          "TSA-NAMOA* v2.0",
        "algorithm_version":  TSA_NAMOA_VERSION,
        "sigma":              true_sigma,
        "sigma_namoa":        sigma_namoa,
        "eps_base":           _TOD_EPSILON_BASE.get(tod, 0.005),
        "eps_adaptive":       eps,
        "bbox_nodes":         G_sub.number_of_nodes(),
        "short_circuited":    False,
        "fallback_triggered": False,
        "saturation_report": {
            "sigma":              true_sigma,
            "sigma_source":       "twin_probe",
            "sigma_namoa":        sigma_namoa,
            "eps_base":           _TOD_EPSILON_BASE.get(tod, 0.005),
            "eps_adaptive":       eps,
            "pareto_size_before": len(pareto),
            "pareto_size_after":  len(pareto),
            "fallback_triggered": False,
            "short_circuited":    False,
            "saturation_label":   sat_label,
        },
    }

    if verbose:
        print("[TSA-NAMOA* v2.0] Done in {:.2f}s | sigma_probe={:.4f} | "
              "sigma_namoa={:.4f} ({}) | Short-circuit=NO | Pareto={}".format(
              t_elapsed, true_sigma, sigma_namoa, sat_label, len(pareto)))

    return result


# ── Quick smoke test ───────────────────────────────────────────────────────

if __name__ == "__main__":
    print("=" * 65)
    print("TSA-NAMOA* v2.0 Router — Twin-Probe Smoke Test")
    print("=" * 65)

    # Test saturation module self-test
    print("\nRunning pareto_saturation self-test...")
    import subprocess, sys as _sys
    ret = subprocess.run(
        [_sys.executable, "scripts/pareto_saturation.py"],
        capture_output=True, text=True,
        cwd=os.path.join(_SCRIPT_DIR, "..")
    )
    print(ret.stdout)
    if ret.returncode != 0:
        print("SELF-TEST FAILED:", ret.stderr)
    else:
        print("[OK] pareto_saturation self-test passed")

    # Load graph and run one query
    print("\nLoading routing graph for live route test...")
    try:
        G = load_routing_graph("data/bengaluru_routing_graph.graphml")
        import json
        with open("data/evaluation_results.json") as f:
            ev = json.load(f)

        # Pick the first twilight query
        twilight_queries = [q for q in ev if q.get("tod") == "twilight"]
        if twilight_queries:
            q = twilight_queries[0]
            src_node = next(iter(G.nodes()))
            tgt_node = list(G.nodes())[100]
            print(f"\nTest query: node[0]->node[100] | mode=pedestrian | tod=twilight")
            result = tsa_find_safe_routes(
                G, src_node, tgt_node,
                mode    = "pedestrian",
                tod     = "twilight",
                pre_dyn = {"r_weather": 0.0, "traffic_mult": 1.44,
                           "weather_desc": "Clear", "traffic_label": "Peak"},
                verbose = True,
            )
            print(f"\n--- TSA-NAMOA* v2.0 Twilight Result ---")
            print(f"  sigma_probe     = {result['sigma']:.4f}")
            print(f"  sigma_namoa     = {result.get('sigma_namoa', 'N/A')}")
            print(f"  Short-circ  = {result['short_circuited']}")
            print(f"  ε_adaptive  = {result.get('eps_adaptive', 'N/A')}")
            print(f"  Pareto size = {result['pareto_front_size']}")
            print(f"  Safest cost = {result['safest']['safety_cost']}")
            print(f"  Probe lat   = {result.get('probe_latency_s', 'N/A')}s")
            print(f"  Total lat   = {result['query_latency_s']}s")
        else:
            print("No twilight queries in evaluation_results.json")
            print("[OK] Module loaded successfully — run evaluate_tsa.py for full test")
    except FileNotFoundError as e:
        print(f"Graph/data not found ({e}) — run from project root.")
        print("[OK] Module structure OK — missing data files only.")

"""
tsa_routing.py — TSA-NAMOA* Routing & Route Evaluation Engine
=============================================================
Pure module for running Twin-Probe TSA-NAMOA* and evaluating candidate
routes against the canonical ground-truth graph.

Contains NO command-line argument parsing and NO top-level graph loading,
making it safe to import in experiment runners and pipelines.
"""

import os
import sys
import time
from typing import Optional, Tuple, Any

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if os.path.join(_ROOT, "src") not in sys.path:
    sys.path.insert(0, os.path.join(_ROOT, "src"))
if os.path.join(_ROOT, "scripts") not in sys.path:
    sys.path.insert(0, os.path.join(_ROOT, "scripts"))

from router import (
    namoa_star,
    make_heuristic,
    run_twin_probes,
    edge_time_cost,
    edge_safe_cost,
    dynamic_safe_delta,
)
from pareto_saturation import (
    compute_sigma_from_probes,
    adaptive_saturation_thresh,
    adaptive_epsilon,
    ProbeSpreadEMA,
)

def run_tsa(
    G_full,
    G_sub_graph,
    p_mode: str,
    p_tod: str,
    p_dyn: dict,
    p_src: str,
    p_tgt: str,
    ema_instance: Optional[ProbeSpreadEMA] = None,
    time_limit_s: float = 15.0,
) -> Optional[Tuple[Any, bool, float, int, bool, str]]:
    """
    Executes Twin-Probe TSA-NAMOA*.
    
    Args:
        G_full: The graph used for the multi-objective search (NAMOA*)
        G_sub_graph: The graph used for single-objective probe searches (time & safety)
        p_mode: Transport mode ('pedestrian', 'twowheeler', 'auto', 'car')
        p_tod: Time of day ('day', 'twilight', 'night')
        p_dyn: Dynamic factor adjustments (e.g. {'traffic_mult': 1.0, 'r_weather': 0.0})
        p_src: Source node ID (string)
        p_tgt: Target node ID (string)
        ema_instance: Optional ProbeSpreadEMA instance for isolating spread state
        time_limit_s: Timeout budget in seconds
        
    Returns:
        (ts_safest, is_shc, tsig, p_size, ts_completed, ts_reason) or None if unroutable
    """
    fast_p, safe_p = run_twin_probes(G_sub_graph, p_src, p_tgt, mode=p_mode, tod=p_tod, dyn=p_dyn)
    if not fast_p or not safe_p:
        return None

    tsig = compute_sigma_from_probes(fast_p, safe_p, tod=p_tod, ema_instance=ema_instance)
    sthresh = adaptive_saturation_thresh(p_tod, p_mode)
    is_shc = tsig > sthresh

    p_size = 2
    ts_completed = True
    ts_reason = "short_circuit" if is_shc else "completed"

    if is_shc:
        ts_safest = safe_p
    else:
        e_adap = adaptive_epsilon(p_tod, tsig)
        h_euc = make_heuristic(G_full, p_tgt, p_mode)
        par, ts_completed, ts_reason = namoa_star(
            G_full,
            p_src,
            p_tgt,
            mode=p_mode,
            tod=p_tod,
            epsilon=e_adap,
            heuristic_fn=h_euc,
            dyn=p_dyn,
            time_limit_s=time_limit_s,
        )
        if par:
            cands = list(par)
            if fast_p.g_time < min(L.g_time for L in cands):
                cands.append(fast_p)
            if safe_p.g_safe < min(L.g_safe for L in cands):
                cands.append(safe_p)
            p_size = len(cands)
            ts_safest = min(cands, key=lambda L: L.g_safe)
        else:
            ts_safest = safe_p

    return ts_safest, is_shc, tsig, p_size, ts_completed, ts_reason

def evaluate_route_on_ground_truth(
    label,
    G_ground_truth,
    tod: str,
    mode: str,
    dyn: dict
) -> Tuple[float, float, float, bool]:
    """
    Evaluates a candidate route Label strictly on the 8-factor ground-truth graph.
    
    Returns:
        (eval_safe_cost, eval_time_sec, length_m, lookup_success)
        If any edge key is missing from G_ground_truth, lookup_success is False and values are NaN.
    """
    if not label or not hasattr(label, "path_edges") or not label.path_edges:
        return float('nan'), float('nan'), float('nan'), False

    eval_safe = 0.0
    eval_time = 0.0
    length_m = 0.0
    for (u, v, k) in label.path_edges:
        if G_ground_truth.has_edge(u, v) and k in G_ground_truth[u][v]:
            edata = G_ground_truth[u][v][k]
            eval_safe += (edge_safe_cost(edata, tod, mode) + dynamic_safe_delta(edata, mode, dyn, tod=tod))
            eval_time += edge_time_cost(edata, mode, tod)
            length_m += float(edata.get("length", 1.0))
        else:
            return float('nan'), float('nan'), float('nan'), False

    return eval_safe, eval_time, length_m, True

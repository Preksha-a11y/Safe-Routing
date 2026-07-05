"""
alt_heuristic_helper.py — Combined ALT + Euclidean Heuristic Builder
=====================================================================
CRISP v1.0  |  ALT Landmark Heuristic Integration

Provides a shared helper function that builds a combined heuristic:
  h(n, t) = (max(h_euc_time, h_alt_time), max(h_euc_safe, h_alt_safe))

Used by: tsa_router.py, pareto_saturation.py, evaluate_tsa.py,
         evaluate_tsa_parallel.py

Falls back to Euclidean-only if landmark .pkl files are not found.
"""

from __future__ import annotations

import os
import sys
from typing import Callable, Tuple

# ── Path setup ────────────────────────────────────────────────────────────
_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
_SRC_DIR    = os.path.abspath(os.path.join(_SCRIPT_DIR, '..', 'src'))
_ROOT_DIR   = os.path.abspath(os.path.join(_SCRIPT_DIR, '..'))
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

# ── Module-level cache: avoids reloading .pkl files per query ─────────────
_LH_CACHE: dict = {}   # key: (mode, tod) → LandmarkHeuristic | None

# Default landmarks directory (relative to project root)
_DEFAULT_LANDMARKS_DIR = os.path.join(_ROOT_DIR, "data", "landmarks")


def build_combined_heuristic(
    G,
    target: str,
    mode: str,
    tod: str,
    landmarks_dir: str = None,
    G_full = None,
) -> Callable:
    """
    Build a combined heuristic: h = max(Euclidean, ALT landmark).

    Parameters
    ----------
    G            : NetworkX MultiDiGraph (routing graph)
    target       : Target node ID
    mode         : Transport mode ('pedestrian', 'twowheeler', 'auto', 'car')
    tod          : Time of day ('day', 'twilight', 'night')
    landmarks_dir: Path to directory containing landmark .pkl files

    Returns
    -------
    callable(node, target) -> (h_time, h_safe)
        Combined heuristic function.
        If landmarks unavailable, returns Euclidean-only heuristic.

    Notes
    -----
    - Landmarks are cached at module level; first call loads from disk,
      subsequent calls reuse the cached LandmarkHeuristic instance.
    - For 'twilight' queries: falls back to 'day' landmarks (twilight is
      intermediate between day/night, and landmarks are only precomputed
      for day/night).
    - Thread-safe for read-only access after initial load.
    """
    from router import make_heuristic

    # Fix C: ALT landmarks were precomputed on the full graph.
    # When NAMOA* runs on an ellipse subgraph, the landmark .pkl distances
    # are still valid (they reference node IDs, not subgraph indices).
    # We keep G_full for landmark lookups but use G (the subgraph) for
    # Euclidean coordinate lookups so h_euc is bounded to the subgraph.
    G_lm = G_full if G_full is not None else G

    if landmarks_dir is None:
        landmarks_dir = _DEFAULT_LANDMARKS_DIR

    # Euclidean heuristic built from the subgraph (or full graph if no subgraph)
    h_euc = make_heuristic(G, target, mode)

    # Resolve TOD for landmark lookup:
    # Landmarks are precomputed for 'day' and 'night' only.
    # For 'twilight', fall back to 'day' landmarks.
    lm_tod = tod if tod in ("day", "night") else "day"

    # Load landmark heuristic (cached per mode+tod)
    key = (mode, lm_tod)
    if key not in _LH_CACHE:
        pkl_path = os.path.join(landmarks_dir, f"landmarks_{mode}_{lm_tod}.pkl")
        if os.path.exists(pkl_path):
            try:
                from landmark_heuristic import LandmarkHeuristic
                # Always load with G_lm (full graph) so landmark node IDs resolve
                _LH_CACHE[key] = LandmarkHeuristic.load(pkl_path, G_lm)
            except Exception as e:
                print(f"  [ALT] Warning: Failed to load {pkl_path}: {e}")
                _LH_CACHE[key] = None
        else:
            _LH_CACHE[key] = None

    lh = _LH_CACHE[key]

    if lh is None:
        # Fallback: Euclidean-only (no ALT boost)
        return h_euc

    # Build fast query-specific ALT heuristic for this target
    h_alt = lh.make_query_heuristic(target)

    # Combined: max of both (preserves admissibility)
    def _h_combined(node: str, _target: str) -> Tuple[float, float]:
        he = h_euc(node, _target)
        ha = h_alt(node, _target)
        return (max(he[0], ha[0]), max(he[1], ha[1]))

    return _h_combined


def clear_cache():
    """Clear the landmark cache (useful for testing or graph reload)."""
    _LH_CACHE.clear()

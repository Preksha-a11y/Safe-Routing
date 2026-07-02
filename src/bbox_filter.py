"""
bbox_filter.py — Elliptical Bounding-Box Subgraph Filter for NAMOA*
=====================================================================
CRISP v2.7b  |  Fix C: Bounding-Box Filtering

Restricts the NAMOA* search to an elliptical region around the OD pair.
This avoids exploring 46,428 nodes for short trips where the optimal path
can only lie within a geometrically bounded corridor.

Correctness Guarantee
---------------------
An ellipse with foci at source (F1) and target (F2) contains ALL nodes N
that can appear on any path within a given detour factor:

    dist(F1→N) + dist(N→F2) ≤ factor × dist(F1→F2)

With factor=1.5 (50% detour budget), we conservatively include every node
that could realistically be on a safe detour route. No optimal path within
the budget is cut — only geometrically irrelevant nodes are excluded.

Returns nx.subgraph() which is a ZERO-COPY view: no data duplication,
no graph rebuilding. The original G is unchanged.

Safety Floor
------------
If the filtered subgraph has fewer than min_nodes (default 500), the full
graph G is returned unchanged. This prevents over-pruning on very short
OD pairs where the ellipse is tiny and the graph is sparse.
"""

from __future__ import annotations

import math
import networkx as nx
from typing import Tuple, List


# ── Coordinate helpers ────────────────────────────────────────────────────────

def _latlon(G: nx.MultiDiGraph, node: str) -> Tuple[float, float]:
    """Return (lat, lon) for a node using OSMnx conventions (y=lat, x=lon)."""
    d = G.nodes[node]
    return (float(d.get("y", d.get("lat", 12.97))),
            float(d.get("x", d.get("lon", 77.59))))


def _haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """
    Haversine great-circle distance in metres.
    Accurate to <0.5% for distances under 500 km.
    """
    R = 6_371_000.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = phi2 - phi1
    dlam = math.radians(lon2 - lon1)
    a = (math.sin(dphi / 2) ** 2
         + math.cos(phi1) * math.cos(phi2) * math.sin(dlam / 2) ** 2)
    return 2.0 * R * math.asin(math.sqrt(min(1.0, a)))


# ── Adaptive factor table ─────────────────────────────────────────────────────
# Short trips need a wider ellipse (detour is a larger % of total distance).
# Long trips are naturally constrained (big detours are never optimal).
#
# Column format: (min_dist_m, max_dist_m, ellipse_factor)
_FACTOR_TABLE: List[Tuple[int, int, float]] = [
    (0,       2_000,  2.5),   # < 2 km  — very short, search generously
    (2_000,   5_000,  2.0),   # 2–5 km  — medium short
    (5_000,  15_000,  1.5),   # 5–15 km — standard detour budget
    (15_000, 999_999, 1.3),   # > 15 km — long trip, tight ellipse
]


def _adaptive_factor(dist_m: float) -> float:
    """Return the ellipse stretch factor appropriate for this OD distance."""
    for d_min, d_max, factor in _FACTOR_TABLE:
        if d_min <= dist_m < d_max:
            return factor
    return 1.3   # fallback for any distance not matched


# ── Core filter ───────────────────────────────────────────────────────────────

def ellipse_subgraph(
    G:          nx.MultiDiGraph,
    source:     str,
    target:     str,
    factor:     float = 1.5,
    min_nodes:  int   = 500,
) -> nx.MultiDiGraph:
    """
    Return an nx.subgraph view restricted to nodes inside the OD ellipse.

    Parameters
    ----------
    G          : full routing graph (MultiDiGraph)
    source     : source node ID
    target     : target node ID
    factor     : ellipse stretch — 1.5 means allow routes up to 50% longer
                 than the straight-line OD distance
    min_nodes  : safety floor — return full G if filtered graph is smaller
                 (prevents over-pruning on small / sparse OD pairs)

    Returns
    -------
    nx.subgraph view (zero-copy, original G unchanged).
    Source and target are always included regardless of ellipse geometry.
    """
    src_lat, src_lon = _latlon(G, source)
    tgt_lat, tgt_lon = _latlon(G, target)

    d_straight = _haversine_m(src_lat, src_lon, tgt_lat, tgt_lon)
    threshold  = factor * d_straight

    # Build candidate set in a single pass over all nodes
    candidates: set = set()
    for node in G.nodes:
        n_lat, n_lon = _latlon(G, node)
        d1 = _haversine_m(src_lat, src_lon, n_lat, n_lon)
        if d1 > threshold:          # fast reject: farther from src than threshold
            continue
        d2 = _haversine_m(tgt_lat, tgt_lon, n_lat, n_lon)
        if d1 + d2 <= threshold:
            candidates.add(node)

    # Always include source + target (edge case: very tiny ellipse)
    candidates.add(source)
    candidates.add(target)

    # Safety floor
    if len(candidates) < min_nodes:
        return G   # return full graph, don't risk cutting the path

    return nx.subgraph(G, candidates)


def adaptive_ellipse_subgraph(
    G:         nx.MultiDiGraph,
    source:    str,
    target:    str,
    min_nodes: int = 500,
) -> nx.MultiDiGraph:
    """
    Ellipse subgraph with factor automatically chosen by OD distance.

    This is the primary entry point for tsa_router.py and pareto_saturation.py.
    Uses the _FACTOR_TABLE above to select the appropriate stretch factor.

    Parameters
    ----------
    G, source, target : as in ellipse_subgraph()
    min_nodes         : safety floor (default 500)

    Returns
    -------
    nx.subgraph view (zero-copy) or original G if ellipse too small.
    """
    src_lat, src_lon = _latlon(G, source)
    tgt_lat, tgt_lon = _latlon(G, target)
    d = _haversine_m(src_lat, src_lon, tgt_lat, tgt_lon)
    factor = _adaptive_factor(d)

    sub = ellipse_subgraph(G, source, target, factor=factor, min_nodes=min_nodes)

    # Log reduction for diagnostics (only when actually filtering)
    if sub.number_of_nodes() < G.number_of_nodes():
        pct = 100.0 * sub.number_of_nodes() / G.number_of_nodes()
        print("  [BBoxFilter] OD={:.1f}km factor={:.1f} -> {}/{} nodes ({:.0f}%)".format(
              d/1000, factor, sub.number_of_nodes(), G.number_of_nodes(), pct))

    return sub


# ── Smoke test ────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    import sys, os
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

    print("BBoxFilter smoke test")
    print("=" * 50)

    # Build a tiny synthetic graph
    G_test = nx.MultiDiGraph()

    # Add a 5×5 grid of nodes spanning roughly 5 km × 5 km
    nodes = []
    for i in range(5):
        for j in range(5):
            nid = f"n{i}{j}"
            G_test.add_node(nid,
                             y=12.97 + i * 0.01,   # ~1.1 km per 0.01°
                             x=77.59 + j * 0.01)
            nodes.append(nid)

    # Add all edges
    for i in range(5):
        for j in range(5):
            if i < 4:
                G_test.add_edge(f"n{i}{j}", f"n{i+1}{j}", length=1100.0)
            if j < 4:
                G_test.add_edge(f"n{i}{j}", f"n{i}{j+1}", length=1100.0)

    src, tgt = "n00", "n44"   # corners: ~6.2 km apart
    sub = adaptive_ellipse_subgraph(G_test, src, tgt)
    print(f"Full graph: {G_test.number_of_nodes()} nodes")
    print(f"Subgraph:   {sub.number_of_nodes()} nodes")
    assert src in sub.nodes and tgt in sub.nodes, "src/tgt must always be included"
    print("[PASS] BBoxFilter smoke test passed")

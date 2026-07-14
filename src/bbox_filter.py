"""
bbox_filter.py — Elliptical bounding-box subgraph for NAMOA* search.
Creates a subgraph view (zero-copy) of nodes within an ellipse defined
by source and target foci. Reduces NAMOA* search space for short-medium
distance queries without affecting correctness.
"""
import math
import networkx as nx
from typing import Tuple

def _latlon(G: nx.MultiDiGraph, node: str) -> Tuple[float, float]:
    """Return (lat, lon) for a node."""
    d = G.nodes[node]
    return float(d.get("y", d.get("lat", 12.97))), \
           float(d.get("x", d.get("lon", 77.59)))


def _haversine_m(lat1, lon1, lat2, lon2) -> float:
    """Haversine distance in metres with math domain error protection."""
    if any(v is None for v in (lat1, lon1, lat2, lon2)):
        return float('inf')
    R = 6_371_000.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = phi2 - phi1
    dlam = math.radians(lon2 - lon1)
    a = math.sin(dphi/2)**2 + math.cos(phi1)*math.cos(phi2)*math.sin(dlam/2)**2
    return 2 * R * math.asin(min(1.0, math.sqrt(max(0.0, a))))


def ellipse_subgraph(
    G:       nx.MultiDiGraph,
    source:  str,
    target:  str,
    factor:  float = 1.5,
    min_nodes: int = 500,
) -> nx.MultiDiGraph:
    """
    Return a subgraph view restricted to nodes within an ellipse
    around source and target.
    """
    src_lat, src_lon = _latlon(G, source)
    tgt_lat, tgt_lon = _latlon(G, target)

    # Straight-line OD distance (metres)
    d_straight = _haversine_m(src_lat, src_lon, tgt_lat, tgt_lon)
    threshold = factor * d_straight
    half_major_axis = threshold / 2.0

    # Bounding box coordinates calculation for fast pre-filtering
    center_lat = (src_lat + tgt_lat) / 2.0
    center_lon = (src_lon + tgt_lon) / 2.0

    lat_bound = half_major_axis / 110000.0
    max_lat_abs = max(abs(src_lat), abs(tgt_lat)) + lat_bound
    cos_factor = math.cos(math.radians(max_lat_abs))
    if cos_factor < 0.01:
        lon_bound = 360.0
    else:
        lon_bound = half_major_axis / (110000.0 * cos_factor)

    lat_min, lat_max = center_lat - lat_bound, center_lat + lat_bound
    lon_min, lon_max = center_lon - lon_bound, center_lon + lon_bound

    # Quick bounding box filter
    candidates = []
    for n, data in G.nodes(data=True):
        lat = data.get("y", data.get("lat"))
        lon = data.get("x", data.get("lon"))
        if lat is not None and lon is not None:
            if lat_min <= lat <= lat_max and lon_min <= lon <= lon_max:
                candidates.append((n, lat, lon))
        else:
            candidates.append((n, None, None))

    # Exact ellipse filter
    filtered_nodes = set()
    for n, n_lat, n_lon in candidates:
        if n_lat is None or n_lon is None:
            filtered_nodes.add(n)
            continue
        d1 = _haversine_m(src_lat, src_lon, n_lat, n_lon)
        d2 = _haversine_m(tgt_lat, tgt_lon, n_lat, n_lon)
        if (d1 + d2) <= threshold:
            filtered_nodes.add(n)

    # Always include src and tgt
    filtered_nodes.add(source)
    filtered_nodes.add(target)

    # Safety floor
    if len(filtered_nodes) < min_nodes:
        return G

    return G.subgraph(filtered_nodes)


_FACTOR_TABLE = [
    (0,      2_000,  3.0),   # < 2 km: very short, allow wide search
    (2_000,  5_000,  2.5),   # 2–5 km: medium short
    (5_000,  15_000, 2.0),   # 5–15 km: standard (was 1.5)
    (15_000, 999999, 1.6),   # > 15 km: long, tight ellipse (was 1.3)
]

def adaptive_ellipse_subgraph(G: nx.MultiDiGraph, source: str, target: str) -> nx.MultiDiGraph:
    """Ellipse subgraph with factor automatically chosen by OD distance."""
    src_lat, src_lon = _latlon(G, source)
    tgt_lat, tgt_lon = _latlon(G, target)
    d = _haversine_m(src_lat, src_lon, tgt_lat, tgt_lon)

    for d_min, d_max, factor in _FACTOR_TABLE:
        if d_min <= d < d_max:
            return ellipse_subgraph(G, source, target, factor=factor)

    return ellipse_subgraph(G, source, target, factor=1.3)


if __name__ == "__main__":
    print("=" * 60)
    print("Bounding Box Filter Module — Standalone Test")
    print("=" * 60)
    G = nx.MultiDiGraph()
    G.add_node("A", lat=12.9716, lon=77.5946)
    G.add_node("B", lat=12.9726, lon=77.5956)
    G.add_node("C", lat=13.5, lon=78.5)
    G.add_edge("A", "B")
    G.add_edge("B", "C")
    sub = adaptive_ellipse_subgraph(G, "A", "B")
    print("Full graph nodes:", list(G.nodes))
    print("Subgraph nodes (should exclude C):", list(sub.nodes))
    assert "C" not in sub.nodes
    print("✅ Bounding Box filter self-test passed")

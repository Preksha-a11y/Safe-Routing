"""
enrich_lighting_overpass.py  —  CRISP v1.0
==========================================
One-time preprocessing script.

What it does:
  1. Fetches ALL street lamp nodes in Bengaluru from Overpass API
  2. For every road edge in the routing graph:
       - Counts lamp nodes within 50m of the edge midpoint
       - Normalises count -> r_light_base score [0.0 (well-lit) to 1.0 (dark)]
  3. Writes r_light_base back into the .graphml routing graph
  4. Saves a summary JSON for paper reporting

After running this, the router uses:
  r_light_effective = r_light_base(Overpass) x r_light_mult(current_hour)

This replaces the coarser OSM 'lit' tag approach with actual lamp density.

Usage:
  python scripts/enrich_lighting_overpass.py
  python scripts/enrich_lighting_overpass.py --radius 75    # 75m search radius
  python scripts/enrich_lighting_overpass.py --dry-run       # first 500 edges only

Runtime:  ~3-8 min (Overpass fetch ~2 min, graph enrichment ~1-5 min)
Output:   data/bengaluru_routing_graph.graphml  (updated in-place)
          data/lighting_enrichment_report.json
"""

import os
import sys
import json
import math
import time
import argparse
import urllib.request
import urllib.error

sys.stdout.reconfigure(encoding="utf-8")

# ── CONFIG ────────────────────────────────────────────────────────────────────
ROOT        = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GRAPH_PATH  = os.path.join(ROOT, "data", "bengaluru_routing_graph.graphml")
REPORT_PATH = os.path.join(ROOT, "data", "lighting_enrichment_report.json")
LAMP_CACHE  = os.path.join(ROOT, "data", "bengaluru_street_lamps.json")

# Bengaluru study area bounding box (65 km²)
# South, West, North, East
BLR_BBOX = (12.85, 77.48, 13.08, 77.72)

OVERPASS_URL  = "https://overpass-api.de/api/interpreter"
SEARCH_RADIUS = 50        # metres — lamps within this distance count
MAX_LAMPS_SAT = 5         # ≥5 lamps within radius → fully lit (r_light_base = 0.0)

# ── CLI (parsed only when run directly, not on import) ───────────────────────


# ── STEP 1: FETCH STREET LAMPS FROM OVERPASS ─────────────────────────────────

def fetch_lamps_overpass(bbox: tuple, timeout: int = 120) -> list:
    """
    Query Overpass API for all street lamp nodes in the bounding box.

    Overpass query fetches:
      - highway=street_lamp  (standard street lights)
      - lit=yes nodes        (any node explicitly marked as lit)

    Returns list of (lat, lon) tuples.
    """
    s, w, n, e = bbox
    query = f"""
    [out:json][timeout:{timeout}];
    (
      node["highway"="street_lamp"]({s},{w},{n},{e});
      node["lit"="yes"]["highway"]({s},{w},{n},{e});
    );
    out body;
    """

    print(f"  Querying Overpass API (bbox: {s},{w},{n},{e})...")
    print(f"  This may take 1-3 minutes...")

    try:
        data = urllib.parse.urlencode({"data": query}).encode()
        req  = urllib.request.Request(
            OVERPASS_URL,
            data=data,
            headers={"User-Agent": "CRISP/1.0 Research (+github.com/Luci-699/Safe---Routing)"}
        )
        with urllib.request.urlopen(req, timeout=timeout + 30) as resp:
            result = json.loads(resp.read().decode("utf-8"))

        lamps = []
        for elem in result.get("elements", []):
            if elem.get("type") == "node":
                lat = elem.get("lat")
                lon = elem.get("lon")
                if lat is not None and lon is not None:
                    lamps.append((float(lat), float(lon)))

        print(f"  Fetched {len(lamps)} street lamp nodes from Overpass")
        return lamps

    except urllib.error.HTTPError as e:
        if e.code == 429:
            print("  [Overpass] Rate limited (429). Waiting 60s and retrying...")
            time.sleep(60)
            return fetch_lamps_overpass(bbox, timeout)
        print(f"  [Overpass] HTTP error {e.code}: {e.reason}")
        return []
    except Exception as ex:
        print(f"  [Overpass] Error: {ex}")
        return []


import urllib.parse  # needed for POST encoding


def load_or_fetch_lamps(force_fetch: bool = False) -> list:
    """Load lamp positions from cache or fetch from Overpass."""
    if not force_fetch and os.path.exists(LAMP_CACHE):
        print(f"  Loading cached lamp data from {LAMP_CACHE}")
        with open(LAMP_CACHE, encoding="utf-8") as f:
            data = json.load(f)
        lamps = [tuple(p) for p in data["lamps"]]
        print(f"  Loaded {len(lamps)} lamps from cache "
              f"(fetched: {data.get('fetched_at', 'unknown')})")
        return lamps

    # Fetch from Overpass
    lamps = fetch_lamps_overpass(BLR_BBOX)

    # Cache to disk
    os.makedirs(os.path.dirname(LAMP_CACHE), exist_ok=True)
    with open(LAMP_CACHE, "w", encoding="utf-8") as f:
        json.dump({
            "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "bbox":       list(BLR_BBOX),
            "count":      len(lamps),
            "lamps":      [[lat, lon] for lat, lon in lamps],
        }, f, indent=2)
    print(f"  Cached {len(lamps)} lamps to {LAMP_CACHE}")
    return lamps


# ── STEP 2: SPATIAL INDEXING ──────────────────────────────────────────────────

def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Haversine distance in metres."""
    R = 6_371_000  # Earth radius in metres
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlam = math.radians(lon2 - lon1)
    a = math.sin(dphi/2)**2 + math.cos(phi1)*math.cos(phi2)*math.sin(dlam/2)**2
    return 2 * R * math.asin(math.sqrt(a))


def build_grid_index(lamps: list, cell_deg: float = 0.005) -> dict:
    """
    Build a grid-based spatial index for fast nearest-lamp queries.

    Divides the bounding box into grid cells (~500m x ~500m at Bengaluru latitude).
    Each cell stores the lamp positions that fall within it.

    Why not KD-tree? No scipy dependency needed — grid is fast enough
    for our use case (~50k lamps, ~45k edges).
    """
    index = {}
    for lat, lon in lamps:
        cell = (int(lat / cell_deg), int(lon / cell_deg))
        if cell not in index:
            index[cell] = []
        index[cell].append((lat, lon))
    return index


def count_lamps_within_radius(lat: float, lon: float,
                               index: dict, radius_m: float,
                               cell_deg: float = 0.005) -> int:
    """
    Count lamp nodes within radius_m metres of (lat, lon).

    Searches neighbouring grid cells to avoid missing edge-of-cell lamps.
    """
    # How many cells to expand search?
    # 0.005 deg lat ≈ 556m, so 1 cell margin is always enough for 50-100m radius
    margin = max(1, int(radius_m / (cell_deg * 111_000)) + 1)

    ci = int(lat / cell_deg)
    cj = int(lon / cell_deg)

    count = 0
    for di in range(-margin, margin + 1):
        for dj in range(-margin, margin + 1):
            cell = (ci + di, cj + dj)
            for lamp_lat, lamp_lon in index.get(cell, []):
                if haversine_m(lat, lon, lamp_lat, lamp_lon) <= radius_m:
                    count += 1
    return count


# ── STEP 3: SCORE COMPUTATION ─────────────────────────────────────────────────

def lamp_count_to_r_light(count: int, max_sat: int = MAX_LAMPS_SAT) -> float:
    """
    Convert lamp count within radius to r_light_base score [0.0, 1.0].

    Inverse relationship:
      0 lamps  → None  (no evidence — keep existing OSM score)
      1 lamp   → r_light_base = 0.7
      2 lamps  → r_light_base = 0.5
      3 lamps  → r_light_base = 0.3
      4 lamps  → r_light_base = 0.15
      ≥5 lamps → r_light_base = 0.0  (well-lit, confirmed by Overpass)

    IMPORTANT: Returns None for 0 lamps.
    OSM street lamp tagging in Indian cities covers only 5-15% of actual lamps.
    Absence of tagged lamps ≠ absence of physical lamps.
    When count=0, we keep the existing OSM highway-type heuristic score.
    """
    if count == 0:
        return None   # no evidence — do NOT overwrite existing score
    return round(max(0.0, 1.0 - count / max_sat), 3)


# ── STEP 4: GRAPH ENRICHMENT ─────────────────────────────────────────────────

def enrich_graph(graph_path: str, lamps: list,
                 radius_m: float, dry_run: bool) -> dict:
    """
    Load routing graph, UPGRADE r_light for edges with confirmed lamps nearby.

    UPGRADE-ONLY strategy:
      - If Overpass finds lamps → LOWER r_light (confirmed well-lit)
      - If Overpass finds 0 lamps → KEEP existing OSM score unchanged
        (absence of tagged lamps ≠ absence of physical lamps in India)

    Returns enrichment statistics for paper reporting.
    """
    try:
        import networkx as nx
    except ImportError:
        print("ERROR: networkx not installed. Run: pip install networkx")
        sys.exit(1)

    print(f"\nLoading graph from {graph_path}...")
    G = nx.read_graphml(graph_path)
    print(f"  Graph loaded: {G.number_of_nodes()} nodes, {G.number_of_edges()} edges")

    # Build spatial index
    print(f"\nBuilding spatial index for {len(lamps)} lamps...")
    t0 = time.time()
    index = build_grid_index(lamps)
    print(f"  Index built in {time.time()-t0:.1f}s "
          f"({len(index)} grid cells)")

    # Process edges
    edges = list(G.edges(data=True))
    if dry_run:
        edges = edges[:500]
        print(f"\n[DRY RUN] Processing first 500 edges only")

    print(f"\nEnriching {len(edges)} edges (radius={radius_m}m)...")
    print(f"  Strategy: UPGRADE-ONLY (only lower r_light when lamps confirmed)")
    t0 = time.time()

    score_dist    = {0: 0, 1: 0, 2: 0, 3: 0, 4: 0, 5: 0}  # lamp count buckets
    r_light_vals  = []
    upgraded      = 0   # edges where overpass IMPROVED the score
    kept_existing = 0   # edges where 0 lamps found, existing score kept
    no_coords     = 0

    for i, (u, v, data) in enumerate(edges):
        if i % 5000 == 0 and i > 0:
            elapsed = time.time() - t0
            rate = i / elapsed
            eta  = (len(edges) - i) / rate if rate > 0 else 0
            print(f"  [{i}/{len(edges)}] {elapsed:.0f}s elapsed, "
                  f"ETA {eta:.0f}s")

        # Get edge midpoint coordinates
        u_data = G.nodes[u]
        v_data = G.nodes[v]

        u_lat = float(u_data.get("y", u_data.get("lat", 0)))
        u_lon = float(u_data.get("x", u_data.get("lon", 0)))
        v_lat = float(v_data.get("y", v_data.get("lat", 0)))
        v_lon = float(v_data.get("x", v_data.get("lon", 0)))

        if u_lat == 0 and u_lon == 0:
            no_coords += 1
            continue

        # Midpoint
        mid_lat = (u_lat + v_lat) / 2.0
        mid_lon = (u_lon + v_lon) / 2.0

        # Count lamps
        count = count_lamps_within_radius(mid_lat, mid_lon, index, radius_m)
        count_key = min(count, 5)
        score_dist[count_key] = score_dist.get(count_key, 0) + 1

        # Compute Overpass-based score (None if no lamps found)
        overpass_score = lamp_count_to_r_light(count)
        old_val = float(data.get("r_light", 0.5))

        if overpass_score is None:
            # No lamps tagged nearby — keep existing OSM-based score
            kept_existing += 1
            r_light_vals.append(old_val)
            # Store lamp count metadata but do NOT change r_light
            edge_ref = G[u][v]
            if G.is_multigraph():
                for key in edge_ref:
                    edge_ref[key]["lamp_count_50m"] = 0
                    edge_ref[key]["r_light_source"] = "osm_heuristic"
            else:
                edge_ref["lamp_count_50m"] = 0
                edge_ref["r_light_source"] = "osm_heuristic"
        else:
            # Lamps found! UPGRADE: use Overpass score only if it's BETTER (lower)
            new_val = min(old_val, overpass_score)
            upgraded += 1
            r_light_vals.append(new_val)

            edge_ref = G[u][v]
            if G.is_multigraph():
                for key in edge_ref:
                    edge_ref[key]["r_light_base"] = overpass_score
                    edge_ref[key]["r_light"]      = new_val
                    edge_ref[key]["lamp_count_50m"] = count
                    edge_ref[key]["r_light_source"] = "overpass_confirmed"
            else:
                edge_ref["r_light_base"] = overpass_score
                edge_ref["r_light"]      = new_val
                edge_ref["lamp_count_50m"] = count
                edge_ref["r_light_source"] = "overpass_confirmed"

    elapsed = time.time() - t0
    print(f"\nEnrichment complete in {elapsed:.1f}s")

    # Stats
    mean_r = sum(r_light_vals) / len(r_light_vals) if r_light_vals else 0
    dark_edges   = sum(1 for v in r_light_vals if v >= 0.8)
    lit_edges    = sum(1 for v in r_light_vals if v <= 0.2)
    partial_edges= sum(1 for v in r_light_vals if 0.2 < v < 0.8)

    print(f"\n  Lighting distribution (final r_light after enrichment):")
    print(f"    Well-lit   (r_light ≤ 0.2): {lit_edges:6d} edges ({lit_edges/len(r_light_vals)*100:.1f}%)")
    print(f"    Partial    (0.2-0.8):        {partial_edges:6d} edges ({partial_edges/len(r_light_vals)*100:.1f}%)")
    print(f"    Dark       (r_light ≥ 0.8): {dark_edges:6d} edges ({dark_edges/len(r_light_vals)*100:.1f}%)")
    print(f"    Mean r_light:                {mean_r:.3f}")
    print(f"    Upgraded by Overpass lamps:   {upgraded:6d} edges ({upgraded/len(r_light_vals)*100:.1f}%)")
    print(f"    Kept existing OSM score:      {kept_existing:6d} edges ({kept_existing/len(r_light_vals)*100:.1f}%)")
    print(f"    Edges without coordinates:    {no_coords}")

    print(f"\n  Lamp count distribution (within {radius_m}m):")
    for k in sorted(score_dist):
        label = f"{'≥5' if k==5 else str(k)} lamps"
        n = score_dist[k]
        bar = "█" * int(n / max(score_dist.values()) * 30)
        print(f"    {label}: {n:6d} {bar}")

    # Save enriched graph
    if not dry_run:
        print(f"\nSaving enriched graph to {graph_path}...")
        nx.write_graphml(G, graph_path)
        print(f"  Saved.")
    else:
        print(f"\n[DRY RUN] Graph NOT saved (remove --dry-run to save)")

    return {
        "timestamp":          time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "total_lamps":        len(lamps),
        "search_radius_m":    radius_m,
        "strategy":           "upgrade_only",
        "total_edges":        len(edges),
        "edges_no_coords":    no_coords,
        "edges_upgraded":     upgraded,
        "edges_kept_existing":kept_existing,
        "mean_r_light":       round(mean_r, 4),
        "pct_well_lit":       round(lit_edges / len(r_light_vals) * 100, 1) if r_light_vals else 0,
        "pct_partial":        round(partial_edges / len(r_light_vals) * 100, 1) if r_light_vals else 0,
        "pct_dark":           round(dark_edges / len(r_light_vals) * 100, 1) if r_light_vals else 0,
        "lamp_count_dist":    score_dist,
        "elapsed_s":          round(elapsed, 1),
        "dry_run":            dry_run,
    }


# ── MAIN ──────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--radius",  type=int, default=SEARCH_RADIUS,
                        help="Search radius in metres (default: 50)")
    parser.add_argument("--dry-run", action="store_true",
                        help="Process only first 500 edges (for testing)")
    parser.add_argument("--no-cache", action="store_true",
                        help="Force re-fetch lamps from Overpass (ignore cache)")
    args = parser.parse_args()
    SEARCH_RADIUS = args.radius
    print("=" * 65)
    print("CRISP v1.0 — Street Lighting Enrichment (Overpass API)")
    print("=" * 65)
    print(f"  Graph:   {GRAPH_PATH}")
    print(f"  Radius:  {SEARCH_RADIUS}m")
    print(f"  Dry run: {args.dry_run}")
    print(f"  Cache:   {'IGNORE (re-fetch)' if args.no_cache else LAMP_CACHE}")
    print()

    if not os.path.exists(GRAPH_PATH):
        print(f"ERROR: Graph not found at {GRAPH_PATH}")
        print("       Run the graph extraction pipeline first.")
        sys.exit(1)

    # Step 1: Get lamp positions
    print("STEP 1: Fetching street lamp positions...")
    lamps = load_or_fetch_lamps(force_fetch=args.no_cache)

    if not lamps:
        print("ERROR: No lamps fetched. Check Overpass API connectivity.")
        sys.exit(1)

    # Step 2: Enrich graph
    print("\nSTEP 2: Enriching graph edges with lamp density scores...")
    report = enrich_graph(GRAPH_PATH, lamps, SEARCH_RADIUS, args.dry_run)

    # Step 3: Save report
    os.makedirs(os.path.dirname(REPORT_PATH), exist_ok=True)
    with open(REPORT_PATH, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    print(f"\nReport saved to {REPORT_PATH}")

    # Summary
    print("\n" + "=" * 65)
    print("SUMMARY")
    print("=" * 65)
    print(f"  Total street lamps fetched:  {report['total_lamps']:,}")
    print(f"  Edges enriched:              {report['total_edges']:,}")
    print(f"  Strategy:                    {report['strategy']}")
    print(f"  Well-lit edges:              {report['pct_well_lit']:.1f}%")
    print(f"  Dark edges:                  {report['pct_dark']:.1f}%")
    print(f"  Mean r_light:                {report['mean_r_light']:.3f}")
    print(f"  Upgraded by Overpass lamps:   {report['edges_upgraded']:,}")
    print(f"  Kept existing OSM score:      {report['edges_kept_existing']:,}")
    print(f"  Time taken:                  {report['elapsed_s']:.1f}s")
    print()
    print("NEXT STEPS:")
    print("  1. Re-run routing evaluation: python scripts/evaluate_tsa.py")
    print("  2. Edges with confirmed lamps now have lower r_light (safer)")
    print("  3. Edges without tagged lamps keep their OSM heuristic score")
    print("  4. r_light_effective = r_light x r_light_mult(current_hour)")
    print("=" * 65)

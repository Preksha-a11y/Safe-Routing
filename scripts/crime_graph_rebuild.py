"""
crime_graph_rebuild.py  --  Daily Crime Graph Rebuild Engine
============================================================
CRISP v2.7c  |  Step 2: Daily Rebuild

Reads crime_events.jsonl (all historical + live crimes), computes
today's temporal weight for every event, resets all edge crime_influence
to 0, re-propagates Gaussian spatial decay via road-network Dijkstra,
re-normalises r_crime, recomputes all three safe_weight_{day/night/twilight},
and saves the result atomically.

Called nightly by decay_scheduler.py at 00:05 IST.
Also callable manually:
    python scripts/crime_graph_rebuild.py
    python scripts/crime_graph_rebuild.py --dry-run
    python scripts/crime_graph_rebuild.py --sigma 400 --lambda 0.008

Design choices
--------------
* Zero-reset: crime_influence is set to 0.0 on EVERY edge before recomputing.
  This correctly removes influence from expired events without needing to track
  which edges each crime affected.
* Atomic save: written to a .tmp file, then os.replace() — the router never
  reads a partially-written graphml.
* All 8 risk factors preserved: only r_crime and safe_weights are updated;
  r_light, r_traffic, r_coverage, r_police, r_medical, r_crowd are unchanged.
* last_rebuild.json written alongside graphml for monitoring/alerting.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
from datetime import datetime, timezone
from typing import Dict, List, Optional

import networkx as nx
import numpy as np

# ── path setup ────────────────────────────────────────────────────────────────
_SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
_ROOT_DIR    = os.path.abspath(os.path.join(_SCRIPTS_DIR, ".."))
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)
if _ROOT_DIR not in sys.path:
    sys.path.insert(0, _ROOT_DIR)

from crime_event_store import load_events, DEFAULT_STORE_PATH, LAMBDA_T

# ── Parameters ────────────────────────────────────────────────────────────────
GRAPH_PATH      = os.path.join(_ROOT_DIR, "data", "bengaluru_routing_graph.graphml")
RESULTS_PATH    = os.path.join(_ROOT_DIR, "data", "last_rebuild.json")
SIGMA_DEFAULT   = 500.0      # road-network Gaussian sigma (metres)
MAX_RADIUS      = 2000.0     # max road distance to propagate influence
PENALTY_MULT_DAY      = 4.0  # day/twilight: unchanged baseline
PENALTY_MULT_TWILIGHT = 4.0
PENALTY_MULT_NIGHT    = 6.0  # night: boosted to amplify safety differentiation
MIN_INFLUENCE   = 1e-4       # prune negligible contributions

# Weight profiles — mode-specific profiles from Table 2 / router.py
WEIGHT_PROFILES = {
    "pedestrian": dict(crime=0.28, light=0.22, traffic=0.12, weather=0.04,
                       coverage=0.12, police=0.10, hospital=0.04, crowd=0.08),
    "twowheeler": dict(crime=0.25, light=0.18, traffic=0.15, weather=0.10,
                       coverage=0.10, police=0.08, hospital=0.05, crowd=0.09),
    "auto":       dict(crime=0.25, light=0.13, traffic=0.14, weather=0.08,
                       coverage=0.10, police=0.10, hospital=0.05, crowd=0.15),
    "car":        dict(crime=0.25, light=0.10, traffic=0.20, weather=0.10,
                       coverage=0.10, police=0.10, hospital=0.05, crowd=0.10),
}
W = WEIGHT_PROFILES["pedestrian"]


# ── Spatial decay (road-network Gaussian) ─────────────────────────────────────
def spatial_decay(road_dist_m: float, sigma: float) -> float:
    """Gaussian decay on road-network distance. Returns 0 beyond MAX_RADIUS."""
    if road_dist_m > MAX_RADIUS:
        return 0.0
    return math.exp(-(road_dist_m ** 2) / (2.0 * sigma ** 2))


# ── Node snapper (KDTree-backed) ──────────────────────────────────────────────
def build_node_snapper(G: nx.MultiDiGraph):
    """
    Build a fast nearest-node lookup function using scipy KDTree.
    Falls back to brute-force numpy if scipy unavailable.
    Returns a callable snap(lat, lon) -> node_id.
    """
    node_ids, lats, lons = [], [], []
    for nid, nd in G.nodes(data=True):
        lat = float(nd.get("y", nd.get("lat", 0)))
        lon = float(nd.get("x", nd.get("lon", 0)))
        if lat != 0 or lon != 0:
            node_ids.append(nid)
            lats.append(lat)
            lons.append(lon)

    coords = np.array(list(zip(lats, lons)))

    try:
        from scipy.spatial import KDTree
        tree = KDTree(coords)
        print("  Node snapper: KDTree ({:,} nodes)".format(len(node_ids)))
        def snap(lat, lon):
            _, idx = tree.query([lat, lon], k=1)
            return node_ids[idx]
    except ImportError:
        lats_arr = np.array(lats)
        lons_arr = np.array(lons)
        print("  Node snapper: brute-force numpy ({:,} nodes)".format(len(node_ids)))
        def snap(lat, lon):
            dists = (lats_arr - lat) ** 2 + (lons_arr - lon) ** 2
            return node_ids[int(np.argmin(dists))]

    return snap


# ── Phase 1: reset + propagate ────────────────────────────────────────────────
def recompute_crime_influence(
    G:       nx.MultiDiGraph,
    events:  List[Dict],
    snap_fn,
    sigma:   float = SIGMA_DEFAULT,
) -> Dict:
    """
    Zero-reset all edge crime_influence, then re-propagate from events.

    For each event:
      influence(edge) += eff_severity × Gaussian(road_dist, sigma)

    Parameters
    ----------
    G       : routing graph (modified in place)
    events  : list of dicts from load_events() — each has eff_severity
    snap_fn : nearest-node callable
    sigma   : Gaussian sigma in metres

    Returns stats dict.
    """
    # ── Reset ──────────────────────────────────────────────────────────────
    print("  Resetting crime_influence on {:,} edges...".format(G.number_of_edges()))
    for u, v, k, data in G.edges(keys=True, data=True):
        data["crime_influence"] = 0.0

    # ── Aggregate eff_severity per snapped node ────────────────────────────
    print("  Snapping {:,} events to road nodes...".format(len(events)))
    node_severity: Dict[str, float] = {}
    snap_failures = 0

    for ev in events:
        try:
            node = snap_fn(float(ev["lat"]), float(ev["lon"]))
            node_severity[node] = (node_severity.get(node, 0.0)
                                   + float(ev["eff_severity"]))
        except Exception:
            snap_failures += 1

    print("  Snapped to {:,} unique nodes "
          "({} failures)".format(len(node_severity), snap_failures))

    # ── Dijkstra + Gaussian propagation ───────────────────────────────────
    print("  Propagating spatial decay (sigma={}m, radius={}m)...".format(
        int(sigma), int(MAX_RADIUS)))
    t0 = time.time()
    processed = 0
    total_influence = 0.0
    n_nodes = len(node_severity)

    for source_node, eff_sev in node_severity.items():
        if source_node not in G.nodes:
            continue
        try:
            sub = nx.ego_graph(G, source_node, radius=MAX_RADIUS, distance="length")
            lengths = nx.single_source_dijkstra_path_length(
                sub, source_node, weight="length")
        except Exception:
            continue

        for nearby_node, road_dist in lengths.items():
            decay = spatial_decay(road_dist, sigma)
            if decay < MIN_INFLUENCE:
                continue
            influence = eff_sev * decay
            total_influence += influence
            for u, v, k, data in G.out_edges(nearby_node, keys=True, data=True):
                data["crime_influence"] += influence

        processed += 1
        if processed % 50 == 0 or processed == n_nodes:
            elapsed = time.time() - t0
            rate = processed / elapsed if elapsed > 0 else 1
            eta  = (n_nodes - processed) / rate if rate > 0 else 0
            print("  [{:4d}/{:4d}] {:.0f}s elapsed | ETA {:.0f}s".format(
                processed, n_nodes, elapsed, eta))

    return {
        "events_processed":  len(events),
        "unique_nodes":      len(node_severity),
        "snap_failures":     snap_failures,
        "total_influence":   round(total_influence, 2),
        "propagate_elapsed": round(time.time() - t0, 1),
    }


# ── Phase 2: re-normalise r_crime + safe_weights ──────────────────────────────
def renormalize_graph(G: nx.MultiDiGraph) -> Dict:
    """
    Re-normalise crime_influence -> r_crime_normalized -> safe_weight_*.

    Preserves all other risk factors (r_light, r_traffic, r_coverage,
    r_police, r_medical, r_crowd_*) unchanged.
    Uses same log-normalisation and weight profile as risk_engine.py.

    Returns stats dict.
    """
    print("  Re-normalising r_crime and safe_weights...")

    max_crime = max(
        (float(d.get("crime_influence", 0.0))
         for u, v, k, d in G.edges(keys=True, data=True)),
        default=1.0
    )
    max_crime = max(max_crime, 1e-9)
    print("  New max crime_influence: {:.4f}".format(max_crime))

    updated = 0
    for u, v, k, data in G.edges(keys=True, data=True):
        raw   = float(data.get("crime_influence", 0.0))
        r_c   = math.log1p(raw) / math.log1p(max_crime)
        data["r_crime_normalized"] = r_c

        # Unchanged factors
        r_light_night   = float(data.get("r_light_night",
                           data.get("r_light", 0.5)))
        r_light_twilight = float(data.get("r_light_twilight",
                            0.5 * float(data.get("r_light", 0.5))))
        r_traffic   = float(data.get("r_traffic",    0.3))
        r_weather   = float(data.get("r_weather",    0.0))
        r_coverage  = float(data.get("r_coverage",   0.5))
        r_police    = float(data.get("r_police",     0.5))
        r_medical   = float(data.get("r_medical",    0.5))
        r_crowd_day      = float(data.get("r_crowd_day",      0.5))
        r_crowd_twilight = float(data.get("r_crowd_twilight", 0.5))
        r_crowd_night    = float(data.get("r_crowd_night",    0.8))

        length = float(data.get("length", 1.0))

        # Calculate routing weights for each mode-specific profile
        for mode_name, w_mode in WEIGHT_PROFILES.items():
            r_day = (w_mode['crime'] * r_c) + \
                    (w_mode['light'] * 0.0) + \
                    (w_mode['traffic'] * r_traffic) + \
                    (w_mode['weather'] * r_weather) + \
                    (w_mode['coverage'] * r_coverage) + \
                    (w_mode['police'] * r_police) + \
                    (w_mode['hospital'] * r_medical) + \
                    (w_mode['crowd'] * r_crowd_day)

            r_twilight = (w_mode['crime'] * r_c) + \
                         (w_mode['light'] * r_light_twilight) + \
                         (w_mode['traffic'] * r_traffic) + \
                         (w_mode['weather'] * r_weather) + \
                         (w_mode['coverage'] * r_coverage) + \
                         (w_mode['police'] * r_police) + \
                         (w_mode['hospital'] * r_medical) + \
                         (w_mode['crowd'] * r_crowd_twilight)

            r_night = (w_mode['crime'] * r_c) + \
                      (w_mode['light'] * r_light_night) + \
                      (w_mode['traffic'] * r_traffic) + \
                      (w_mode['weather'] * r_weather) + \
                      (w_mode['coverage'] * r_coverage) + \
                      (w_mode['police'] * r_police) + \
                      (w_mode['hospital'] * r_medical) + \
                      (w_mode['crowd'] * r_crowd_night)

            r_day = max(0.0, min(1.0, r_day))
            r_twilight = max(0.0, min(1.0, r_twilight))
            r_night = max(0.0, min(1.0, r_night))

            data[f'safe_weight_{mode_name}_day'] = length * (1.0 + (r_day * PENALTY_MULT_DAY))
            data[f'safe_weight_{mode_name}_twilight'] = length * (1.0 + (r_twilight * PENALTY_MULT_TWILIGHT))
            data[f'safe_weight_{mode_name}_night'] = length * (1.0 + (r_night * PENALTY_MULT_NIGHT))

        # Baseline risk (pedestrian profile)
        risk_day = max(0.0, min(1.0,
            W["crime"]    * r_c          +
            W["light"]    * 0.0          +   # daytime — no light penalty
            W["traffic"]  * r_traffic    +
            W["weather"]  * r_weather    +
            W["coverage"] * r_coverage   +
            W["police"]   * r_police     +
            W["hospital"] * r_medical    +
            W["crowd"]    * r_crowd_day
        ))
        risk_twilight = max(0.0, min(1.0,
            W["crime"]    * r_c              +
            W["light"]    * r_light_twilight +
            W["traffic"]  * r_traffic        +
            W["weather"]  * r_weather        +
            W["coverage"] * r_coverage       +
            W["police"]   * r_police         +
            W["hospital"] * r_medical        +
            W["crowd"]    * r_crowd_twilight
        ))
        risk_night = max(0.0, min(1.0,
            W["crime"]    * r_c          +
            W["light"]    * r_light_night +
            W["traffic"]  * r_traffic    +
            W["weather"]  * r_weather    +
            W["coverage"] * r_coverage   +
            W["police"]   * r_police     +
            W["hospital"] * r_medical    +
            W["crowd"]    * r_crowd_night
        ))

        data["risk_index_day"]       = risk_day
        data["risk_index_twilight"]  = risk_twilight
        data["risk_index_night"]     = risk_night

        data["safe_weight_day"]      = data["safe_weight_pedestrian_day"]
        data["safe_weight_twilight"] = data["safe_weight_pedestrian_twilight"]
        data["safe_weight_night"]    = data["safe_weight_pedestrian_night"]

        updated += 1

    print("  Updated {:,} edges".format(updated))
    return {"max_crime_influence": round(max_crime, 4), "edges_updated": updated}


# ── Main rebuild entry point ───────────────────────────────────────────────────
def run_rebuild(
    graph_path:  str = GRAPH_PATH,
    store_path:  str = DEFAULT_STORE_PATH,
    results_path: str = RESULTS_PATH,
    sigma:       float = SIGMA_DEFAULT,
    lambda_t:    float = LAMBDA_T,
    dry_run:     bool = False,
) -> Dict:
    """
    Full rebuild pipeline:
      1. Load events from store (with today's temporal weights)
      2. Load routing graph
      3. Reset + re-propagate crime_influence
      4. Re-normalise r_crime + safe_weights
      5. Atomic graphml save
      6. Write last_rebuild.json

    Returns stats dict.
    Can be called programmatically or via CLI.
    """
    wall_start = time.time()
    ref_date   = datetime.now(timezone.utc).date()

    print("=" * 65)
    print("Crime Graph Rebuild  --  CRISP v2.7c")
    print("  ref_date  : {}".format(ref_date))
    print("  lambda    : {}/day  (half-life {:.0f} days)".format(
        lambda_t, math.log(2) / lambda_t))
    print("  sigma     : {}m  (road-network Gaussian)".format(int(sigma)))
    print("  store     : {}".format(store_path))
    print("  graph     : {}".format(graph_path))
    print("  dry_run   : {}".format(dry_run))
    print("=" * 65)

    # 1. Load events (use dataset's own end-date as reference for historical data)
    events = load_events(store_path, ref_date=ref_date, lambda_t=lambda_t,
                         use_dataset_ref=True)
    if not events:
        print("[Rebuild] WARNING: no events loaded. Graph unchanged.")
        return {"status": "no_events"}

    # 2. Load graph
    print("\nLoading routing graph...")
    t0 = time.time()
    if not os.path.exists(graph_path):
        raise FileNotFoundError("Graph not found: {}".format(graph_path))
    G = nx.read_graphml(graph_path, node_type=str)
    if not isinstance(G, nx.MultiDiGraph):
        G = nx.MultiDiGraph(G)
    print("  Graph: {:,} nodes, {:,} edges  ({:.1f}s)".format(
        G.number_of_nodes(), G.number_of_edges(), time.time() - t0))

    # 3. Build node snapper
    snap_fn = build_node_snapper(G)

    # 4. Recompute crime_influence
    print("\nPhase 1: Reset + propagate crime influence")
    infl_stats = recompute_crime_influence(G, events, snap_fn, sigma)

    # 5. Re-normalise
    print("\nPhase 2: Re-normalise r_crime + safe_weights")
    norm_stats = renormalize_graph(G)

    # 6. Save
    total_elapsed = round(time.time() - wall_start, 1)
    stats = {
        "status":           "ok" if not dry_run else "dry_run",
        "ref_date":         str(ref_date),
        "lambda_per_day":   lambda_t,
        "half_life_days":   round(math.log(2) / lambda_t, 1),
        "sigma_m":          sigma,
        "graph_path":       graph_path,
        "store_path":       store_path,
        "rebuilt_at_utc":   datetime.now(timezone.utc).isoformat(),
        "total_elapsed_s":  total_elapsed,
        **infl_stats,
        **norm_stats,
    }

    if not dry_run:
        tmp_path = graph_path + ".rebuild_tmp"
        print("\nSaving updated graph (atomic)...")
        t_save = time.time()
        nx.write_graphml(G, tmp_path)
        os.replace(tmp_path, graph_path)
        print("  Saved in {:.1f}s -> {}".format(time.time() - t_save, graph_path))

        # Write flag file so router can detect new graph
        flag_path = os.path.join(os.path.dirname(graph_path), "rebuild_done.flag")
        with open(flag_path, "w") as f:
            f.write(stats["rebuilt_at_utc"])

        os.makedirs(os.path.dirname(results_path) or ".", exist_ok=True)
        with open(results_path, "w") as f:
            json.dump(stats, f, indent=2)
        print("  Stats -> {}".format(results_path))
    else:
        print("\n[DRY RUN] Graph NOT saved.")

    print("\n" + "=" * 65)
    print("REBUILD SUMMARY")
    print("=" * 65)
    print("  Events loaded     : {:,}".format(stats.get("events_processed", 0)))
    print("  Unique hotspot nodes: {:,}".format(stats.get("unique_nodes", 0)))
    print("  Edges updated     : {:,}".format(stats.get("edges_updated", 0)))
    print("  Total influence   : {:.2f}".format(stats.get("total_influence", 0)))
    print("  Max crime_infl    : {:.4f}".format(stats.get("max_crime_influence", 0)))
    print("  Total time        : {:.1f}s".format(total_elapsed))
    print("  Status            : {}".format(stats["status"]))
    print("=" * 65)

    return stats


# ── CLI ───────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Daily crime graph rebuild with temporal + spatial decay"
    )
    parser.add_argument("--graph",    default=GRAPH_PATH)
    parser.add_argument("--store",    default=DEFAULT_STORE_PATH)
    parser.add_argument("--results",  default=RESULTS_PATH)
    parser.add_argument("--sigma",    type=float, default=SIGMA_DEFAULT,
                        help="Gaussian sigma metres (default {})".format(SIGMA_DEFAULT))
    parser.add_argument("--lambda",   dest="lambda_t", type=float, default=LAMBDA_T,
                        help="Decay per day (default {})".format(LAMBDA_T))
    parser.add_argument("--dry-run",  action="store_true",
                        help="Compute but do not save updated graph")
    args = parser.parse_args()

    run_rebuild(
        graph_path   = args.graph,
        store_path   = args.store,
        results_path = args.results,
        sigma        = args.sigma,
        lambda_t     = args.lambda_t,
        dry_run      = args.dry_run,
    )

"""
precompute_all_alt.py — Generate ALL landmark .pkl files for ALT heuristic
==========================================================================
Vigilant Minds V2.7b  |  ALT Landmark Heuristic Integration

Generates landmark precomputation files for all mode × tod combinations:
  4 modes  (pedestrian, twowheeler, auto, car)
  × 2 tods (day, night)
  = 8 .pkl files in data/landmarks/

Twilight queries fall back to 'day' landmarks (handled by alt_heuristic_helper.py).

Estimated time: ~5 minutes total (8 × ~40s per Dijkstra pair).
Output: data/landmarks/landmarks_{mode}_{tod}.pkl

USAGE
-----
  python scripts/precompute_all_alt.py
"""

import os
import sys
import time

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_SRC  = os.path.join(_ROOT, "src")
sys.path.insert(0, _SRC)

from router import load_routing_graph
from landmark_heuristic import LandmarkHeuristic

# ── CONFIG ──────────────────────────────────────────────────────────────────
GRAPH_PATH     = os.path.join(_ROOT, "data", "bengaluru_routing_graph.graphml")
LANDMARKS_DIR  = os.path.join(_ROOT, "data", "landmarks")
K_LANDMARKS    = 20

MODES = ["pedestrian", "twowheeler", "auto", "car"]
TODS  = ["day", "night"]


def main():
    print("=" * 65)
    print("ALT Landmark Precomputation — All Mode × TOD Combinations")
    print("=" * 65)

    if not os.path.exists(GRAPH_PATH):
        print(f"\nERROR: Graph file not found: {GRAPH_PATH}")
        print("Please ensure the routing graph is generated first.")
        sys.exit(1)

    print(f"\nLoading routing graph from {GRAPH_PATH}...")
    G = load_routing_graph(GRAPH_PATH)
    print(f"  {G.number_of_nodes():,} nodes | {G.number_of_edges():,} edges")

    os.makedirs(LANDMARKS_DIR, exist_ok=True)

    total = len(MODES) * len(TODS)
    done  = 0
    skipped = 0
    t_total = time.time()

    for mode in MODES:
        for tod in TODS:
            key  = f"{mode}_{tod}"
            path = os.path.join(LANDMARKS_DIR, f"landmarks_{key}.pkl")

            if os.path.exists(path):
                print(f"\n  [{key}] Already exists — skipping")
                skipped += 1
                done += 1
                continue

            print(f"\n{'=' * 60}")
            print(f"  [{done+1}/{total}] Computing: {key}")
            print(f"{'=' * 60}")

            t0 = time.time()
            lh = LandmarkHeuristic(G, k=K_LANDMARKS, mode=mode, tod=tod)
            lh.precompute()
            lh.save(path)
            elapsed = time.time() - t0

            print(f"  [{key}] Done in {elapsed:.1f}s")
            done += 1

    total_elapsed = time.time() - t_total
    print(f"\n{'=' * 65}")
    print(f"PRECOMPUTATION COMPLETE")
    print(f"  Total: {done}/{total} | Skipped: {skipped} | New: {done - skipped}")
    print(f"  Time:  {total_elapsed:.1f}s ({total_elapsed/60:.1f} min)")
    print(f"  Dir:   {LANDMARKS_DIR}")
    print(f"{'=' * 65}")

    # List generated files
    for f in sorted(os.listdir(LANDMARKS_DIR)):
        if f.endswith(".pkl"):
            size_mb = os.path.getsize(os.path.join(LANDMARKS_DIR, f)) / (1024*1024)
            print(f"  ✓ {f} ({size_mb:.1f} MB)")


if __name__ == "__main__":
    main()

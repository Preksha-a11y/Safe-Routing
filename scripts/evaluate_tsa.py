"""
generate_od_pairs.py  -  Generate fixed OD pairs for evaluation
================================================================
CRISP v1.0

Generates and saves reproducible (source, target, mode, tod) tuples
to data/eval_od_pairs.json. These OD pairs are consumed by
evaluate_tsa_live.py for live evaluation runs.

If eval_od_pairs.json already exists, it is loaded and printed
(no overwrite). Pass --force to regenerate.

USAGE
-----
  python scripts/evaluate_tsa.py
  python scripts/evaluate_tsa.py --force
"""

import os, sys, json, argparse

_ROOT   = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_SRC    = os.path.join(_ROOT, "src")
sys.path.insert(0, _SRC)

from router import load_routing_graph
from evaluation import (
    auto_detect_zones, build_zone_node_cache,
    sample_od_pairs, ODPair,
)

# ── CLI ─────────────────────────────────────────────────────────────────
parser = argparse.ArgumentParser(description="Generate fixed OD pairs for evaluation")
parser.add_argument("--force", action="store_true",
                    help="Regenerate even if eval_od_pairs.json already exists")
args = parser.parse_args()

EVAL_MODES = ["pedestrian", "twowheeler", "auto", "car"]
EVAL_TODS  = ["day", "twilight", "night"]
N_OD_PAIRS = 50

od_pairs_path = os.path.join(_ROOT, "data/eval_od_pairs.json")

# ── Load or generate ────────────────────────────────────────────────────
if os.path.exists(od_pairs_path) and not args.force:
    print(f"OD pairs already exist: {od_pairs_path}")
    with open(od_pairs_path, "r") as f:
        raw_pairs = json.load(f)
    od_pairs = [ODPair(**r) for r in raw_pairs]
    print(f"Loaded {len(od_pairs)} OD pairs. Use --force to regenerate.")
else:
    print("Loading graph...")
    G = load_routing_graph(os.path.join(_ROOT, "data/bengaluru_routing_graph.graphml"))

    print("Generating OD pairs...")
    zones      = auto_detect_zones(G, n_zones=8)
    zone_nodes = build_zone_node_cache(G, zones)
    od_pairs   = sample_od_pairs(G, zone_nodes, zones,
                                  n=N_OD_PAIRS * len(EVAL_MODES) * len(EVAL_TODS))

    import dataclasses
    with open(od_pairs_path, "w") as f:
        json.dump([dataclasses.asdict(q) for q in od_pairs], f, indent=2)
    print(f"Saved {len(od_pairs)} OD pairs -> {od_pairs_path}")

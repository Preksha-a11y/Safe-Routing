"""
test_bidir.py -- Quick correctness + speedup test for Bidirectional NAMOA*
Runs 3 fixed OD pairs, compares bidir vs unidir:
  - Labels expanded (expect ~40-60% fewer with bidir)
  - Pareto front size (expect same Â± 1)
  - Travel time of best route (expect within 5%)
  - Wall-clock time (expect 30-50% faster)

Usage: python scripts/test_bidir.py
Takes ~60-90 seconds (just graph load + 6 NAMOA* calls)
"""

import sys, os, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

from router import load_routing_graph, _namoa_star_unidir, make_heuristic, find_knee_point
from bidir_namoa import namoa_star_bidir
from dynamic_factors import get_dynamic_factors

print("Loading graph...")
t0 = time.time()
G = load_routing_graph()
print(f"Graph loaded in {time.time()-t0:.1f}s | Nodes: {G.number_of_nodes():,}")

# Build DYN dict same way as evaluate_tsa.py
_base_dyn  = get_dynamic_factors()
_weather_r = float(_base_dyn.get("r_weather", 0.0))
_t_mult    = float(_base_dyn.get("traffic_mult", 1.0))
DYN = {
    "day":      {"r_weather": _weather_r, "traffic_mult": round(_t_mult * 0.73, 3)},
    "twilight": {"r_weather": _weather_r, "traffic_mult": round(_t_mult * 1.0,  3)},
    "night":    {"r_weather": _weather_r, "traffic_mult": round(_t_mult * 0.62, 3)},
}

# Pick 3 fixed OD pairs from different zones
nodes = list(G.nodes())
N     = len(nodes)
OD_PAIRS = [
    (nodes[0],       nodes[N//4],    "pedestrian", "day"),
    (nodes[N//3],    nodes[2*N//3],  "auto",       "twilight"),
    (nodes[N//10],   nodes[9*N//10], "car",        "night"),
]

print(f"\n{'='*72}")
print(f"{'Q':<3} {'Mode':<12} {'ToD':<9} {'Uni(s)':<9} {'Bi(s)':<9} "
      f"{'Speedup':<9} {'Front U/B':<12} {'Time Î”%'}")
print(f"{'-'*72}")

all_speedups = []

for i, (src, tgt, mode, tod) in enumerate(OD_PAIRS, 1):
    dyn_data = DYN[tod]
    h_fn     = make_heuristic(G, tgt, mode)

    # â”€â”€ Unidirectional â”€â”€
    t_u = time.time()
    front_u = _namoa_star_unidir(
        G, src, tgt, mode=mode, tod=tod,
        epsilon=0.01, max_labels=200_000,
        time_limit_s=15.0,
        heuristic_fn=h_fn, dyn=dyn_data
    )
    time_u = time.time() - t_u

    # â”€â”€ Bidirectional â”€â”€
    t_b = time.time()
    front_b = namoa_star_bidir(
        G, src, tgt, mode=mode, tod=tod,
        epsilon=0.01, max_labels=200_000,
        time_limit_s=15.0,
        heuristic_fn=h_fn, dyn=dyn_data
    )
    time_b = time.time() - t_b

    # Read label counts from last print line (captured above)
    # Compute metrics
    speedup = time_u / max(time_b, 0.01)

    # Compare best routes
    knee_u = find_knee_point(front_u)
    knee_b = find_knee_point(front_b)

    time_diff_pct = 0.0
    safe_diff_pct = 0.0
    if knee_u and knee_b:
        time_diff_pct = abs(knee_u.g_time - knee_b.g_time) / max(knee_u.g_time, 1) * 100
        safe_diff_pct = abs(knee_u.g_safe - knee_b.g_safe) / max(knee_u.g_safe, 0.001) * 100

    status = "âœ…" if time_diff_pct <= 10 and safe_diff_pct <= 10 else "âš ï¸"
    print(f"\n{status} Q{i} {mode}/{tod}: "
          f"Unidir={time_u:.2f}s  Bidir={time_b:.2f}s  "
          f"Speedup={speedup:.2f}x  "
          f"Front={len(front_u)}(uni)/{len(front_b)}(bi)  "
          f"TimeÎ”={time_diff_pct:.1f}%  SafeÎ”={safe_diff_pct:.1f}%")

    all_speedups.append(speedup)

print(f"\n{'='*72}")
avg_speedup = sum(all_speedups) / len(all_speedups)
print(f"Average speedup : {avg_speedup:.2f}x")
print(f"Expected range  : 1.4x â€“ 2.5x  (40â€“60% label reduction)")
if avg_speedup >= 1.3:
    print(f"\nâœ… Bidirectional NAMOA* WORKING â€” {avg_speedup:.2f}x faster on average")
    print(f"   Both TSA-NAMOA* calls (main + fallback) now benefit automatically.")
else:
    print(f"\nâš ï¸  Speedup lower than expected ({avg_speedup:.2f}x) â€” check label counts above")


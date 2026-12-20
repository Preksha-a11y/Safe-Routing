"""
evaluate_tsa_live.py  -  TSA-NAMOA* v2.0 Live Cron Evaluation
==============================================================
CRISP v1.0  |  Twin-Probe Architecture — Real-Time API Evaluation

Designed to be scheduled via cron to run 3× per day at actual TODs:
  - Morning run  (~11:00 AM IST) → tod=day
  - Evening run  (~6:00 PM IST)  → tod=twilight
  - Night run    (~11:00 PM IST) → tod=night

Each run:
  1. Auto-detects the current TOD from system clock
  2. Reads fixed OD pairs from data/eval_od_pairs.json
  3. Filters to queries matching the current TOD (~200 queries)
  4. Uses live_factor_cache for real TomTom traffic + OWM weather
  5. Runs Twin-Probe TSA-NAMOA* v2.0 on each query
  6. Saves results to data/tsa_live_results_{tod}_{dow}.json

CRON SCHEDULE (IST — add to crontab)
-------------------------------------
  0 11 * * * cd /path/to/Safe---Routing && python scripts/evaluate_tsa_live.py
  0 18 * * * cd /path/to/Safe---Routing && python scripts/evaluate_tsa_live.py
  0 23 * * * cd /path/to/Safe---Routing && python scripts/evaluate_tsa_live.py

USAGE
-----
  python scripts/evaluate_tsa_live.py                            # auto-detect TOD and DOW
  python scripts/evaluate_tsa_live.py --dry-run                   # first 10 queries only
  python scripts/evaluate_tsa_live.py --tod night --dow friday   # manual override
"""

import os, sys, json, time, argparse, math
sys.stdout.reconfigure(encoding='utf-8')
from datetime import datetime

_ROOT   = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_SCRIPT = os.path.join(_ROOT, "scripts")
_SRC    = os.path.join(_ROOT, "src")
sys.path.insert(0, _SRC)
sys.path.insert(0, _SCRIPT)

from router import (
    load_routing_graph, namoa_star, make_heuristic,
    edge_time_cost, edge_safe_cost, dynamic_safe_delta,
)
from evaluation import ODPair, baseline_dijkstra
from pareto_saturation import (
    _TOD_EPSILON_BASE, save_ema_state,
    ProbeSpreadEMA,  # FIX-B: isolated EMA instances per algorithm
)

from tsa_routing import run_tsa

def mean(xs): return sum(xs)/len(xs) if xs else 0.0

def parse_args():
    # ── CLI ─────────────────────────────────────────────────────────────────
    parser = argparse.ArgumentParser(description="TSA-NAMOA* v2.0 Live Cron Evaluation")
    parser.add_argument("--dry-run", action="store_true", help="First 10 queries only")
    parser.add_argument("--tod", choices=["day", "twilight", "night"], default=None,
                        help="Override Time-of-Day (default: auto-detected from clock)")
    parser.add_argument("--dow", default=None,
                        help="Override Day-of-Week (e.g. friday, monday; default: auto-detected)")
    return parser.parse_args()


args = parse_args()

# ── Auto-detect TOD and DOW from current time ────────────────────────────
now  = datetime.now()
hour = now.hour
auto_dow = now.strftime('%A').lower()

# v2.0 TOD classification: twilight = evening rush only (17-20)
if 5 <= hour < 17:
    auto_tod = "day"
elif 17 <= hour < 20:
    auto_tod = "twilight"
else:
    auto_tod = "night"

current_tod = args.tod if args.tod else auto_tod
current_dow = args.dow.lower() if args.dow else auto_dow

timestamp_str = now.strftime('%Y-%m-%d_%H%M')
print("=" * 70)
print(f"TSA-NAMOA* v2.0 LIVE Evaluation — {current_tod.upper()} ({current_dow.capitalize()})")
print(f"Time: {now.strftime('%Y-%m-%d %H:%M:%S IST')} (hour={hour})")
print("=" * 70)

# ── Output paths ─────────────────────────────────────────────────────────
if args.dry_run:
    out_path = os.path.join(_ROOT, f"data/tsa_live_dryrun_{current_tod}.json")
    print(f"[DRY-RUN] Output: tsa_live_dryrun_{current_tod}.json")
else:
    out_path = os.path.join(_ROOT, f"data/tsa_live_results_{current_tod}.json")

if os.path.exists(out_path):
    print(f"\n✗ ERROR: Output file already exists: {out_path}")
    print("  Refusing to overwrite existing results file. Please move, rename, or remove it first.")
    sys.exit(1)

# ── Start live factor cache for REAL traffic + weather ───────────────────
try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(_ROOT, ".env"))
except ImportError:
    pass

print("\nStarting live factor cache (TomTom + OWM)...")
try:
    from live_factor_cache import start as _start_cache, get_cached_factors as _gcf
    _start_cache(eager_fetch=True)   # blocks ~1s for first real fetch
    dyn_live = _gcf()
    print(f"  ✓ TomTom traffic : {dyn_live.get('traffic_mult', '?'):.3f}x "
          f"({dyn_live.get('traffic_label', '?')})")
    print(f"  ✓ OWM weather    : {dyn_live.get('weather_desc', '?')} "
          f"(r_weather={dyn_live.get('r_weather', '?')})")
    print(f"  ✓ Traffic source : {dyn_live.get('traffic_source', '?')}")
    print(f"  ✓ Weather source : {dyn_live.get('weather_source', '?')}")
except Exception as _e:
    print(f"  ✗ Live cache unavailable: {_e}")
    print("  → Falling back to direct API calls...")

    # Direct fallback
    import urllib.request
    from dynamic_factors import get_tomtom_api_key
    BLR_LAT, BLR_LON = 12.9716, 77.5946

    traffic_mult = 1.05
    traffic_source = "fallback_default"
    traffic_label = "fallback"
    key = get_tomtom_api_key()
    if key:
        try:
            url = (f"https://api.tomtom.com/traffic/services/4/flowSegmentData/"
                   f"absolute/10/json?point={BLR_LAT},{BLR_LON}&unit=KMPH&key={key}")
            req = urllib.request.Request(url, headers={"User-Agent": "CRISP/1.0"})
            with urllib.request.urlopen(req, timeout=8) as r:
                data = json.loads(r.read())
            ff  = float(data["flowSegmentData"]["freeFlowSpeed"])
            cur = float(data["flowSegmentData"]["currentSpeed"])
            traffic_mult = round(min(ff / max(cur, 1.0), 2.5), 3)
            traffic_source = "tomtom_direct"
            traffic_label = "live_direct"
        except Exception:
            pass

    r_weather, weather_desc = 0.0, "Clear"
    weather_source = "fallback_clear"
    owm_key = os.environ.get("OWM_API_KEY", "")
    if owm_key:
        try:
            url = (f"https://api.openweathermap.org/data/2.5/weather"
                   f"?lat={BLR_LAT}&lon={BLR_LON}&appid={owm_key}&units=metric")
            req = urllib.request.Request(url, headers={"User-Agent": "CRISP/1.0"})
            with urllib.request.urlopen(req, timeout=8) as r:
                data = json.loads(r.read())
            weather_desc = data["weather"][0]["main"]
            rain = data.get("rain", {}).get("1h", 0.0)
            r_weather = round(min(1.0, rain/10.0 + (0.3 if weather_desc in {"Thunderstorm","Snow"} else 0.0)), 3)
            weather_source = "owm_direct"
        except Exception:
            pass

    dyn_live = {
        "r_weather": r_weather, "traffic_mult": traffic_mult,
        "weather_desc": weather_desc, "traffic_label": traffic_label,
        "traffic_source": traffic_source, "weather_source": weather_source,
    }
    print(f"  TomTom traffic : {traffic_mult:.3f}x ({traffic_source})")
    print(f"  OWM weather    : {weather_desc} (r_weather={r_weather}, {weather_source})")

# ── Load graphs ───────────────────────────────────────────────────────────
print("\nLoading routing graphs...")
_graph_8f_path = os.path.join(_ROOT, "data/bengaluru_routing_graph.graphml")
G = load_routing_graph(_graph_8f_path)
_graph_8f_mtime = os.path.getmtime(_graph_8f_path)
print(f"  Graph 8F: {G.number_of_nodes()} nodes, {G.number_of_edges()} edges")

G_5f_path = os.path.join(_ROOT, "data/bengaluru_routing_graph_5f.graphml")
if os.path.exists(G_5f_path):
    G_5f = load_routing_graph(G_5f_path)
    print(f"  Graph 5F: {G_5f.number_of_nodes()} nodes")
else:
    print(f"  Graph 5F missing. Please run build_5factor_graph.py first.")
    sys.exit(1)

# ── Load OD pairs and filter by current TOD ──────────────────────────────
od_pairs_path = os.path.join(_ROOT, "data/eval_od_pairs.json")
if not os.path.exists(od_pairs_path):
    print(f"\n✗ ERROR: {od_pairs_path} not found!")
    print("  Run 'python scripts/evaluate_tsa.py' first to generate OD pairs.")
    sys.exit(1)

print(f"\nLoading OD pairs from {od_pairs_path}...")
with open(od_pairs_path, "r") as f:
    raw_pairs = json.load(f)
all_od_pairs = [ODPair(**r) for r in raw_pairs]
print(f"  Total OD pairs: {len(all_od_pairs)}")

# Filter to current TOD
queries = [q for q in all_od_pairs if q.tod == current_tod]
print(f"  Filtered to TOD='{current_tod}': {len(queries)} queries")

if args.dry_run:
    queries = queries[:10]
    print(f"  DRY RUN: {len(queries)} queries only")

if not queries:
    print(f"\n✗ No queries for TOD='{current_tod}'. Check eval_od_pairs.json.")
    sys.exit(1)

# ── Main evaluation loop (Twin-Probe Architecture) ───────────────────────
print(f"\nRunning TSA-NAMOA* v2.0 (Twin-Probe) on {len(queries)} queries...")
print(f"Using LIVE traffic={dyn_live.get('traffic_mult', '?')}x | "
      f"weather={dyn_live.get('weather_desc', '?')}\n")

results        = []
short_circuit_count = 0
errors         = 0
t_batch_start  = time.perf_counter()

# FIX-B: Separate EMA instances for B3 (5-factor) and TRISP (8-factor).
# Previously both algorithms shared the module-level singleton _probe_ema,
# so B3's probe spread on the 5-factor graph contaminated TRISP's σ
# calculation on the 8-factor graph — experimental confounding.
_ema_b3   = ProbeSpreadEMA()   # fresh EMA for B3 (no persistent state)
_ema_trisp = ProbeSpreadEMA()  # fresh EMA for TRISP (no persistent state)

for i, q in enumerate(queries):
    # Bug #6: Check if graph file has been updated on disk and reload if needed
    current_mtime = os.path.getmtime(_graph_8f_path)
    if current_mtime > _graph_8f_mtime:
        print("  [RELOAD] Graph file updated on disk, reloading...")
        G = load_routing_graph(_graph_8f_path)
        _graph_8f_mtime = current_mtime

    src, tgt = q.src_node, q.tgt_node
    mode, tod = q.mode, current_tod

    try:
        # ── B1 (Dijkstra baseline) ────────────────────────────────────────
        b1 = baseline_dijkstra(G, src, tgt, mode, tod)
        if "error" in b1:
            errors += 1
            continue
            
        # Re-evaluate B1 path under live dynamic conditions for fair comparison
        b1_eval_safe, b1_eval_time = 0.0, 0.0
        b1_lookup_failed = False
        if "path_edges" in b1 and b1["path_edges"]:
            for (u, v, k) in b1["path_edges"]:
                if G.has_edge(u, v) and k in G[u][v]:
                    edata = G[u][v][k]
                    b1_eval_safe += (edge_safe_cost(edata, tod, mode) + dynamic_safe_delta(edata, mode, dyn_live, tod=tod))
                    b1_eval_time += edge_time_cost(edata, mode, tod)
                else:
                    b1_lookup_failed = True
                    break
        else:
            b1_lookup_failed = True
            
        if b1_lookup_failed:
            # Cannot faithfully reconstruct exact edges chosen by Dijkstra
            b1_safe, b1_tmin, b1_norm = float('nan'), float('nan'), float('nan')
            b1_failed = True
        else:
            b1_failed = False
            b1_safe, b1_tmin = b1_eval_safe, b1_eval_time / 60.0
            b1_norm = b1_safe / max(b1_tmin, 1.0)

        # ── B2 (Standard NAMOA*) ──────────────────────────────────────────
        t_snamoa = time.perf_counter()
        # FIX-E: namoa_star returns (pareto_front, completed, reason)
        pareto_std, b2_completed, b2_reason = namoa_star(G, src, tgt, mode=mode, tod=tod, epsilon=_TOD_EPSILON_BASE.get(tod, 0.005), 
                                heuristic_fn=make_heuristic(G, tgt, mode), dyn=dyn_live, time_limit_s=15.0)
        std_namoa_latency = time.perf_counter() - t_snamoa
        b2_failed = False
        
        # FIX-E: Explicitly differentiate complete vs partial vs failed searches.
        # If the search did not complete cleanly (e.g. timeout or label limit),
        # exclude from primary complete-front statistics and flag as partial.
        if pareto_std:
            if not b2_completed:
                b2_is_partial = True
                # Partial front: cannot be treated as valid converged Pareto front
                std_safe, std_tmin, std_norm, std_gain, std_gain_acr, std_pareto_size = float('nan'), float('nan'), float('nan'), float('nan'), float('nan'), len(pareto_std)
            else:
                b2_is_partial = False
                std_safest = min(pareto_std, key=lambda L: L.g_safe)
                std_safe, std_tmin, std_pareto_size = std_safest.g_safe, std_safest.g_time / 60.0, len(pareto_std)
                std_norm = std_safe / max(std_tmin, 1.0)
                std_gain = (b1_norm - std_norm) / max(b1_norm, 1e-6) * 100 if not b1_failed else float('nan')
                std_gain_acr = (b1_safe - std_safe) / max(b1_safe, 1e-6) * 100 if not b1_failed else float('nan')
        else:
            b2_failed = True
            b2_is_partial = False
            std_safe, std_tmin, std_norm, std_gain, std_gain_acr, std_pareto_size = float('nan'), float('nan'), float('nan'), float('nan'), float('nan'), 0

        # ── B3 (5-Factor Literature Model on 8F Graph) ──────────────────
        t_b3 = time.perf_counter()
        tsa_5f_res = run_tsa(G_5f, G_5f, mode, tod, dyn_live, src, tgt,
                             ema_instance=_ema_b3)
        b3_latency = time.perf_counter() - t_b3
        b3_failed = False
        b3_is_partial = False
        b3_completed = False
        b3_reason = "failed"
        if tsa_5f_res:
            b3_safest_label, _, _, b3_pareto_size, b3_completed, b3_reason = tsa_5f_res
            b3_is_partial = not b3_completed
            b3_eval_safe, b3_eval_time = 0.0, 0.0
            lookup_failed = False
            
            # FIX-F: Enforce strict exact edge lookup. If any edge key cannot be verified,
            # mark the route evaluation invalid rather than silently substituting another physical edge.
            if hasattr(b3_safest_label, "path_edges") and b3_safest_label.path_edges:
                for (u, v, k) in b3_safest_label.path_edges:
                    if G.has_edge(u, v) and k in G[u][v]:
                        edata = G[u][v][k]
                        b3_eval_safe += (edge_safe_cost(edata, tod, mode) + dynamic_safe_delta(edata, mode, dyn_live, tod=tod))
                        b3_eval_time += edge_time_cost(edata, mode, tod)
                    else:
                        lookup_failed = True
                        break
            else:
                lookup_failed = True

            b3_edge_lookup_failed = lookup_failed

            if lookup_failed or b3_is_partial:
                # Incomplete search or unverified edge identity -> invalid for primary comparison
                b3_safe, b3_time_min, b3_norm, b3_gain, b3_gain_acr = float('nan'), float('nan'), float('nan'), float('nan'), float('nan')
            else:
                b3_time_min, b3_norm = b3_eval_time / 60.0, b3_eval_safe / max(b3_eval_time / 60.0, 1.0)
                b3_gain = (b1_norm - b3_norm) / max(b1_norm, 1e-6) * 100 if not b1_failed else float('nan')
                b3_gain_acr = (b1_safe - b3_eval_safe) / max(b1_safe, 1e-6) * 100 if not b1_failed else float('nan')
        else:
            b3_failed = True
            b3_edge_lookup_failed = False
            b3_eval_safe, b3_time_min, b3_norm, b3_gain, b3_gain_acr, b3_pareto_size = float('nan'), float('nan'), float('nan'), float('nan'), float('nan'), 0

        # ── TSA-NAMOA* v2.0 (8-Factor Model) ─────────────────────────────
        t_tsa = time.perf_counter()
        tsa_8f_res = run_tsa(G, G, mode, tod, dyn_live, src, tgt,
                             ema_instance=_ema_trisp)
        tsa_latency = time.perf_counter() - t_tsa
        if not tsa_8f_res:
            errors += 1
            continue
        tsa_safest, is_sc, true_sigma, pareto_size, tsa_completed, tsa_reason = tsa_8f_res
        if is_sc: short_circuit_count += 1
        tsa_is_partial = not tsa_completed
        
        # FIX-E: If TSA executed a partial/truncated NAMOA* search without short-circuiting,
        # flag it and do not report it as a fully validated converged front.
        if tsa_is_partial and not is_sc:
            tsa_safe, tsa_tmin, tsa_norm = float('nan'), float('nan'), float('nan')
            tsa_gain, tsa_gain_acr = float('nan'), float('nan')
            tsa_vs_b3_survivability_gain_pct, tsa_vs_b3_survivability_acr = float('nan'), float('nan')
            std_vs_tsa = float('nan')
        else:
            tsa_safe, tsa_tmin = tsa_safest.g_safe, tsa_safest.g_time / 60.0
            tsa_norm = tsa_safe / max(tsa_tmin, 1.0)
            tsa_gain = (b1_norm - tsa_norm) / max(b1_norm, 1e-6) * 100 if not b1_failed else float('nan')
            tsa_gain_acr = (b1_safe - tsa_safe) / max(b1_safe, 1e-6) * 100 if not b1_failed else float('nan')
            tsa_vs_b3_survivability_gain_pct = (b3_norm - tsa_norm) / max(b3_norm, 1e-6) * 100 if not math.isnan(b3_norm) else float('nan')
            tsa_vs_b3_survivability_acr = (b3_eval_safe - tsa_safe) / max(b3_eval_safe, 1e-6) * 100 if not math.isnan(b3_eval_safe) else float('nan')
            std_vs_tsa = (std_norm - tsa_norm) / max(std_norm, 1e-6) * 100 if not math.isnan(std_norm) else float('nan')

        # ── Build result row ──────────────────────────────────────────────
        results.append({
            "query_id": i, "timestamp": now.strftime('%Y-%m-%d %H:%M:%S'),
            "src_zone": q.src_zone, "tgt_zone": q.tgt_zone, "dist_m": q.dist_m, "mode": mode, "tod": tod,
            "live_traffic_mult": dyn_live.get("traffic_mult"),
            "live_traffic_label": dyn_live.get("traffic_label"),
            "live_traffic_source": dyn_live.get("traffic_source"),
            "live_weather_desc": dyn_live.get("weather_desc"),
            "live_r_weather": dyn_live.get("r_weather"),
            "live_weather_source": dyn_live.get("weather_source"),
            "b1_safety_cost": round(b1_safe, 4), "b1_time_min": round(b1_tmin, 3), "b1_cost_norm": round(b1_norm, 6),
            "b2_safety_cost": round(std_safe, 4), "b2_time_min": round(std_tmin, 3), "b2_cost_norm": round(std_norm, 6),
            "b2_pareto_size": std_pareto_size, "b2_latency_s": round(std_namoa_latency, 3), "b2_gain_pct": round(std_gain, 4), "b2_gain_acr_pct": round(std_gain_acr, 4),
            "b3_safety_cost_eval_8f": round(b3_eval_safe, 4), "b3_time_min": round(b3_time_min, 3), "b3_cost_norm_eval_8f": round(b3_norm, 6),
            "b3_pareto_size": b3_pareto_size, "b3_latency_s": round(b3_latency, 3), "b3_gain_pct_eval_8f": round(b3_gain, 4), "b3_gain_acr_pct": round(b3_gain_acr, 4),
            "tsa_safety_cost": round(tsa_safe, 4), "tsa_time_min": round(tsa_tmin, 3), "tsa_cost_norm": round(tsa_norm, 6),
            "tsa_pareto_size": pareto_size, "tsa_latency_s": round(tsa_latency, 3), "tsa_gain_pct": round(tsa_gain, 4), "tsa_gain_acr_pct": round(tsa_gain_acr, 4),
            "tsa_vs_b2_optimality_pct": round(std_vs_tsa, 4), "tsa_vs_b3_survivability_gain": round(tsa_vs_b3_survivability_gain_pct, 4),
            "tsa_vs_b3_survivability_acr": round(tsa_vs_b3_survivability_acr, 4),
            "short_circuited": is_sc, "true_sigma": round(true_sigma, 4),
            "b2_failed": b2_failed, "b3_failed": b3_failed,
            # FIX-E: Explicitly track complete vs partial status and reasons for all algorithms
            "b2_completed": b2_completed, "b2_reason": b2_reason, "b2_is_partial": b2_is_partial,
            "b3_completed": b3_completed, "b3_reason": b3_reason, "b3_is_partial": b3_is_partial,
            "tsa_completed": tsa_completed, "tsa_reason": tsa_reason, "tsa_is_partial": tsa_is_partial,
            "b3_edge_lookup_failed": b3_edge_lookup_failed,
        })

        if (i + 1) % 20 == 0 or args.dry_run:
            print(f"  [{i+1}/{len(queries)}] SC={short_circuit_count} | Err={errors}")

    except Exception as e:
        errors += 1
        continue

    batch_elapsed = time.perf_counter() - t_batch_start

# ── Save results ─────────────────────────────────────────────────────────
with open(out_path, "w") as f:
    json.dump(results, f, indent=2)
print(f"\n✓ Results saved: {out_path} ({len(results)} queries)")

# ── Save API conditions to shared log (one entry per run) ────────────────
api_log_path = os.path.join(_ROOT, "data", "live_api_log.json")
result_filename = os.path.basename(out_path)
api_log = {}
if os.path.exists(api_log_path):
    with open(api_log_path, "r") as f:
        api_log = json.load(f)
# Fix 4: Use a timestamped key to avoid collisions when re-running the same
# TOD/DOW (e.g. after applying fixes). The old guard refused to write on
# duplicate keys, silently losing API conditions for the re-run.
log_key = result_filename
if log_key in api_log:
    ts_suffix = now.strftime('%Y%m%d_%H%M%S')
    log_key = f"{os.path.splitext(result_filename)[0]}_{ts_suffix}.json"
    print(f"\n⚠ Key '{result_filename}' exists in api_log; using '{log_key}' instead.")
api_log[log_key] = {
    "timestamp": now.strftime('%Y-%m-%d %H:%M:%S'),
    "tod": current_tod, "dow": current_dow,
    "tomtom_traffic_mult": dyn_live.get("traffic_mult"),
    "tomtom_traffic_label": dyn_live.get("traffic_label"),
    "traffic_source": dyn_live.get("traffic_source"),
    "owm_weather_desc": dyn_live.get("weather_desc"),
    "owm_r_weather": dyn_live.get("r_weather"),
    "weather_source": dyn_live.get("weather_source"),
    "queries_evaluated": len(results),
}
with open(api_log_path, "w") as f:
    json.dump(api_log, f, indent=2)
print(f"✓ API conditions logged: {api_log_path} [{log_key}]")

# Persist EMA probe spread state for next cron run
save_ema_state()

# ── Summary ───────────────────────────────────────────────────────────────
print("\n" + "=" * 75)
print(f"TSA-NAMOA* v2.0 LIVE EVALUATION SUMMARY — {current_tod.upper()}")
print(f"Time: {now.strftime('%Y-%m-%d %H:%M:%S')} | Queries: {len(results)}")
print("=" * 75)

if results:
    import math
    def safe_mean(vals):
        clean = [v for v in vals if not (isinstance(v, float) and math.isnan(v))]
        return mean(clean) if clean else float('nan')

    b2_fail_count = sum(1 for r in results if r.get("b2_failed", False))
    b3_fail_count = sum(1 for r in results if r.get("b3_failed", False))

    for tod_name in ["day", "twilight", "night"]:
        rows = [r for r in results if r["tod"] == tod_name]
        if not rows: continue
        tg  = [r["tsa_gain_acr_pct"] for r in rows]
        tg_rate = [r["tsa_gain_pct"] for r in rows]
        b3g = [r["b3_gain_acr_pct"] for r in rows if not r.get("b3_failed")]
        svs = [r["tsa_vs_b3_survivability_acr"] for r in rows if not r.get("b3_failed")]
        sig = [r["true_sigma"] for r in rows]
        scs = sum(1 for r in rows if r["short_circuited"])
        print(f"{tod_name.upper():<10} {len(rows):>4}  "
              f"B3(ACR):{safe_mean(b3g):>+8.2f}%  8F(ACR):{mean(tg):>+8.2f}%  "
              f"Rate:{mean(tg_rate):>+8.2f}%  SC:{scs:>3}/{len(rows)}  "
              f"sig:{mean(sig):>5.3f}")

    print("-" * 75)
    all_tg  = [r["tsa_gain_acr_pct"] for r in results]
    all_tg_rate = [r["tsa_gain_pct"] for r in results]
    all_b3g = [r["b3_gain_acr_pct"] for r in results if not r.get("b3_failed")]
    all_svs = [r["tsa_vs_b3_survivability_acr"] for r in results if not r.get("b3_failed")]
    all_sg  = [r["true_sigma"] for r in results]
    
    print(f"{'OVERALL':<10} {len(results):>4}  "
          f"B3(ACR):{safe_mean(all_b3g):>+8.2f}%  8F(ACR):{mean(all_tg):>+8.2f}%  "
          f"Rate:{mean(all_tg_rate):>+8.2f}%  SC:{short_circuit_count:>3}/{len(results)}  "
          f"sig:{mean(all_sg):>5.3f}")

    # Latency breakdown (filter NaN from failed baselines)
    b2_lats  = [r["b2_latency_s"] for r in results if not r.get("b2_failed")]
    b3_lats  = [r["b3_latency_s"] for r in results if not r.get("b3_failed")]
    tsa_lats = [r["tsa_latency_s"] for r in results]

    print(f"\nLatency breakdown (B2 vs B3 vs TSA 8F):")
    print(f"  Avg B2 (Std NAMOA*) latency: {safe_mean(b2_lats):.3f}s")
    print(f"  Avg B3 (5F TSA) latency    : {safe_mean(b3_lats):.3f}s")
    print(f"  Avg 8F TSA total latency   : {mean(tsa_lats):.3f}s")
    print(f"  Errors: {errors} (TSA) | B2 failed: {b2_fail_count} | B3 failed: {b3_fail_count} | Short-circuits: {short_circuit_count} ({short_circuit_count/max(len(results),1)*100:.1f}%)")
    print(f"  Batch total: {batch_elapsed:.1f}s")

print("=" * 75)


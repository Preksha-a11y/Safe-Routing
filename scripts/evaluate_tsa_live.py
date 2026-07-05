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
  6. Saves results to data/tsa_live_results_{tod}.json

CRON SCHEDULE (IST — add to crontab)
-------------------------------------
  0 11 * * * cd /path/to/Safe---Routing && python scripts/evaluate_tsa_live.py
  0 18 * * * cd /path/to/Safe---Routing && python scripts/evaluate_tsa_live.py
  0 23 * * * cd /path/to/Safe---Routing && python scripts/evaluate_tsa_live.py

USAGE
-----
  python scripts/evaluate_tsa_live.py             # auto-detect TOD
  python scripts/evaluate_tsa_live.py --dry-run    # first 10 queries only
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
    find_knee_point, format_route_result,
    probe_time_optimal, probe_safety_optimal,
)
from evaluation import ODPair, baseline_dijkstra
from pareto_saturation import (
    compute_saturation, compute_sigma_from_probes,
    adaptive_epsilon, adaptive_saturation_thresh,
    SATURATION_THRESH, _TOD_EPSILON_BASE,
)
from alt_heuristic_helper import build_combined_heuristic

# ── CLI ─────────────────────────────────────────────────────────────────
parser = argparse.ArgumentParser(description="TSA-NAMOA* v2.0 Live Cron Evaluation")
parser.add_argument("--dry-run", action="store_true", help="First 10 queries only")
args = parser.parse_args()

def mean(xs): return sum(xs)/len(xs) if xs else 0.0

# ── Auto-detect TOD from current time ────────────────────────────────────
now  = datetime.now()
hour = now.hour

# v2.0 TOD classification: twilight = evening rush only (17-20)
if 5 <= hour < 17:
    current_tod = "day"
elif 17 <= hour < 20:
    current_tod = "twilight"
else:
    current_tod = "night"

timestamp_str = now.strftime('%Y-%m-%d_%H%M')
print("=" * 70)
print(f"TSA-NAMOA* v2.0 LIVE Evaluation — {current_tod.upper()}")
print(f"Time: {now.strftime('%Y-%m-%d %H:%M:%S IST')} (hour={hour})")
print("=" * 70)

# ── Output paths ─────────────────────────────────────────────────────────
if args.dry_run:
    out_path = os.path.join(_ROOT, f"data/tsa_live_dryrun_{current_tod}.json")
    print(f"[DRY-RUN] Output: tsa_live_dryrun_{current_tod}.json")
else:
    out_path = os.path.join(_ROOT, f"data/tsa_live_results_{current_tod}.json")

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
    BLR_LAT, BLR_LON = 12.9716, 77.5946

    traffic_mult = 1.05
    key = os.environ.get("TOMTOM_API_KEY", "")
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
        except Exception:
            pass

    r_weather, weather_desc = 0.0, "Clear"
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
        except Exception:
            pass

    dyn_live = {
        "r_weather": r_weather, "traffic_mult": traffic_mult,
        "weather_desc": weather_desc, "traffic_label": "live_direct",
        "traffic_source": "tomtom_direct", "weather_source": "owm_direct",
    }
    print(f"  TomTom traffic : {traffic_mult:.3f}x")
    print(f"  OWM weather    : {weather_desc} (r_weather={r_weather})")

# ── Load graph ───────────────────────────────────────────────────────────
print("\nLoading routing graph...")
G = load_routing_graph(os.path.join(_ROOT, "data/bengaluru_routing_graph.graphml"))
print(f"  Graph: {G.number_of_nodes()} nodes, {G.number_of_edges()} edges")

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

for i, q in enumerate(queries):
    src, tgt = q.src_node, q.tgt_node
    mode     = q.mode
    tod      = current_tod   # always use the auto-detected TOD

    try:
        t_query = time.perf_counter()

        # ── Refresh live factors from cache periodically ──────────────────
        # Cache auto-refreshes traffic every 3min, weather every 30min
        try:
            dyn_live = _gcf()  # get latest cached values
        except Exception:
            pass  # keep last known values

        # ── Subgraph Pruning ──────────────────────────────────────────────
        from bbox_filter import adaptive_ellipse_subgraph
        G_sub = adaptive_ellipse_subgraph(G, src, tgt)

        # ── B1 (Dijkstra baseline) ────────────────────────────────────────
        b1 = baseline_dijkstra(G_sub, src, tgt, mode, tod)
        b1_safe   = b1.get("safety_cost", 0)
        b1_tmin   = b1.get("travel_time_min", 1)
        b1_norm   = b1_safe / max(b1_tmin, 1.0)

        # ── Standard NAMOA* (no BBox, no ALT, fixed epsilon) ──────────────
        eps_base = _TOD_EPSILON_BASE.get(tod, 0.005)
        t_snamoa = time.perf_counter()
        h_fn_basic = make_heuristic(G, tgt, mode)   # Euclidean only, on full G
        pareto_std = namoa_star(
            G, src, tgt,
            mode=mode, tod=tod,
            epsilon=eps_base,
            heuristic_fn=h_fn_basic,
            dyn=dyn_live,
            time_limit_s=15.0,
        )
        std_namoa_latency = time.perf_counter() - t_snamoa

        if pareto_std:
            std_safest = min(pareto_std, key=lambda L: L.g_safe)
            std_safe   = std_safest.g_safe
            std_tmin   = std_safest.g_time / 60.0
            std_norm   = std_safe / max(std_tmin, 1.0)
            std_gain   = (b1_norm - std_norm) / max(b1_norm, 1e-6) * 100
            std_pareto_size = len(pareto_std)
        else:
            std_safe, std_tmin, std_norm, std_gain = b1_safe, b1_tmin, b1_norm, 0.0
            std_pareto_size = 0
            std_namoa_latency = 0.0

        # ── Twin Probes ───────────────────────────────────────────────────
        t_probe = time.perf_counter()
        fastest_probe = probe_time_optimal(
            G_sub, src, tgt, mode=mode, tod=tod, dyn=dyn_live
        )
        safest_probe = probe_safety_optimal(
            G_sub, src, tgt, mode=mode, tod=tod, dyn=dyn_live
        )
        probe_latency = time.perf_counter() - t_probe

        if not fastest_probe or not safest_probe:
            print(f"  [{i+1}/{len(queries)}] SKIP: probe failed for {src}->{tgt}")
            errors += 1
            continue

        # Compute true sigma from probes
        true_sigma  = compute_sigma_from_probes(fastest_probe, safest_probe)
        sat_thresh  = adaptive_saturation_thresh(tod, mode)
        # The standard NAMOA* pass above is baseline reporting only.
        is_sc       = true_sigma > sat_thresh

        # ── Route computation ─────────────────────────────────────────────
        namoa_latency = 0.0
        sigma_namoa   = None
        eps_adap      = None
        pareto_size   = 2

        if is_sc:
            # SHORT CIRCUIT: probes are sufficient
            short_circuit_count += 1
            tsa_safest = safest_probe
        else:
            # Run NAMOA* with exact adaptive epsilon from true_sigma
            eps_base = _TOD_EPSILON_BASE.get(tod, 0.005)
            eps_adap = adaptive_epsilon(tod, true_sigma)

            t_namoa = time.perf_counter()
            h_fn = build_combined_heuristic(G_sub, tgt, mode, tod, G_full=G)
            pareto = namoa_star(
                G_sub, src, tgt,
                mode=mode, tod=tod,
                epsilon=eps_adap,
                heuristic_fn=h_fn,
                dyn=dyn_live,
                time_limit_s=15.0,
            )
            namoa_latency = time.perf_counter() - t_namoa

            if pareto:
                sigma_namoa = compute_saturation(pareto)
                pareto_size = len(pareto)
                # Pick safest from probes + NAMOA* Pareto
                all_candidates = list(pareto)
                if safest_probe.g_safe < min(L.g_safe for L in all_candidates):
                    all_candidates.append(safest_probe)
                tsa_safest = min(all_candidates, key=lambda L: L.g_safe)
            else:
                tsa_safest = safest_probe

        tsa_safe  = tsa_safest.g_safe
        tsa_tmin  = tsa_safest.g_time / 60.0
        tsa_norm  = tsa_safe / max(tsa_tmin, 1.0)
        tsa_gain  = (b1_norm - tsa_norm) / max(b1_norm, 1e-6) * 100
        tsa_vs_namoa = (std_norm - tsa_norm) / max(std_norm, 1e-6) * 100
        total_latency = time.perf_counter() - t_query

        # Saturation label
        if true_sigma > SATURATION_THRESH:
            sat_label = "SATURATED"
        elif true_sigma > 0.5:
            sat_label = "MODERATE"
        else:
            sat_label = "SPREAD"

        # ── Build result row ──────────────────────────────────────────────
        row = {
            "query_id":       i,
            "timestamp":      now.strftime('%Y-%m-%d %H:%M:%S'),
            "src_zone":       q.src_zone,
            "tgt_zone":       q.tgt_zone,
            "dist_m":         q.dist_m,
            "mode":           mode,
            "tod":            tod,

            # Live conditions
            "traffic_mult":   dyn_live.get("traffic_mult", 1.0),
            "traffic_label":  dyn_live.get("traffic_label", "N/A"),
            "weather_desc":   dyn_live.get("weather_desc", "N/A"),
            "r_weather":      dyn_live.get("r_weather", 0.0),

            # B1 baseline
            "b1_safety_cost": round(b1_safe, 4),
            "b1_time_min":    round(b1_tmin, 3),
            "b1_cost_norm":   round(b1_norm, 6),

            # Standard NAMOA* (no BBox, no ALT)
            "namoa_safety_cost": round(std_safe, 4),
            "namoa_time_min":    round(std_tmin, 3),
            "namoa_cost_norm":   round(std_norm, 6),
            "namoa_gain_pct":    round(std_gain, 4),
            "namoa_pareto_size": std_pareto_size,
            "namoa_latency_s":   round(std_namoa_latency, 3),

            # TSA-NAMOA* v2.0 results
            "tsa_safety_cost": round(tsa_safe, 4),
            "tsa_time_min":    round(tsa_tmin, 3),
            "tsa_cost_norm":   round(tsa_norm, 6),
            "tsa_gain_pct":    round(tsa_gain, 4),
            "tsa_vs_namoa_pct": round(tsa_vs_namoa, 4),

            # Twin-Probe metrics
            "probe_latency_s":  round(probe_latency, 3),
            "namoa_latency_s":  round(namoa_latency, 3),
            "total_latency_s":  round(total_latency, 3),
            "short_circuited":  is_sc,
            "true_sigma":       round(true_sigma, 4),
            "sigma_namoa":      round(sigma_namoa, 4) if sigma_namoa is not None else None,
            "eps_adaptive":     round(eps_adap, 6) if eps_adap is not None else None,
            "pareto_size":      pareto_size,
            "saturation_label": sat_label,
        }
        results.append(row)

        # Progress log
        if (i + 1) % 20 == 0 or args.dry_run:
            sc_rate = short_circuit_count / (i + 1) * 100
            sat_count = sum(1 for r in results if r["true_sigma"] > SATURATION_THRESH)
            print(f"  [{i+1}/{len(queries)}] SC={short_circuit_count} ({sc_rate:.0f}%) | "
                  f"sigma>0.85: {sat_count}/{len(results)} | "
                  f"Err={errors} | Lat={total_latency:.2f}s")

    except Exception as e:
        errors += 1
        if args.dry_run:
            import traceback; traceback.print_exc()
        continue

batch_elapsed = time.perf_counter() - t_batch_start

# ── Save results ─────────────────────────────────────────────────────────
with open(out_path, "w") as f:
    json.dump(results, f, indent=2)
print(f"\n✓ Results saved: {out_path} ({len(results)} queries)")

# ── Summary ───────────────────────────────────────────────────────────────
print("\n" + "=" * 70)
print(f"TSA-NAMOA* v2.0 LIVE EVALUATION SUMMARY — {current_tod.upper()}")
print(f"Time: {now.strftime('%Y-%m-%d %H:%M:%S')} | Queries: {len(results)}")
print("=" * 70)

if results:
    gains = [r["tsa_gain_pct"] for r in results]
    sigmas = [r["true_sigma"] for r in results]
    lats = [r["total_latency_s"] for r in results]
    probe_lats = [r["probe_latency_s"] for r in results]
    sc_lats = [r["total_latency_s"] for r in results if r["short_circuited"]]
    nsc_lats = [r["total_latency_s"] for r in results if not r["short_circuited"]]
    sat_count = sum(1 for r in results if r["true_sigma"] > SATURATION_THRESH)

    print(f"\n  Live conditions:")
    print(f"    Traffic mult   : {dyn_live.get('traffic_mult', '?')}x")
    print(f"    Weather        : {dyn_live.get('weather_desc', '?')}")

    namoa_gains = [r["namoa_gain_pct"] for r in results]
    tsa_vs = [r["tsa_vs_namoa_pct"] for r in results]
    namoa_lats_all = [r["namoa_latency_s"] for r in results]

    print(f"\n  Safety gain (vs B1 Dijkstra):")
    print(f"    Std NAMOA* gain: {mean(namoa_gains):+.2f}%")
    print(f"    TSA v2.0 gain  : {mean(gains):+.2f}%")
    print(f"    TSA vs NAMOA*  : {mean(tsa_vs):+.2f}%")

    print(f"\n  Saturation:")
    print(f"    Mean sigma (probe) : {mean(sigmas):.3f}")
    print(f"    sigma > 0.85       : {sat_count}/{len(results)} "
          f"({sat_count/len(results)*100:.1f}%)")
    print(f"    Short-circuits : {short_circuit_count}/{len(results)} "
          f"({short_circuit_count/len(results)*100:.1f}%)")

    print(f"\n  Latency:")
    print(f"    Std NAMOA*     : {mean(namoa_lats_all):.3f}s")
    print(f"    Avg probe      : {mean(probe_lats):.3f}s")
    print(f"    Avg TSA total  : {mean(lats):.3f}s")
    if sc_lats:
        print(f"    Short-circuited: {mean(sc_lats):.3f}s")
    if nsc_lats:
        print(f"    Non-short-circ : {mean(nsc_lats):.3f}s")
    print(f"    Batch total    : {batch_elapsed:.1f}s")

    # By mode breakdown
    print(f"\n  By mode:")
    for m in ["pedestrian", "twowheeler", "auto", "car"]:
        rows = [r for r in results if r["mode"] == m]
        if rows:
            mng = mean([r["namoa_gain_pct"] for r in rows])
            mg = mean([r["tsa_gain_pct"] for r in rows])
            ms = mean([r["true_sigma"] for r in rows])
            msc = sum(1 for r in rows if r["short_circuited"])
            print(f"    {m:<14}: NAMOA*={mng:+.2f}% | TSA={mg:+.2f}% | sigma={ms:.3f} | SC={msc}/{len(rows)}")

print(f"\n  Errors: {errors}")
print("=" * 70)

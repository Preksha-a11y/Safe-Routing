"""
evaluate_tsa.py  -  TSA-NAMOA* Self-Contained Evaluation
=========================================================
CRISP v1.0  |  Option 1+2 — Proper Head-to-Head

Runs ALL THREE algorithms on IDENTICAL OD pairs in ONE script:
  B1  = Dijkstra (time-only, no safety) -- baseline
  NAMOA* = original bi-objective router
  TSA-NAMOA* = NAMOA* + Pareto saturation detection

All comparisons are on identical (source, target, mode, tod) tuples.
No external JSON matching needed -- no baseline mismatch possible.

OUTPUT
------
  data/tsa_evaluation_results.json   - full results
  data/tsa_saturation_analysis.json  - sigma per query

USAGE
-----
  python scripts/evaluate_tsa.py
  python scripts/evaluate_tsa.py --tod twilight
  python scripts/evaluate_tsa.py --dry-run
"""

import os, sys, json, time, argparse
sys.stdout.reconfigure(encoding='utf-8')
from datetime import datetime

_ROOT   = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_SCRIPT = os.path.join(_ROOT, "scripts")
_SRC    = os.path.join(_ROOT, "src")
sys.path.insert(0, _SRC)
sys.path.insert(0, _SCRIPT)

from router import (
    load_routing_graph, namoa_star, make_heuristic,
    find_knee_point, format_route_result
)
from evaluation import (
    auto_detect_zones, build_zone_node_cache,
    sample_od_pairs, baseline_dijkstra
)
from pareto_saturation import (
    compute_saturation, adaptive_epsilon,
    tsa_saturation_pipeline,
    SATURATION_THRESH, _TOD_EPSILON_BASE,
    adaptive_saturation_thresh
)
from alt_heuristic_helper import build_combined_heuristic
from route_cache import ROUTE_CACHE   # Fix 1: LRU route cache
import concurrent.futures              # Fix 2: parallel fallback

# ── CLI ─────────────────────────────────────────────────────────────────
parser = argparse.ArgumentParser()
parser.add_argument("--tod",     default=None, help="day|twilight|night|all")
parser.add_argument("--dry-run", action="store_true", help="First 10 queries only")
parser.add_argument("--output",  default="data/tsa_evaluation_results.json")
args = parser.parse_args()

import urllib.request, urllib.parse
try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(_ROOT, ".env"))
except ImportError:
    pass

# ── Live dynamic factors (TomTom + OWM) ─────────────────────────────────
# Bengaluru city centre reference point
BLR_LAT, BLR_LON = 12.9716, 77.5946

def _fetch_live_traffic() -> float:
    """Fetch live traffic flow speed ratio from TomTom API."""
    key = os.environ.get("TOMTOM_API_KEY", "")
    if not key:
        return 1.05  # fallback
    try:
        url = (f"https://api.tomtom.com/traffic/services/4/flowSegmentData/"
               f"absolute/10/json?point={BLR_LAT},{BLR_LON}&unit=KMPH&key={key}")
        req = urllib.request.Request(url, headers={"User-Agent": "CRISP/1.0"})
        with urllib.request.urlopen(req, timeout=8) as r:
            data = json.loads(r.read())
        ff  = float(data["flowSegmentData"]["freeFlowSpeed"])
        cur = float(data["flowSegmentData"]["currentSpeed"])
        ratio = ff / max(cur, 1.0)   # >1 = congested
        return round(min(ratio, 2.5), 3)
    except Exception:
        return 1.05  # fallback

def _fetch_live_weather() -> tuple:
    """Fetch live weather risk from OpenWeatherMap. Returns (r_weather, desc)."""
    key = os.environ.get("OWM_API_KEY", "")
    if not key:
        return 0.0, "Clear"
    try:
        url = (f"https://api.openweathermap.org/data/2.5/weather"
               f"?lat={BLR_LAT}&lon={BLR_LON}&appid={key}&units=metric")
        req = urllib.request.Request(url, headers={"User-Agent": "CRISP/1.0"})
        with urllib.request.urlopen(req, timeout=8) as r:
            data = json.loads(r.read())
        desc = data["weather"][0]["main"]
        rain = data.get("rain", {}).get("1h", 0.0)
        r_w  = min(1.0, rain / 10.0 + (0.3 if desc in {"Thunderstorm","Snow"} else 0.0))
        return round(r_w, 3), desc
    except Exception:
        return 0.0, "Clear"

print("Fetching live traffic and weather conditions...")
_traffic_live  = _fetch_live_traffic()
_weather_r, _weather_desc = _fetch_live_weather()
print(f"  TomTom traffic multiplier : {_traffic_live:.2f}x")
print(f"  OWM weather               : {_weather_desc} (r_weather={_weather_r})")

DYN = {
    "day":      {"r_weather": _weather_r,  "traffic_mult": round(_traffic_live * 0.73, 3),
                 "weather_desc": _weather_desc, "traffic_label": "Morning"},
    "twilight": {"r_weather": _weather_r,  "traffic_mult": round(_traffic_live * 1.0,  3),
                 "weather_desc": _weather_desc, "traffic_label": "Peak Rush"},
    "night":    {"r_weather": _weather_r,  "traffic_mult": round(_traffic_live * 0.62, 3),
                 "weather_desc": _weather_desc, "traffic_label": "Light"},
}
print(f"  DYN[day]      traffic_mult={DYN['day']['traffic_mult']}")
print(f"  DYN[twilight] traffic_mult={DYN['twilight']['traffic_mult']}")
print(f"  DYN[night]    traffic_mult={DYN['night']['traffic_mult']}")

EVAL_MODES = ["pedestrian", "twowheeler", "auto", "car"]
EVAL_TODS  = ["day", "twilight", "night"]
N_OD_PAIRS = 50

def mean(xs): return sum(xs)/len(xs) if xs else 0.0

# ── Load graph ───────────────────────────────────────────────────────────
print("=" * 65)
print("TSA-NAMOA* Evaluation (Self-Contained Head-to-Head)")
print(f"Started: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
print("=" * 65)

G = load_routing_graph(os.path.join(_ROOT, "data/bengaluru_routing_graph.graphml"))

# ── Generate OD pairs ────────────────────────────────────────────────────
print("\nGenerating OD pairs...")
zones      = auto_detect_zones(G, n_zones=8)
zone_nodes = build_zone_node_cache(G, zones)
od_pairs   = sample_od_pairs(G, zone_nodes, zones,
                              n=N_OD_PAIRS * len(EVAL_MODES) * len(EVAL_TODS))
print(f"Generated {len(od_pairs)} OD pairs across {len(zones)} zones")

# ── Filter ───────────────────────────────────────────────────────────────
queries = od_pairs
if args.tod and args.tod != "all":
    queries = [q for q in queries if q.tod == args.tod]
    print(f"Filtered to TOD='{args.tod}': {len(queries)} queries")
if args.dry_run:
    queries = queries[:10]
    print(f"DRY RUN: {len(queries)} queries only")

out_path = os.path.join(_ROOT, args.output)
print(f"\nRunning B1 + NAMOA* + TSA-NAMOA* on {len(queries)} queries...\n")

# ── Main loop ────────────────────────────────────────────────────────────
results        = []
saturation_log = []
fallback_count = 0
errors         = 0

for i, q in enumerate(queries):
    src, tgt = q.src_node, q.tgt_node
    mode, tod = q.mode, q.tod
    pre_dyn = DYN[tod]

    try:
        t_total = time.perf_counter()

        # ── Fix 1: Cache lookup ───────────────────────────────────────────
        cached = ROUTE_CACHE.get(src, tgt, mode, tod)
        if cached is not None:
            results.append(cached)
            continue   # skip NAMOA* + TSA entirely for repeat queries

        # ── B1: Dijkstra (time-only, no safety) ──────────────────────────
        b1 = baseline_dijkstra(G, src, tgt, mode, tod)
        b1_safe   = b1.get("safety_cost", 0)
        b1_tmin   = b1.get("travel_time_min", 1)
        b1_norm   = b1_safe / max(b1_tmin, 1.0)

        # ── Fix 2: Pre-launch safety fallback thread simultaneously ───────
        # This runs in parallel with NAMOA* so the fallback costs ~0 extra time
        dyn_safety_only = dict(DYN[tod])
        dyn_safety_only["traffic_mult"] = 1.0
        h_fn_fallback = build_combined_heuristic(G, tgt, mode, tod)
        _executor = concurrent.futures.ThreadPoolExecutor(max_workers=1)
        _future_fallback = _executor.submit(
            namoa_star, G, src, tgt,
            mode=mode, tod=tod,
            epsilon=0.01,                 # Fix 4: loosened
            heuristic_fn=h_fn_fallback,
            dyn=dyn_safety_only,
            max_labels=200_000,
            time_limit_s=7.0,             # Fix 4: capped
        )

        # ── NAMOA* (base algorithm) ───────────────────────────────────────
        t_namoa = time.perf_counter()
        h_fn    = build_combined_heuristic(G, tgt, mode, tod)
        eps_base = _TOD_EPSILON_BASE.get(tod, 0.005)

        pareto = namoa_star(
            G, src, tgt,
            mode=mode, tod=tod,
            epsilon=eps_base,
            heuristic_fn=h_fn,
            dyn=pre_dyn,
        )
        namoa_latency = time.perf_counter() - t_namoa

        if not pareto:
            errors += 1
            _executor.shutdown(wait=False)
            continue

        namoa_safest   = min(pareto, key=lambda L: L.g_safe)
        namoa_safe  = namoa_safest.g_safe
        namoa_tmin  = namoa_safest.g_time / 60.0
        namoa_norm  = namoa_safe / max(namoa_tmin, 1.0)
        namoa_gain  = (b1_norm - namoa_norm) / max(b1_norm, 1e-6) * 100

        # ── TSA-NAMOA* (NAMOA* + saturation detection) ────────────────────
        t_tsa    = time.perf_counter()
        sigma    = compute_saturation(pareto)
        eps_adap = adaptive_epsilon(tod, sigma)

        # Re-run NAMOA* with adaptive (tighter) epsilon if saturated
        if eps_adap < eps_base:
            pareto_tsa = namoa_star(
                G, src, tgt,
                mode=mode, tod=tod,
                epsilon=eps_adap,
                heuristic_fn=h_fn,
                dyn=pre_dyn,
            ) or pareto
        else:
            pareto_tsa = pareto

        # ── Fix 2: Retrieve pre-computed fallback (already done in parallel)
        thresh = adaptive_saturation_thresh(tod, mode)
        if sigma > thresh:
            try:
                fallback_front = _future_fallback.result(timeout=1.0)
            except Exception:
                fallback_front = []
        else:
            fallback_front = []   # not needed, discard
        _executor.shutdown(wait=False)

        # Apply saturation pipeline (fallback injection if sigma > 0.85)
        augmented, report = tsa_saturation_pipeline(
            G=G, source=src, target=tgt,
            mode=mode, tod=tod,
            pareto_front=pareto_tsa, dyn=pre_dyn,
        )
        tsa_latency = time.perf_counter() - t_tsa

        if report.fallback_triggered:
            fallback_count += 1

        # Extract main (non-fallback) Pareto front (for Pareto size metric)
        main_pareto = [L for L in augmented
                       if not getattr(L, "_is_saturation_fallback", False)]
        if not main_pareto:
            main_pareto = pareto_tsa

        # TSA-NAMOA* safest: pick from ALL available routes (including fallback)
        # This is the core benefit: when traffic saturates NAMOA*, the fallback
        # finds a crime/lighting-optimal route that may be globally safer.
        tsa_safest = min(augmented, key=lambda L: L.g_safe)
        tsa_safe   = tsa_safest.g_safe
        tsa_tmin   = tsa_safest.g_time / 60.0
        # same normalisation as NAMOA* -- direct comparison is valid
        tsa_norm   = tsa_safe / max(tsa_tmin, 1.0)
        tsa_gain   = (b1_norm - tsa_norm)    / max(b1_norm,    1e-6) * 100
        # TSA improvement over NAMOA*: positive = TSA found safer (less cost) route
        tsa_vs_namoa = (namoa_norm - tsa_norm) / max(namoa_norm, 1e-6) * 100

        # ── Build result row ──────────────────────────────────────────────
        row = {
            "query_id": i,
            "src_zone": q.src_zone, "tgt_zone": q.tgt_zone,
            "dist_m": q.dist_m, "mode": mode, "tod": tod,

            # B1 baseline
            "b1_safety_cost": round(b1_safe, 4),
            "b1_time_min":    round(b1_tmin, 3),
            "b1_cost_norm":   round(b1_norm, 6),

            # NAMOA* results
            "namoa_safety_cost": round(namoa_safe, 4),
            "namoa_time_min":    round(namoa_tmin, 3),
            "namoa_cost_norm":   round(namoa_norm, 6),
            "namoa_pareto_size": len(pareto),
            "namoa_latency_s":   round(namoa_latency, 3),
            "namoa_gain_pct":    round(namoa_gain, 4),

            # TSA-NAMOA* results
            "tsa_safety_cost": round(tsa_safe, 4),
            "tsa_time_min":    round(tsa_tmin, 3),
            "tsa_cost_norm":   round(tsa_norm, 6),
            "tsa_pareto_size": len(main_pareto),
            "tsa_latency_s":   round(tsa_latency, 3),
            "tsa_gain_pct":    round(tsa_gain, 4),
            "tsa_vs_namoa_pct": round(tsa_vs_namoa, 4),

            # Saturation
            "sigma":              round(sigma, 4),
            "eps_base":           eps_base,
            "eps_adaptive":       round(eps_adap, 6),
            "fallback_triggered": report.fallback_triggered,
            "saturation_label":   ("SATURATED" if sigma > SATURATION_THRESH
                                   else "MODERATE" if sigma > 0.5 else "SPREAD"),
            "pareto_before_fallback": report.pareto_size,
            "pareto_after_fallback":  report.final_pareto_size,
        }

        results.append(row)
        saturation_log.append({
            "query_id": i, "mode": mode, "tod": tod,
            "sigma": round(sigma, 4),
            "fallback": report.fallback_triggered,
            "pareto_before": report.pareto_size,
            "pareto_after": report.final_pareto_size,
        })

        if (i + 1) % 50 == 0 or args.dry_run:
            fb_rate = fallback_count / (i + 1) * 100
            print(f"  [{i+1}/{len(queries)}] Fallbacks: {fallback_count} "
                  f"({fb_rate:.1f}%) | Errors: {errors} | {ROUTE_CACHE.stats}")
            # Checkpoint save every 50 queries
            with open(out_path, "w") as f:
                json.dump(results, f, indent=2)

    except Exception as e:
        errors += 1
        if args.dry_run:
            import traceback; traceback.print_exc()
        continue

# ── Save ─────────────────────────────────────────────────────────────────
out_path = os.path.join(_ROOT, args.output)
with open(out_path, "w") as f:
    json.dump(results, f, indent=2)
print(f"\nTSA results saved: {out_path} ({len(results)} queries)")

sat_path = os.path.join(_ROOT, "data/tsa_saturation_analysis.json")
with open(sat_path, "w") as f:
    json.dump(saturation_log, f, indent=2)
print(f"Saturation log saved: {sat_path}")
print(ROUTE_CACHE.stats)   # Fix 1: cache hit summary


# ── Summary ───────────────────────────────────────────────────────────────
print("\n" + "=" * 65)
print("TSA-NAMOA* HEAD-TO-HEAD SUMMARY")
print("(All algorithms on IDENTICAL OD pairs -- no matching error)")
print("=" * 65)

print(f"\n{'TOD':<10} {'n':>4}  {'NAMOA* gain':>12}  {'TSA gain':>10}  {'TSA-NAMOA* delta':>16}  {'Fallbacks':>10}  {'Avg sigma':>10}")
print("-" * 75)

for tod_name in ["day", "twilight", "night"]:
    rows = [r for r in results if r["tod"] == tod_name]
    if not rows: continue
    ng  = [r["namoa_gain_pct"]    for r in rows]
    tg  = [r["tsa_gain_pct"]      for r in rows]
    vn  = [r["tsa_vs_namoa_pct"]  for r in rows]
    sig = [r["sigma"]             for r in rows]
    fbs = sum(1 for r in rows if r["fallback_triggered"])
    print(f"{tod_name.upper():<10} {len(rows):>4}  "
          f"{mean(ng):>+11.2f}%  {mean(tg):>+9.2f}%  "
          f"{mean(vn):>+15.2f}%  {fbs:>7}/{len(rows)}  "
          f"{mean(sig):>10.3f}")

print("-" * 75)
all_ng = [r["namoa_gain_pct"]   for r in results]
all_tg = [r["tsa_gain_pct"]     for r in results]
all_vn = [r["tsa_vs_namoa_pct"] for r in results]
all_fb = sum(1 for r in results if r["fallback_triggered"])
all_sg = [r["sigma"] for r in results]
print(f"{'OVERALL':<10} {len(results):>4}  "
      f"{mean(all_ng):>+11.2f}%  {mean(all_tg):>+9.2f}%  "
      f"{mean(all_vn):>+15.2f}%  {all_fb:>7}/{len(results)}  "
      f"{mean(all_sg):>10.3f}")

print()
print("By mode:")
for m in EVAL_MODES:
    rows = [r for r in results if r["mode"] == m]
    ng   = [r["namoa_gain_pct"] for r in rows]
    tg   = [r["tsa_gain_pct"]   for r in rows]
    if rows:
        print(f"  {m:<14}: NAMOA* {mean(ng):+.2f}% | TSA {mean(tg):+.2f}%")

namoa_lat = mean([r["namoa_latency_s"] for r in results])
tsa_lat   = mean([r["tsa_latency_s"]   for r in results])
print(f"\nAvg latency: NAMOA* = {namoa_lat:.3f}s | TSA = {tsa_lat:.3f}s (+{tsa_lat-namoa_lat:.3f}s overhead)")
print(f"Errors: {errors} | Total fallbacks: {all_fb} ({all_fb/max(len(results),1)*100:.1f}%)")

print("\n" + "=" * 65)
print("NEXT: python scripts/tsa_wilcoxon.py")
print("=" * 65)

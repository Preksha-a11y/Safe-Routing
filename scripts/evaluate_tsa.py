"""
evaluate_tsa.py  -  TSA-NAMOA* v2.0 Self-Contained Evaluation
==============================================================
CRISP v1.0  |  Twin-Probe Architecture Head-to-Head

Runs ALL THREE algorithms on IDENTICAL OD pairs in ONE script:
  B1  = Dijkstra (time-only, no safety) -- baseline
  NAMOA* = original bi-objective router (with base epsilon)
  TSA-NAMOA* v2.0 = Twin-Probe + NAMOA* with exact adaptive ε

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
from evaluation import (
    auto_detect_zones, build_zone_node_cache,
    sample_od_pairs, baseline_dijkstra
)
from pareto_saturation import (
    compute_saturation, compute_sigma_from_probes,
    adaptive_epsilon, adaptive_saturation_thresh,
    SATURATION_THRESH, _TOD_EPSILON_BASE,
)
from alt_heuristic_helper import build_combined_heuristic
from route_cache import ROUTE_CACHE   # Fix 1: LRU route cache

# ── CLI ─────────────────────────────────────────────────────────────────
parser = argparse.ArgumentParser()
parser.add_argument("--tod",     default=None, help="day|twilight|night|all")
parser.add_argument("--dry-run", action="store_true", help="First 10 queries only")
parser.add_argument("--output",  default=None, help="Override output path")
args = parser.parse_args()

# Dry-run uses temp paths so it NEVER overwrites main evaluation data
if args.dry_run:
    out_path = os.path.join(_ROOT, args.output or "data/tsa_eval_dryrun.json")
    sat_path = os.path.join(_ROOT, "data/tsa_saturation_dryrun.json")
    print("[DRY-RUN] Outputs: tsa_eval_dryrun.json / tsa_saturation_dryrun.json")
else:
    out_path = os.path.join(_ROOT, args.output or "data/tsa_evaluation_results.json")
    sat_path = os.path.join(_ROOT, "data/tsa_saturation_analysis.json")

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


# ── Start live factor cache (Fix B) so all queries use cached values ─────────
try:
    from live_factor_cache import start as _start_cache, get_cached_factors as _gcf
    _start_cache(eager_fetch=True)   # blocks ~1s for first real fetch
    _cached = _gcf()
    _traffic_live    = _cached.get("traffic_mult", 1.05)
    _weather_r       = _cached.get("r_weather",    0.0)
    _weather_desc    = _cached.get("weather_desc", "Clear")
    print(f"  [Cache] TomTom traffic multiplier : {_traffic_live:.2f}x")
    print(f"  [Cache] OWM weather               : {_weather_desc} (r_weather={_weather_r})")
except Exception as _e:
    print(f"  [Cache] Unavailable ({_e}), falling back to direct fetch...")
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
print("TSA-NAMOA* v2.0 Evaluation (Twin-Probe Head-to-Head)")
print(f"Started: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
print("=" * 65)

G = load_routing_graph(os.path.join(_ROOT, "data/bengaluru_routing_graph.graphml"))

# ── Generate or Load OD pairs ────────────────────────────────────────────
print("\nGenerating OD pairs...")
od_pairs_path = os.path.join(_ROOT, "data/eval_od_pairs.json")

if os.path.exists(od_pairs_path):
    print(f"Loading fixed OD pairs from {od_pairs_path}")
    with open(od_pairs_path, "r") as f:
        raw_pairs = json.load(f)
    from evaluation import ODPair
    od_pairs = [ODPair(**r) for r in raw_pairs]
else:
    zones      = auto_detect_zones(G, n_zones=8)
    zone_nodes = build_zone_node_cache(G, zones)
    od_pairs   = sample_od_pairs(G, zone_nodes, zones,
                                  n=N_OD_PAIRS * len(EVAL_MODES) * len(EVAL_TODS))
    # Save for future reproducible runs
    import dataclasses
    with open(od_pairs_path, "w") as f:
        json.dump([dataclasses.asdict(q) for q in od_pairs], f, indent=2)
print(f"Loaded {len(od_pairs)} OD pairs")

# ── Filter ───────────────────────────────────────────────────────────────
queries = od_pairs
if args.tod and args.tod != "all":
    queries = [q for q in queries if q.tod == args.tod]
    print(f"Filtered to TOD='{args.tod}': {len(queries)} queries")
if args.dry_run:
    queries = queries[:10]
    print(f"DRY RUN: {len(queries)} queries only")

print(f"\nRunning B1 + NAMOA* + TSA-NAMOA* v2.0 on {len(queries)} queries...\n")

# ── Main loop (Twin-Probe Architecture) ──────────────────────────────────
results        = []
saturation_log = []
short_circuit_count = 0
errors         = 0

for i, q in enumerate(queries):
    src, tgt = q.src_node, q.tgt_node
    mode, tod = q.mode, q.tod
    pre_dyn = DYN[tod]

    try:
        t_total = time.perf_counter()

        # ── Cache lookup ─────────────────────────────────────────────────
        cached = ROUTE_CACHE.get(src, tgt, mode, tod)
        if cached is not None:
            results.append(cached)
            continue

        def _run_search():
            # ── Subgraph Pruning ──────────────────────────────────────────
            from bbox_filter import adaptive_ellipse_subgraph
            G_sub = adaptive_ellipse_subgraph(G, src, tgt)

            # ── B1 (Dijkstra baseline) ────────────────────────────────────
            b1 = baseline_dijkstra(G_sub, src, tgt, mode, tod)
            b1_safe   = b1.get("safety_cost", 0)
            b1_tmin   = b1.get("travel_time_min", 1)
            b1_norm   = b1_safe / max(b1_tmin, 1.0)

            # ── Twin Probes ───────────────────────────────────────────────
            t_probe = time.perf_counter()
            fastest_probe = probe_time_optimal(
                G_sub, src, tgt, mode=mode, tod=tod, dyn=pre_dyn
            )
            safest_probe = probe_safety_optimal(
                G_sub, src, tgt, mode=mode, tod=tod, dyn=pre_dyn
            )
            probe_latency = time.perf_counter() - t_probe

            if not fastest_probe or not safest_probe:
                return None

            # Compute true sigma from probes
            true_sigma = compute_sigma_from_probes(fastest_probe, safest_probe)
            sat_thresh = adaptive_saturation_thresh(tod, mode)

            # ── SHORT CIRCUIT CHECK ───────────────────────────────────────
            if true_sigma > sat_thresh:
                # Probes are sufficient — no NAMOA* needed
                tsa_safest = safest_probe
                tsa_safe   = tsa_safest.g_safe
                tsa_tmin   = tsa_safest.g_time / 60.0
                tsa_norm   = tsa_safe / max(tsa_tmin, 1.0)

                return {
                    "short_circuited": True,
                    "probe_latency": probe_latency,
                    "namoa_latency": 0.0,
                    "tsa_latency_exact": probe_latency,
                    "b1_safe": b1_safe,
                    "b1_tmin": b1_tmin,
                    "b1_norm": b1_norm,
                    "tsa_safe": tsa_safe,
                    "tsa_tmin": tsa_tmin,
                    "tsa_norm": tsa_norm,
                    "pareto_size": 2,
                    "true_sigma": true_sigma,
                    "sigma_namoa": None,
                    "eps_base": _TOD_EPSILON_BASE.get(tod, 0.005),
                    "eps_adap": None,
                }

            # ── NAMOA* (base algorithm — with base epsilon) ───────────────
            eps_base = _TOD_EPSILON_BASE.get(tod, 0.005)
            t_namoa = time.perf_counter()
            h_fn = build_combined_heuristic(G_sub, tgt, mode, tod, G_full=G)
            pareto = namoa_star(
                G_sub, src, tgt,
                mode=mode, tod=tod,
                epsilon=eps_base,
                heuristic_fn=h_fn,
                dyn=pre_dyn,
                time_limit_s=15.0,
            )
            namoa_latency = time.perf_counter() - t_namoa

            if not pareto:
                return None

            namoa_safest = min(pareto, key=lambda L: L.g_safe)
            namoa_safe   = namoa_safest.g_safe
            namoa_tmin   = namoa_safest.g_time / 60.0
            namoa_norm   = namoa_safe / max(namoa_tmin, 1.0)
            namoa_gain   = (b1_norm - namoa_norm) / max(b1_norm, 1e-6) * 100

            # ── TSA-NAMOA* v2.0 (NAMOA* with exact adaptive epsilon) ─────
            eps_adap = adaptive_epsilon(tod, true_sigma)
            sigma_namoa = compute_saturation(pareto)

            t_tsa_start = time.perf_counter()
            if eps_adap < eps_base:
                pareto_tsa = namoa_star(
                    G_sub, src, tgt,
                    mode=mode, tod=tod,
                    epsilon=eps_adap,
                    heuristic_fn=h_fn,
                    dyn=pre_dyn,
                    time_limit_s=15.0,
                )
                tsa_search_time = time.perf_counter() - t_tsa_start
            else:
                pareto_tsa = list(pareto)
                tsa_search_time = 0.0  # reused NAMOA* results

            # TSA safest: pick from probes + NAMOA* Pareto
            all_candidates = list(pareto_tsa) if pareto_tsa else list(pareto)
            if safest_probe.g_safe < min(L.g_safe for L in all_candidates):
                all_candidates.append(safest_probe)

            tsa_safest = min(all_candidates, key=lambda L: L.g_safe)
            tsa_safe   = tsa_safest.g_safe
            tsa_tmin   = tsa_safest.g_time / 60.0
            tsa_norm   = tsa_safe / max(tsa_tmin, 1.0)

            true_tsa_latency = probe_latency + tsa_search_time

            return {
                "short_circuited": False,
                "probe_latency": probe_latency,
                "namoa_latency": namoa_latency,
                "tsa_latency_exact": true_tsa_latency,
                "namoa_gain": namoa_gain,
                "b1_safe": b1_safe,
                "b1_tmin": b1_tmin,
                "b1_norm": b1_norm,
                "namoa_safe": namoa_safe,
                "namoa_tmin": namoa_tmin,
                "namoa_norm": namoa_norm,
                "tsa_safe": tsa_safe,
                "tsa_tmin": tsa_tmin,
                "tsa_norm": tsa_norm,
                "pareto_size": len(pareto),
                "pareto_tsa_size": len(pareto_tsa) if pareto_tsa else len(pareto),
                "true_sigma": true_sigma,
                "sigma_namoa": sigma_namoa,
                "eps_base": eps_base,
                "eps_adap": eps_adap,
            }

        import concurrent.futures
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(_run_search)
            try:
                query_res = future.result(timeout=35.0)
            except concurrent.futures.TimeoutError:
                print(f"  [Timeout] Query {i+1} hung for >35s. Skipping.")
                errors += 1
                continue

        if query_res is None:
            print(f"  [Error] Failed query")
            errors += 1
            continue

        res = query_res
        is_sc = res["short_circuited"]
        if is_sc:
            short_circuit_count += 1

        b1_safe = res["b1_safe"]
        b1_tmin = res["b1_tmin"]
        b1_norm = res["b1_norm"]

        true_sigma  = res["true_sigma"]
        sigma_namoa = res.get("sigma_namoa")
        tsa_latency = res["tsa_latency_exact"]

        tsa_safe = res["tsa_safe"]
        tsa_tmin = res["tsa_tmin"]
        tsa_norm = res["tsa_norm"]
        tsa_gain = (b1_norm - tsa_norm) / max(b1_norm, 1e-6) * 100
        eps_base = res["eps_base"]
        eps_adap = res.get("eps_adap")

        if is_sc:
            # Short-circuited: no base NAMOA* run, use probes as NAMOA* proxy
            namoa_safe  = tsa_safe
            namoa_tmin  = tsa_tmin
            namoa_norm  = tsa_norm
            namoa_gain  = tsa_gain
            namoa_latency = 0.0
            tsa_vs_namoa = 0.0
        else:
            namoa_safe  = res["namoa_safe"]
            namoa_tmin  = res["namoa_tmin"]
            namoa_norm  = res["namoa_norm"]
            namoa_gain  = res["namoa_gain"]
            namoa_latency = res["namoa_latency"]
            tsa_vs_namoa = (namoa_norm - tsa_norm) / max(namoa_norm, 1e-6) * 100

        # Saturation label
        if true_sigma > SATURATION_THRESH:
            sat_label = "SATURATED"
        elif true_sigma > 0.5:
            sat_label = "MODERATE"
        else:
            sat_label = "SPREAD"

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
            "namoa_pareto_size": res["pareto_size"],
            "namoa_latency_s":   round(namoa_latency, 3),
            "namoa_gain_pct":    round(namoa_gain, 4),

            # TSA-NAMOA* v2.0 results
            "tsa_safety_cost": round(tsa_safe, 4),
            "tsa_time_min":    round(tsa_tmin, 3),
            "tsa_cost_norm":   round(tsa_norm, 6),
            "tsa_pareto_size": res.get("pareto_tsa_size", res["pareto_size"]),
            "tsa_latency_s":   round(tsa_latency, 3),
            "tsa_gain_pct":    round(tsa_gain, 4),
            "tsa_vs_namoa_pct": round(tsa_vs_namoa, 4),

            # Twin-Probe specific
            "probe_latency_s":  round(res["probe_latency"], 3),
            "short_circuited":  is_sc,
            "true_sigma":       round(true_sigma, 4),
            "sigma_namoa":      round(sigma_namoa, 4) if sigma_namoa is not None else None,
            "eps_base":         eps_base,
            "eps_adaptive":     round(eps_adap, 6) if eps_adap is not None else None,
            "saturation_label": sat_label,
        }

        results.append(row)
        saturation_log.append({
            "query_id": i, "mode": mode, "tod": tod,
            "true_sigma": round(true_sigma, 4),
            "sigma_namoa": round(sigma_namoa, 4) if sigma_namoa is not None else None,
            "short_circuited": is_sc,
            "pareto_size": res["pareto_size"],
        })

        if (i + 1) % 50 == 0 or args.dry_run:
            sc_rate = short_circuit_count / (i + 1) * 100
            sat_rate = sum(1 for r in results if r.get("true_sigma", 0) > SATURATION_THRESH) / max(len(results), 1) * 100
            print(f"  [{i+1}/{len(queries)}] Short-circuits: {short_circuit_count} "
                  f"({sc_rate:.1f}%) | σ>0.85: {sat_rate:.1f}% | "
                  f"Errors: {errors} | {ROUTE_CACHE.stats}")
            # Checkpoint save every 50 queries
            with open(out_path, "w") as f:
                json.dump(results, f, indent=2)

    except Exception as e:
        errors += 1
        if args.dry_run:
            import traceback; traceback.print_exc()
        continue

# ── Save ─────────────────────────────────────────────────────────────────
with open(out_path, "w") as f:
    json.dump(results, f, indent=2)
print(f"\nTSA v2.0 results saved: {out_path} ({len(results)} queries)")

with open(sat_path, "w") as f:
    json.dump(saturation_log, f, indent=2)
print(f"Saturation log saved: {sat_path}")

print(ROUTE_CACHE.stats)


# ── Summary ───────────────────────────────────────────────────────────────
print("\n" + "=" * 75)
print("TSA-NAMOA* v2.0 HEAD-TO-HEAD SUMMARY (Twin-Probe Architecture)")
print("(All algorithms on IDENTICAL OD pairs -- no matching error)")
print("=" * 75)

print(f"\n{'TOD':<10} {'n':>4}  {'NAMOA* gain':>12}  {'TSA gain':>10}  "
      f"{'TSA-NAMOA*Δ':>12}  {'Short-circ':>10}  {'σ>0.85':>8}  {'Avg σ':>8}")
print("-" * 85)

for tod_name in ["day", "twilight", "night"]:
    rows = [r for r in results if r["tod"] == tod_name]
    if not rows: continue
    ng  = [r["namoa_gain_pct"]    for r in rows]
    tg  = [r["tsa_gain_pct"]      for r in rows]
    vn  = [r["tsa_vs_namoa_pct"]  for r in rows]
    sig = [r["true_sigma"]        for r in rows]
    scs = sum(1 for r in rows if r["short_circuited"])
    sat_count = sum(1 for r in rows if r["true_sigma"] > SATURATION_THRESH)
    print(f"{tod_name.upper():<10} {len(rows):>4}  "
          f"{mean(ng):>+11.2f}%  {mean(tg):>+9.2f}%  "
          f"{mean(vn):>+11.2f}%  {scs:>7}/{len(rows)}  "
          f"{sat_count:>5}/{len(rows)}  "
          f"{mean(sig):>8.3f}")

print("-" * 85)
all_ng = [r["namoa_gain_pct"]   for r in results]
all_tg = [r["tsa_gain_pct"]     for r in results]
all_vn = [r["tsa_vs_namoa_pct"] for r in results]
all_sc = sum(1 for r in results if r["short_circuited"])
all_sat = sum(1 for r in results if r["true_sigma"] > SATURATION_THRESH)
all_sg = [r["true_sigma"] for r in results]
print(f"{'OVERALL':<10} {len(results):>4}  "
      f"{mean(all_ng):>+11.2f}%  {mean(all_tg):>+9.2f}%  "
      f"{mean(all_vn):>+11.2f}%  {all_sc:>7}/{len(results)}  "
      f"{all_sat:>5}/{len(results)}  "
      f"{mean(all_sg):>8.3f}")

print()
print("By mode:")
for m in EVAL_MODES:
    rows = [r for r in results if r["mode"] == m]
    ng   = [r["namoa_gain_pct"] for r in rows]
    tg   = [r["tsa_gain_pct"]   for r in rows]
    scs  = sum(1 for r in rows if r["short_circuited"])
    if rows:
        print(f"  {m:<14}: NAMOA* {mean(ng):+.2f}% | TSA {mean(tg):+.2f}% | "
              f"Short-circuits: {scs}/{len(rows)}")

# Latency breakdown
probe_lats = [r["probe_latency_s"] for r in results]
namoa_lats = [r["namoa_latency_s"] for r in results if not r["short_circuited"]]
tsa_lats   = [r["tsa_latency_s"]   for r in results]
sc_lats    = [r["tsa_latency_s"]   for r in results if r["short_circuited"]]
nonsc_lats = [r["tsa_latency_s"]   for r in results if not r["short_circuited"]]

print(f"\nLatency breakdown:")
print(f"  Avg probe latency    : {mean(probe_lats):.3f}s")
if namoa_lats:
    print(f"  Avg NAMOA* latency   : {mean(namoa_lats):.3f}s (non-short-circuited only)")
print(f"  Avg TSA total latency: {mean(tsa_lats):.3f}s")
if sc_lats:
    print(f"    Short-circuited    : {mean(sc_lats):.3f}s (probes only)")
if nonsc_lats:
    print(f"    Non-short-circuited: {mean(nonsc_lats):.3f}s (probes + NAMOA*)")
print(f"  Errors: {errors} | Short-circuits: {all_sc} ({all_sc/max(len(results),1)*100:.1f}%)")

print("\n" + "=" * 75)
print("NEXT: python scripts/tsa_wilcoxon.py")
print("=" * 75)

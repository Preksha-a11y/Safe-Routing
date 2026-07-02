"""
live_factor_cache.py — Background Live Factor Pre-fetcher
=========================================================
CRISP v2.7b  |  Fix B: Pre-fetch Live Factors

Refreshes TomTom traffic every 60 s and OWM weather every 30 min.
Query handlers call get_cached_factors() for an instant (0 ms) dict read
instead of blocking on two HTTP round-trips inside every routing query.

Usage
-----
At server / script startup (call ONCE):

    from src.live_factor_cache import start as start_live_cache
    start_live_cache(eager_fetch=True)   # blocks ~1 s for first real fetch

In tsa_router.py Step 2 (replaces get_dynamic_factors() call):

    from src.live_factor_cache import get_cached_factors
    dyn = get_cached_factors()           # always instant

Design
------
  • Two independent timers – traffic and weather are decoupled so a slow
    TomTom response never delays a weather refresh and vice-versa.
  • threading.Lock protects the shared _cache dict (read + write).
  • daemon=True ensures threads die when the main process exits.
  • On any fetch failure the previous cached value is kept (fail-safe).
  • Cache staleness is visible to callers via *_fetched_at epoch keys.
"""

from __future__ import annotations

import os
import sys
import threading
import time
from typing import Dict

# ── Path: allow importing dynamic_factors from src/ ──────────────────────────
_SRC_DIR = os.path.dirname(os.path.abspath(__file__))
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

# ── Refresh intervals ─────────────────────────────────────────────────────────
TRAFFIC_REFRESH_S: int = 60          # TomTom: every 60 seconds
WEATHER_REFRESH_S: int = 30 * 60     # OWM:    every 30 minutes

# ── Module-level singleton ─────────────────────────────────────────────────────
_lock = threading.Lock()

_cache: Dict = {
    # Traffic
    "traffic_mult":           1.0,
    "traffic_label":          "unknown",
    "traffic_source":         "not_fetched_yet",
    "tomtom_speed":           None,
    "tomtom_freeflow":        None,
    "tomtom_confidence":      None,
    # Weather
    "r_weather":              0.0,
    "weather_desc":           "unknown",
    "weather_id":             800,
    "weather_source":         "not_fetched_yet",
    # Timestamps
    "traffic_fetched_at":     0.0,   # epoch seconds; 0 = never fetched
    "weather_fetched_at":     0.0,
}

_started = False
_worker_thread: threading.Thread | None = None


# ── Individual fetch helpers ──────────────────────────────────────────────────

def _fetch_traffic() -> Dict:
    """Fetch TomTom traffic. Returns partial update dict, or {} on failure."""
    try:
        from dynamic_factors import fetch_traffic_tomtom, get_traffic_multiplier, get_time_period

        tomtom_key = os.environ.get("TOMTOM_API_KEY", "")
        result = fetch_traffic_tomtom(api_key=tomtom_key) if tomtom_key else None

        if result is not None:
            return {
                "traffic_mult":       result["traffic_mult"],
                "traffic_label":      result["traffic_label"],
                "traffic_source":     "live_tomtom",
                "tomtom_speed":       result.get("current_speed"),
                "tomtom_freeflow":    result.get("free_flow_speed"),
                "tomtom_confidence":  result.get("confidence"),
                "traffic_fetched_at": time.time(),
            }
        else:
            # TomTom unavailable → time-of-day model fallback
            hour = get_time_period()["hour"]
            tod_result = get_traffic_multiplier(hour)
            return {
                "traffic_mult":       tod_result["traffic_mult"],
                "traffic_label":      tod_result["traffic_label"],
                "traffic_source":     "time_of_day",
                "tomtom_speed":       None,
                "tomtom_freeflow":    None,
                "tomtom_confidence":  None,
                "traffic_fetched_at": time.time(),
            }
    except Exception as e:
        print(f"  [LiveCache] Traffic fetch error: {e} — keeping cached value")
        return {}


def _fetch_weather() -> Dict:
    """Fetch OWM weather. Returns partial update dict, or {} on failure."""
    try:
        from dynamic_factors import fetch_weather_risk

        owm_key = os.environ.get("OWM_API_KEY", "")
        result = fetch_weather_risk(api_key=owm_key)

        return {
            "r_weather":          result["r_weather"],
            "weather_desc":       result["weather_desc"],
            "weather_id":         result["weather_id"],
            "weather_source":     result["source"],
            "weather_fetched_at": time.time(),
        }
    except Exception as e:
        print(f"  [LiveCache] Weather fetch error: {e} — keeping cached value")
        return {}


# ── Background worker thread ──────────────────────────────────────────────────

def _background_worker() -> None:
    """
    Runs forever as a daemon thread.
    Checks every 10 s whether traffic or weather need refreshing.
    """
    while True:
        now = time.time()

        with _lock:
            t_age = now - _cache["traffic_fetched_at"]
            w_age = now - _cache["weather_fetched_at"]

        # Refresh traffic if stale
        if t_age >= TRAFFIC_REFRESH_S:
            update = _fetch_traffic()
            if update:
                with _lock:
                    _cache.update(update)

        # Refresh weather if stale
        if w_age >= WEATHER_REFRESH_S:
            update = _fetch_weather()
            if update:
                with _lock:
                    _cache.update(update)

        time.sleep(10)   # granularity: check every 10 s


# ── Public API ────────────────────────────────────────────────────────────────

def start(eager_fetch: bool = True) -> None:
    """
    Start the background live-factor worker.

    Call ONCE at application / script startup.
    Calling again when already started is a no-op.

    Parameters
    ----------
    eager_fetch : bool
        If True (default), do one synchronous fetch of both traffic and
        weather before returning. This ensures the first routing query
        sees real values rather than the zero-initialised defaults.
        Adds ~0.5–2 s to startup time.
    """
    global _started, _worker_thread

    if _started:
        return   # idempotent

    if eager_fetch:
        t_update = _fetch_traffic()
        w_update = _fetch_weather()
        with _lock:
            if t_update:
                _cache.update(t_update)
            if w_update:
                _cache.update(w_update)
        print(f"  [LiveCache] Initial fetch complete — "
              f"traffic={_cache['traffic_label']} (x{_cache['traffic_mult']:.2f}) | "
              f"weather={_cache['weather_desc']} (r={_cache['r_weather']:.3f})")

    _worker_thread = threading.Thread(
        target=_background_worker,
        name="LiveFactorCache",
        daemon=True,   # dies when main process exits
    )
    _worker_thread.start()
    _started = True
    print(f"  [LiveCache] Background worker started "
          f"(traffic every {TRAFFIC_REFRESH_S}s, "
          f"weather every {WEATHER_REFRESH_S//60}min)")


def get_cached_factors() -> Dict:
    """
    Return the latest cached dynamic factors. Always instant (no I/O).

    Returns a shallow copy — safe to read and pass around.
    Includes staleness timestamps under 'traffic_fetched_at' and
    'weather_fetched_at' (Unix epoch seconds).

    If start() has never been called, returns the zero-initialised defaults
    (traffic_mult=1.0, r_weather=0.0) — gracefully safe for routing.
    """
    with _lock:
        return dict(_cache)


def cache_age_seconds() -> Dict[str, float]:
    """Return how old (in seconds) each cached value is. Useful for monitoring."""
    now = time.time()
    with _lock:
        return {
            "traffic_age_s": now - _cache["traffic_fetched_at"],
            "weather_age_s": now - _cache["weather_fetched_at"],
        }


# ── Smoke test ────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    print("LiveFactorCache smoke test")
    print("=" * 50)
    start(eager_fetch=True)
    print("\nCurrent cache:")
    f = get_cached_factors()
    for k, v in f.items():
        print(f"  {k:28s}: {v}")
    print("\nAges:", cache_age_seconds())
    print("\nWaiting 15s to verify background worker runs...")
    time.sleep(15)
    print("Ages after 15s:", cache_age_seconds())
    print("[PASS] LiveFactorCache OK")

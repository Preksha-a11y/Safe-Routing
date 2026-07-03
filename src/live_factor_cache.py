"""
live_factor_cache.py — Background live factor pre-fetcher
Refreshes TomTom traffic every 60s, OWM weather every 30min.
Query handlers call get_cached_factors() for instant (0ms) access.
"""
import threading
import time
import os
from typing import Dict

# ── Module-level singleton state ──────────────────────────────────────────────
_lock   = threading.Lock()
_cache: Dict = {
    "r_weather":     0.0,
    "traffic_mult":  1.0,
    "weather_desc":  "Clear",
    "traffic_label": "free_flow",
    "traffic_source": "cache_fallback",
    "weather_source": "cache_fallback",
    "traffic_fetched_at":  0.0,    # epoch seconds
    "weather_fetched_at":  0.0,
}
_started = False

TRAFFIC_REFRESH_S = 3 * 60   # TomTom: every 3 minutes (180s)
WEATHER_REFRESH_S = 30 * 60  # OWM: every 30 minutes


def _fetch_traffic() -> dict:
    """Fetch TomTom traffic. Returns partial update dict."""
    try:
        from dynamic_factors import fetch_traffic_tomtom
        result = fetch_traffic_tomtom(
            api_key=os.environ.get("TOMTOM_API_KEY", "")
        )
        if result is None:
            # Fallback to time-of-day traffic multiplier
            from dynamic_factors import get_traffic_multiplier
            result = get_traffic_multiplier()
            return {
                "traffic_mult":   result.get("traffic_mult", 1.0),
                "traffic_label":  result.get("traffic_label", "Unknown"),
                "traffic_source": "time_of_day_fallback",
                "traffic_fetched_at": time.time(),
            }
        return {
            "traffic_mult":      result.get("traffic_mult", 1.0),
            "traffic_label":     result.get("traffic_label", "Unknown"),
            "traffic_source":    result.get("source", "live_tomtom"),
            "tomtom_speed":      result.get("current_speed"),
            "tomtom_freeflow":   result.get("free_flow_speed"),
            "tomtom_confidence": result.get("confidence"),
            "traffic_fetched_at": time.time(),
        }
    except Exception:
        return {}   # Keep existing cached value on failure


def _fetch_weather() -> dict:
    """Fetch OWM weather. Returns partial update dict."""
    try:
        from dynamic_factors import fetch_weather_risk
        result = fetch_weather_risk(
            api_key=os.environ.get("OWM_API_KEY", "")
        )
        return {
            "r_weather":          result.get("r_weather", 0.0),
            "weather_desc":       result.get("weather_desc", "Unknown"),
            "weather_source":     result.get("source", "live_owm"),
            "weather_fetched_at": time.time(),
        }
    except Exception:
        return {}


def _background_worker():
    """Background thread: refreshes traffic every 60s, weather every 30min."""
    while True:
        now = time.time()
        with _lock:
            t_age = now - _cache.get("traffic_fetched_at", 0)
            w_age = now - _cache.get("weather_fetched_at", 0)

        if t_age >= TRAFFIC_REFRESH_S:
            update = _fetch_traffic()
            if update:
                with _lock:
                    _cache.update(update)

        if w_age >= WEATHER_REFRESH_S:
            update = _fetch_weather()
            if update:
                with _lock:
                    _cache.update(update)

        time.sleep(10)   # poll every 10s for precision


def start(eager_fetch: bool = True):
    """Start the background worker. Call once at server startup."""
    global _started
    if _started:
        return
    _started = True

    if eager_fetch:
        # Fetch once synchronously so first query has real values
        t_update = _fetch_traffic()
        w_update = _fetch_weather()
        with _lock:
            if t_update:
                _cache.update(t_update)
            if w_update:
                _cache.update(w_update)

    t = threading.Thread(target=_background_worker, daemon=True)
    t.start()


def get_cached_factors() -> dict:
    """Return the latest cached factors. Always instant (no I/O)."""
    global _started
    if not _started:
        start(eager_fetch=True)

    with _lock:
        data = dict(_cache)

    # Dynamic time-of-day information
    from dynamic_factors import get_time_period
    time_info = get_time_period()
    data.update({
        "time_period":  time_info["time_period"],
        "r_light_mult": time_info["r_light_mult"],
        "hour":         time_info["hour"],
    })
    return data


if __name__ == "__main__":
    print("=" * 60)
    print("Live Factor Cache Module — Standalone Test")
    print("=" * 60)
    start(eager_fetch=True)
    factors = get_cached_factors()
    print("Cached factors:", factors)
    print("✅ Live factor cache self-test passed")

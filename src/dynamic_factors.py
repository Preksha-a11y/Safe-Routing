"""
dynamic_factors.py -- Live & Time-Adaptive Safety Factors
CRISP v1.0

Handles the 4 factors that were incorrectly static:
  1. Weather         -- Live OpenWeatherMap API (r_weather: 0.0 clear -> 1.0 thunderstorm)
  2. Traffic         -- Live TomTom Traffic Flow API (freeFlow/currentSpeed ratio)
                        Fallback: time-of-day model (rush hours 8-10am, 5-8pm)
  3. Network Cov.    -- Planned: OpenCelliD database (static, processed once)
  4. Lighting        -- 3-period model: day / twilight / night (auto-detected)

Usage in router.py:
    from dynamic_factors import get_dynamic_factors
    factors = get_dynamic_factors(
        lat=12.9716, lon=77.5946,
        owm_api_key="...",
        tomtom_api_key="..."
    )
    # factors = {"r_weather": 0.6, "traffic_mult": 1.4, "time_period": "twilight"}
"""

import urllib.request
import urllib.error
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict
from zoneinfo import ZoneInfo

# ── CONSTANTS ─────────────────────────────────────────────────────────────────
# Bengaluru city center coordinates (used for weather fetch)
BLR_LAT = 12.9716
BLR_LON = 77.5946

# OWM weather condition code -> r_weather mapping
# Source: https://openweathermap.org/weather-conditions
WEATHER_RISK = {
    # Thunderstorm (200-232) -- extreme
    range(200, 233): 1.0,
    # Drizzle (300-321) -- slippery, poor visibility
    range(300, 322): 0.3,
    # Rain (500-531) -- dangerous
    range(500, 532): 0.6,
    # Snow (600-622) -- rare in Bengaluru but handle anyway
    range(600, 623): 0.7,
    # Atmosphere: fog/mist/haze (700-781) -- low visibility
    range(700, 782): 0.5,
    # Clear sky (800) -- no risk
    range(800, 801): 0.0,
    # Clouds (801-804) -- slight reduction
    range(801, 805): 0.1,
}

# ── LIGHTING TIME PERIODS ─────────────────────────────────────────────────────
# Bengaluru (12.97°N, 77.59°E)
# Sunrise: ~6:00-6:30am all year (±15 min seasonal variation)
# Sunset:  ~6:00-6:30pm all year (±15 min seasonal variation)
# Street lights: BBMP activates ~30 min after sunset, off 30 min before sunrise

LIGHT_PERIOD_HOURS = {
    # (start_hour_inclusive, end_hour_exclusive) -> period name
    "day":      (8, 17),    # 8:00am - 5:30pm: full daylight
    "twilight": None,       # everything between day and night (see get_time_period)
    "night":    (20, 6),    # 8:00pm - 6:00am: full night
}
# Twilight = 5:00pm-8:00pm ONLY (evening rush hour in Bengaluru)

# r_light multipliers per period
LIGHT_PERIOD_MULT = {
    "day":      0.0,   # Sunlight -- lighting factor irrelevant
    "twilight": 0.5,   # Dropping visibility, lights not fully on
    "night":    1.0,   # Full static lighting risk applies
}

# ── TOMTOM TRAFFIC FLOW CONFIG ───────────────────────────────────────────────
# API: https://developer.tomtom.com/traffic-api/documentation/traffic-flow/flow-segment-data
# Endpoint: /traffic/services/4/flowSegmentData/absolute/10/json
# Free tier: 2,500 requests/day (well above our ~1-2/day usage)
#
# traffic_mult mapping:
#   freeFlow/current = 1.0  -> traffic_mult = 1.0  (no congestion, no extra risk)
#   freeFlow/current = 1.5  -> traffic_mult = 1.5  (moderate, 50% extra traffic risk)
#   freeFlow/current = 2.0  -> traffic_mult = 2.0  (severe gridlock)
# Capped at 2.0 to avoid extreme outliers affecting routing stability.
TOMTOM_BASE_URL = "https://api.tomtom.com/traffic/services/4/flowSegmentData/absolute/10/json"
TOMTOM_CREDENTIAL_PATH = Path(__file__).resolve().parents[1] / "cache" / "tomtom.dpapi"

TRAFFIC_LABELS = [
    (1.0,  1.1,  "free_flow"),
    (1.1,  1.3,  "light_traffic"),
    (1.3,  1.6,  "moderate_traffic"),
    (1.6,  2.01, "heavy_traffic"),
]


TRAFFIC_SCHEDULE = [
    # (start_hour, end_hour, multiplier, label)
    (0,  6,  0.3, "early_morning"),   # 12am-6am: minimal traffic
    (6,  8,  0.8, "morning_buildup"), # 6am-8am: building up
    (8,  10, 1.5, "morning_rush"),    # 8am-10am: peak rush
    (10, 17, 1.0, "midday"),          # 10am-5pm: normal flow
    (17, 20, 1.5, "evening_rush"),    # 5pm-8pm: Bengaluru worst rush hour
    (20, 22, 0.6, "late_evening"),    # 8pm-10pm: reducing
    (22, 24, 0.4, "night"),           # 10pm-12am: low traffic
]



# ── TOMTOM LIVE TRAFFIC FETCH ─────────────────────────────────────────────────
def get_tomtom_api_key() -> str:
    """Read the environment override or the local, user-encrypted Windows key."""
    key = os.environ.get("TOMTOM_API_KEY", "").strip()
    if key or os.name != "nt":
        return key
    try:
        import win32crypt
        from pywintypes import error as CredentialError
    except ImportError:
        return ""
    try:
        encrypted = TOMTOM_CREDENTIAL_PATH.read_bytes()
        _, key_bytes = win32crypt.CryptUnprotectData(encrypted, None, None, None, 1)
        return key_bytes.decode("utf-8").strip()
    except (OSError, CredentialError, UnicodeError):
        return ""


def fetch_traffic_tomtom(lat: float = BLR_LAT, lon: float = BLR_LON,
                         api_key: str = None, timeout: int = 8) -> Dict:
    """
    Fetch live traffic flow data from TomTom Traffic Flow API.

    Uses the /flowSegmentData endpoint to get current speed vs free-flow
    speed ratio for the road nearest to (lat, lon).

    Returns dict with:
      traffic_mult  : float  1.0 (free flow) to 2.0 (gridlock)
      traffic_label : str    human-readable label
      current_speed : float  km/h (or None if unavailable)
      free_flow_speed: float km/h (or None if unavailable)
      source        : str    'live_tomtom' | 'time_of_day_fallback'
    """
    api_key = api_key or get_tomtom_api_key()
    if not api_key:
        return None  # Signal to caller: use fallback

    try:
        params = f"point={lat},{lon}&unit=KMPH&openLr=false&key={api_key}"
        url = f"{TOMTOM_BASE_URL}?{params}"
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "CRISP/2.7b traffic-monitor"}
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))

        flow = data.get("flowSegmentData", {})
        current_speed   = float(flow["currentSpeed"])
        free_flow_speed = float(flow["freeFlowSpeed"])
        road_closure    = bool(flow.get("roadClosure",       False))
        confidence      = float(flow.get("confidence",       1.0))

        if road_closure:
            # Road closed = maximum traffic risk
            mult  = 2.0
            label = "road_closure"
        elif free_flow_speed < 1.0 or current_speed < 1.0:
            mult  = 1.0
            label = "free_flow"
        else:
            # Congestion ratio: how much slower than free flow?
            ratio = free_flow_speed / max(current_speed, 1.0)
            mult  = round(min(2.0, max(1.0, ratio)), 2)
            label = "free_flow"
            for lo, hi, lbl in TRAFFIC_LABELS:
                if lo <= mult < hi:
                    label = lbl
                    break

        return {
            "traffic_mult":      mult,
            "traffic_label":     label,
            "current_speed":     round(current_speed, 1),
            "free_flow_speed":   round(free_flow_speed, 1),
            "confidence":        round(confidence, 2),
            "source":            "live_tomtom",
        }

    except urllib.error.HTTPError as e:
        status = e.code
        if status == 403:
            print("  [TomTom] Auth failed (403). Check API key and Traffic Flow API enabled.")
        elif status == 429:
            print("  [TomTom] Rate limited (429). Using time-of-day fallback.")
        else:
            print(f"  [TomTom] HTTP error {status}. Using time-of-day fallback.")
        return None
    except Exception as e:
        print(f"  [TomTom] Request failed ({type(e).__name__}). Using time-of-day fallback.")
        return None


# ── OWM WEATHER FETCH ─────────────────────────────────────────────────────
def _owm_code_to_risk(weather_id: int) -> float:
    """Map OpenWeatherMap condition code to r_weather [0.0, 1.0]."""
    for code_range, risk in WEATHER_RISK.items():
        if weather_id in code_range:
            return risk
    return 0.2  # Unknown condition -- minor risk


def fetch_weather_risk(lat: float = BLR_LAT, lon: float = BLR_LON,
                       api_key: str = None, timeout: int = 8) -> Dict:
    """
    Fetch current weather from OpenWeatherMap and return risk factors.

    Returns dict with:
      r_weather     : float [0.0, 1.0]
      weather_desc  : str   e.g. "moderate rain"
      weather_id    : int   OWM condition code
      source        : str   "live_owm" | "fallback_clear"
    """
    if not api_key:
        api_key = os.environ.get("OWM_API_KEY", "")

    if not api_key:
        # No API key -- graceful fallback (Bengaluru is mostly clear/cloudy)
        return {
            "r_weather":    0.0,
            "weather_desc": "clear (no API key -- fallback)",
            "weather_id":   800,
            "source":       "fallback_clear"
        }

    url = (f"https://api.openweathermap.org/data/2.5/weather"
           f"?lat={lat}&lon={lon}&appid={api_key}&units=metric")

    try:
        req = urllib.request.Request(url, headers={
            "User-Agent": "CRISP/2.7b"
        })
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))

        weather = data.get("weather", [{}])[0]
        weather_id   = weather.get("id", 800)
        weather_desc = weather.get("description", "clear")
        r_weather    = _owm_code_to_risk(weather_id)

        # Rain intensity bonus: check actual rainfall mm/h if available
        rain_mm = data.get("rain", {}).get("1h", 0.0)
        if rain_mm > 20:   # Heavy rain > 20mm/h
            r_weather = min(1.0, r_weather + 0.2)
        elif rain_mm > 7:  # Moderate rain
            r_weather = min(1.0, r_weather + 0.1)

        return {
            "r_weather":    round(r_weather, 3),
            "weather_desc": weather_desc,
            "weather_id":   weather_id,
            "rain_mm_h":    rain_mm,
            "temp_c":       data.get("main", {}).get("temp", 0),
            "source":       "live_owm"
        }

    except urllib.error.URLError as e:
        print(f"  [Weather] Network error: {e.reason}. Using clear fallback.")
        return {"r_weather": 0.0, "weather_desc": "clear (network error)",
                "weather_id": 800, "source": "fallback_clear"}
    except Exception as e:
        print(f"  [Weather] Error: {e}. Using clear fallback.")
        return {"r_weather": 0.0, "weather_desc": "clear (error)",
                "weather_id": 800, "source": "fallback_clear"}


# ── TRAFFIC FACTOR ────────────────────────────────────────────────────────────
def get_traffic_multiplier(hour: int = None) -> Dict:
    """
    Return traffic risk multiplier based on current IST hour.

    The static r_traffic (from OSM highway type) is multiplied by this.
    Example: residential road r_traffic=0.2 x 1.5 (rush) = 0.3 effective risk.

    Args:
        hour: 0-23 IST hour. If None, uses current system time.

    Returns dict with:
      traffic_mult  : float  multiplier for r_traffic
      traffic_label : str    e.g. "morning_rush"
    """
    if hour is None:
        # IST timezone — ensures correct time-of-day even on non-IST servers
        hour = datetime.now(ZoneInfo("Asia/Kolkata")).hour

    for start, end, mult, label in TRAFFIC_SCHEDULE:
        if start <= hour < end:
            return {"traffic_mult": mult, "traffic_label": label}

    # Should not reach here but default to normal
    return {"traffic_mult": 1.0, "traffic_label": "midday"}


# ── LIGHTING / TIME PERIOD ────────────────────────────────────────────────────
def get_time_period(hour: int = None) -> Dict:
    """
    Classify current time as day / twilight / night.

    3 periods for Bengaluru (12.97°N):
      Day:      5:00am - 5:00pm  (full sunlight + early morning)
      Twilight: 5:00pm - 8:00pm  (evening rush hour — CRITICAL safety gap)
      Night:    8:00pm - 5:00am  (darkness, streetlights)

    The twilight period (r_light_mult=0.5) reflects the dangerous transition:
    - Visibility dropping but eyes not yet night-adapted
    - Street lights activating slowly (BBMP ~30 min delay)
    - Crime statistics show elevated incidents at dusk

    Args:
        hour: 0-23 hour. If None, uses current system time.

    Returns dict with:
      time_period    : str   "day" | "twilight" | "night"
      r_light_mult   : float  0.0 (day) | 0.5 (twilight) | 1.0 (night)
      hour           : int   the hour used
    """
    if hour is None:
        # IST timezone — ensures correct time-of-day even on non-IST servers
        hour = datetime.now(ZoneInfo("Asia/Kolkata")).hour

    # Day: 5am to 5pm (expanded to include early morning — not rush hour)
    if 5 <= hour < 17:
        period = "day"
    # Twilight: 5pm-8pm ONLY (evening rush hour in Bengaluru)
    elif 17 <= hour < 20:
        period = "twilight"
    # Night: 8pm to 5am
    else:
        period = "night"

    result = LIGHT_PERIOD_MULT[period]
    result = max(0.0, min(1.0, result))
    return {
        "time_period":  period,
        "r_light_mult": result,
        "hour":         hour
    }


# ── COMBINED DYNAMIC FACTORS ──────────────────────────────────────────────────
def get_dynamic_factors(lat: float = BLR_LAT, lon: float = BLR_LON,
                        owm_api_key: str = None,
                        tomtom_api_key: str = None,
                        hour: int = None,
                        verbose: bool = True) -> Dict:
    """
    Fetch all dynamic safety factors for a routing query.

    Call this ONCE per routing session (not per edge).
    Returns a flat dict that the router applies to all edges.

    Args:
        lat, lon         : Query coordinates (used for weather + traffic fetch)
        owm_api_key      : OpenWeatherMap API key (optional, falls back gracefully)
        tomtom_api_key   : TomTom Traffic Flow API key (optional, falls back to
                           time-of-day model if not provided)
        hour             : Override hour for testing (None = auto from system time)
        verbose          : Print factors to console

    Returns combined dict with all dynamic factors.
    """
    # 1. Time period (auto-detected)
    time_info = get_time_period(hour)

    # 2. Traffic: TomTom live (preferred) -> time-of-day fallback
    tomtom_result = fetch_traffic_tomtom(lat, lon, api_key=tomtom_api_key)

    if tomtom_result is not None:
        # Live TomTom data
        traffic_mult  = tomtom_result["traffic_mult"]
        traffic_label = tomtom_result["traffic_label"]
        traffic_source = "live_tomtom"
    else:
        # Fallback: time-of-day model
        traffic_info  = get_traffic_multiplier(time_info["hour"])
        traffic_mult  = traffic_info["traffic_mult"]
        traffic_label = traffic_info["traffic_label"]
        traffic_source = "time_of_day"

    # 3. Live weather
    weather_info = fetch_weather_risk(lat, lon, owm_api_key)

    result = {
        # Time
        "time_period":    time_info["time_period"],
        "r_light_mult":   time_info["r_light_mult"],
        "hour":           time_info["hour"],
        # Traffic (live TomTom or time-of-day fallback)
        "traffic_mult":   traffic_mult,
        "traffic_label":  traffic_label,
        "traffic_source": traffic_source,
        # Raw TomTom data (for paper logging)
        "tomtom_speed":     tomtom_result.get("current_speed")   if tomtom_result else None,
        "tomtom_freeflow":  tomtom_result.get("free_flow_speed") if tomtom_result else None,
        "tomtom_confidence":tomtom_result.get("confidence")      if tomtom_result else None,
        # Weather
        "r_weather":      weather_info["r_weather"],
        "weather_desc":   weather_info["weather_desc"],
        "weather_id":     weather_info["weather_id"],
        "weather_source": weather_info["source"],
    }

    if verbose:
        print(f"  [DynamicFactors] Time: {time_info['hour']:02d}:xx IST"
              f" -> {time_info['time_period'].upper()}"
              f" (r_light x{time_info['r_light_mult']})")
        if tomtom_result:
            print(f"  [DynamicFactors] Traffic [TomTom LIVE]: "
                  f"{traffic_label} (x{traffic_mult}) | "
                  f"{tomtom_result.get('current_speed')} km/h vs "
                  f"{tomtom_result.get('free_flow_speed')} km/h free flow")
        else:
            print(f"  [DynamicFactors] Traffic [time-of-day]: "
                  f"{traffic_label} (x{traffic_mult})")
        print(f"  [DynamicFactors] Weather: {weather_info['weather_desc']}"
              f" -> r_weather={weather_info['r_weather']}"
              f" [{weather_info['source']}]")

    return result


# ── TEST ──────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    print("Dynamic Safety Factors -- CRISP v1.0")
    print("=" * 55)

    # Test all 24 hours
    print("\nTime period classification (all 24 hours):")
    for h in range(24):
        t = get_time_period(h)
        tr = get_traffic_multiplier(h)
        print(f"  {h:02d}:00 -> {t['time_period']:8s}"
              f" (light x{t['r_light_mult']}) | "
              f"traffic {tr['traffic_label']} (x{tr['traffic_mult']})")

    print("\nCurrent conditions:")
    factors = get_dynamic_factors(owm_api_key=os.environ.get("OWM_API_KEY"))
    print(f"\n  Summary: {factors}")

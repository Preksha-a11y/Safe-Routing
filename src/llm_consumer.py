"""
llm_consumer.py -- Ollama LLM Crime Intelligence Extractor (Day 14)

Reads crime news events from data/crime_events_stream.json
Uses tinyllama via Ollama to extract:
  - Specific Bengaluru location (neighbourhood level)
  - Structured crime type
  - Severity (high/medium/low)
  - Lat/lon coordinates (looked up from location)

Pipeline:
  crime_events_stream.json
    --> LLM Extraction (tinyllama via Ollama)
    --> Regex Guardrail (validate output)
    --> Fallback (enhanced rule-based if LLM fails)
    --> crime_events_extracted.json
    --> Risk Score Overlay (data/risk_overlay.json)

The risk overlay is a lightweight {node_id: delta} dict that the
router adds to base risk scores for near-real-time updates.
"""

import sys
import os
import json
import re
import time
import math
import urllib.request
import urllib.error
from dataclasses import dataclass, asdict
from typing import Optional, List, Dict, Tuple
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(__file__))
from live_pipeline import CrimeNewsEvent

# Load .env so OLLAMA_URL / OLLAMA_MODEL / API keys are available
try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(os.path.dirname(__file__), "..", ".env"))
except ImportError:
    pass  # dotenv not installed — rely on system env vars


# ── OLLAMA CONFIG ─────────────────────────────────────────────────────────────
# Reads from env vars so docker-compose.yml just sets OLLAMA_URL / OLLAMA_MODEL
# Local default: localhost:11434  |  Docker: http://ollama:11434
OLLAMA_URL   = os.getenv("OLLAMA_URL", "http://localhost:11434") + "/api/generate"
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "mistral:7b-instruct-q4_0")  # default to Mistral
OLLAMA_TIMEOUT = 60   # seconds -- large models (8-9B) need 30-60s to load into VRAM
OLLAMA_WARMUP_TIMEOUT = 120  # extra long for first load

# ── BENGALURU LOCATION MAP (Loaded from shared 55-entry gazetteer) ────────────
GAZETTEER_PATH = os.path.join(os.path.dirname(__file__), "..", "data", "bengaluru_gazetteer.json")

def _load_gazetteer() -> Dict[str, Tuple[float, float]]:
    loc_map: Dict[str, Tuple[float, float]] = {}
    if os.path.exists(GAZETTEER_PATH):
        try:
            with open(GAZETTEER_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
            locs = data.get("locations", {})
            for name, coords in locs.items():
                loc_map[name.lower().strip()] = (float(coords[0]), float(coords[1]))
            # Also resolve aliases directly into coordinate map
            for alias, canonical in data.get("aliases", {}).items():
                if canonical in locs:
                    c_coords = locs[canonical]
                    loc_map[alias.lower().strip()] = (float(c_coords[0]), float(c_coords[1]))
            return loc_map
        except Exception:
            pass
    # Fallback to in-memory mapping if JSON is missing
    return {
        "bengaluru": (12.9716, 77.5946), "majestic": (12.9773, 77.5713),
        "ksr": (12.9773, 77.5713), "kempegowda": (12.9773, 77.5713),
        "chickpet": (12.9717, 77.5767), "gandhi nagar": (12.9752, 77.5706),
        "kalasipalyam": (12.9690, 77.5737), "avenue road": (12.9700, 77.5750),
        "cotton pet": (12.9690, 77.5700), "upparpet": (12.9693, 77.5741),
        "kr market": (12.9634, 77.5763), "malleswaram": (13.0031, 77.5696),
        "rajajinagar": (12.9929, 77.5553), "sadashivanagar": (13.0056, 77.5726),
        "dollars colony": (13.0167, 77.5791), "yeshwanthpur": (13.0215, 77.5511),
        "vijayanagar": (12.9739, 77.5361), "nagarbhavi": (12.9563, 77.5158),
        "hebbal": (13.0356, 77.5970), "palace road": (12.9990, 77.5858),
        "jayamahal": (12.9996, 77.5955), "infantry road": (12.9840, 77.5940),
        "cunningham road": (12.9912, 77.5961), "shivajinagar": (12.9850, 77.6010),
        "russell market": (12.9844, 77.5998), "benson town": (12.9921, 77.6038),
        "cox town": (12.9883, 77.6052), "richards town": (12.9894, 77.6132),
        "frazer town": (12.9818, 77.6117), "commercial street": (12.9825, 77.6082),
        "mg road": (12.9756, 77.6085), "brigade road": (12.9716, 77.6073),
        "residency road": (12.9724, 77.6009), "cubbon park": (12.9763, 77.5929),
        "cubbon": (12.9763, 77.5929), "ulsoor": (12.9791, 77.6211),
        "halasuru": (12.9791, 77.6211), "indiranagar": (12.9719, 77.6412),
        "domlur": (12.9607, 77.6408), "cv raman nagar": (12.9854, 77.6652),
        "hal": (12.9630, 77.6521), "kr puram": (13.0036, 77.6943),
        "chamrajpet": (12.9588, 77.5660), "basavanagudi": (12.9431, 77.5756),
        "hanumanthnagar": (12.9456, 77.5697), "jayanagar": (12.9252, 77.5938),
        "banashankari": (12.9254, 77.5468), "jp nagar": (12.9063, 77.5857),
        "bannerghatta": (12.8906, 77.5945), "gottigere": (12.8763, 77.5972),
        "hulimavu": (12.8914, 77.5936), "koramangala": (12.9352, 77.6245),
        "btm layout": (12.9166, 77.6101), "btm": (12.9166, 77.6101),
        "hsr layout": (12.9116, 77.6389), "hsr": (12.9116, 77.6389),
        "bommanahalli": (12.8958, 77.6247), "hongasandra": (12.8965, 77.6145),
        "bellandur": (12.9279, 77.6731), "marathahalli": (12.9591, 77.6970),
        "bangalore": (12.9716, 77.5946),
    }

LOCATION_MAP = _load_gazetteer()

# Crime type normalisation
CRIME_TYPE_MAP = {
    "murder": "homicide", "killed": "homicide", "stabbing": "homicide",
    "stabbed": "homicide", "dead": "homicide", "death": "homicide",
    "rape": "sexual_assault", "sexual assault": "sexual_assault",
    "molestation": "sexual_assault",
    "robbery": "robbery", "dacoity": "robbery", "looted": "robbery",
    "theft": "theft", "stolen": "theft", "chain snatching": "theft",
    "pickpocket": "theft", "burglary": "theft",
    "assault": "assault", "beaten": "assault", "attack": "assault",
    "kidnapping": "kidnapping", "kidnap": "kidnapping", "abducted": "kidnapping",
    "fraud": "fraud", "cheated": "fraud", "scam": "fraud",
    "arrested": "general_crime", "fir": "general_crime", "police": "general_crime",
}

# Severity by crime type (Cambridge CSI-aligned grounded in IPC/BNS max sentencing)
SEVERITY_MAP = {
    "homicide": 10,
    "murder": 10,
    "sexual_assault": 9,
    "kidnapping": 8,
    "robbery": 7,
    "burglary": 6,
    "assault": 5,
    "harassment": 4,
    "theft": 3,
    "drugs": 3,
    "fraud": 2,
    "accident": 2,
    "general_crime": 2,
    "other": 1,
}


# ── LLM EXTRACTION ────────────────────────────────────────────────────────────
# Cities outside Bengaluru -- if these appear in title, location must be null
NEGATIVE_CITIES = [
    "delhi", "mumbai", "chennai", "kolkata", "hyderabad", "pune",
    "bihar", "kerala", "rajasthan", "gujarat", "madhya pradesh",
    "uttar pradesh", "west bengal", "odisha", "assam", "jharkhand",
    "manipur", "nagaland", "goa", "himachal", "uttarakhand",
    "muzaffarpur", "patna", "lucknow", "agra", "jaipur", "ahmedabad",
    "surat", "faridabad", "noida", "gurgaon", "kanpur", "varanasi",
    "bhopal", "indore", "nagpur", "visakhapatnam", "coimbatore",
    "kanakagiri", "ballari",
]


def is_bengaluru_article(title: str, description: str) -> bool:
    """Returns False if article is clearly about a non-Bengaluru location."""
    text = (title + " " + description).lower()
    # Must mention Bengaluru/Karnataka to be in scope
    blr_keywords = ["bengaluru", "bangalore", "karnataka", "ksp",
                    "koramangala", "indiranagar", "majestic", "whitefield",
                    "yelahanka", "hebbal", "btm", "hsr", "jayanagar"]
    has_blr = any(kw in text for kw in blr_keywords)
    # Reject if explicitly about another major city
    has_other = any(city in text for city in NEGATIVE_CITIES)
    # If has Bengaluru keyword → always in scope
    # If has other city but no Bengaluru → out of scope
    if has_blr:
        return True
    if has_other and not has_blr:
        return False
    return True  # ambiguous → keep


def build_prompt(title: str, description: str) -> str:
    """Build a tightly-constrained prompt. Explicitly forbids guessing."""
    locations = ", ".join(list(LOCATION_MAP.keys())[:20])
    crime_types = "homicide, robbery, theft, assault, sexual_assault, kidnapping, fraud, general_crime"

    prompt = f"""You are extracting structured data from a crime news headline.
Reply ONLY with a JSON object. No explanation. No extra text.

Headline: "{title[:200]}"

Strict rules:
- location: ONLY if the exact area name is stated in the headline above.
  Choose from: {locations}
  If the location is NOT explicitly mentioned, set to null. DO NOT GUESS.
- crime_type: one of: {crime_types}
- severity: integer from 1 to 10 based on Crime Severity Index (CSI) (e.g., homicide=10, sexual_assault=9, kidnapping=8, robbery=7, assault=6, theft=4, fraud/general_crime=2)

Example (location mentioned): {{"location": "koramangala", "crime_type": "robbery", "severity": 7}}
Example (location unclear):   {{"location": null, "crime_type": "homicide", "severity": 10}}

JSON:"""
    return prompt


def parse_llm_response(response: str) -> Optional[Dict]:
    """Extract JSON from LLM output with regex guardrail.
    Handles reasoning model output (deepseek-r1) that wraps answers in
    <think>...</think> blocks before the actual JSON."""
    if not response:
        return None

    # Strip <think>...</think> blocks (deepseek-r1, qwen-thinking, etc.)
    if "</think>" in response:
        response = response.split("</think>")[-1].strip()

    # Try to find JSON block in response
    patterns = [
        r'\{[^{}]+\}',           # simple JSON object
        r'\{.*?\}',              # any JSON-like block
    ]
    for pattern in patterns:
        match = re.search(pattern, response, re.DOTALL)
        if match:
            try:
                data = json.loads(match.group())
                # Validate required fields
                if "location" in data or "crime_type" in data:
                    return data
            except json.JSONDecodeError:
                continue
    return None


def guardrail(extracted: Dict, raw_text: str = "") -> Dict:
    """Validate and normalise LLM output. Enforces schema constraints.
    Also checks location against raw_text to prevent hallucination."""
    valid_types = {"homicide", "robbery", "theft", "assault",
                   "sexual_assault", "kidnapping", "fraud", "general_crime"}

    # Normalise location — Mistral sometimes returns a list, take first element
    loc_raw = extracted.get("location") or ""
    if isinstance(loc_raw, list):
        loc_raw = loc_raw[0] if loc_raw else ""
    loc = str(loc_raw).lower().strip()
    if loc not in LOCATION_MAP and loc:
        # Fuzzy match -- find closest
        for key in LOCATION_MAP:
            if key in loc or loc in key:
                loc = key
                break
        else:
            loc = None

    # HALLUCINATION GUARD: only accept location if it appears in the article text
    if loc and raw_text:
        text_lower = raw_text.lower()
        if loc not in text_lower:
            # Check partial match (e.g. "cubbon" for "cubbon park")
            loc_parts = loc.split()
            if not any(part in text_lower for part in loc_parts if len(part) > 4):
                loc = None  # LLM hallucinated this location

    extracted["location"] = loc if loc in LOCATION_MAP else None

    # Normalise crime_type
    ct = (extracted.get("crime_type") or "").lower().strip()
    if ct not in valid_types:
        for kw, mapped in CRIME_TYPE_MAP.items():
            if kw in ct:
                ct = mapped
                break
        else:
            ct = "general_crime"
    extracted["crime_type"] = ct

    # Normalise severity (1-10 integer based on CSI)
    sev = extracted.get("severity")
    try:
        sev_int = int(float(sev))
        if 1 <= sev_int <= 10:
            extracted["severity"] = sev_int
        else:
            extracted["severity"] = SEVERITY_MAP.get(extracted["crime_type"], 2)
    except (TypeError, ValueError):
        if isinstance(sev, str):
            s = sev.lower().strip()
            if s == "high":
                extracted["severity"] = 9
            elif s == "medium":
                extracted["severity"] = 6
            elif s == "low":
                extracted["severity"] = 3
            else:
                extracted["severity"] = SEVERITY_MAP.get(extracted["crime_type"], 2)
        else:
            extracted["severity"] = SEVERITY_MAP.get(extracted["crime_type"], 2)

    # Add coordinates
    if extracted["location"]:
        coords = LOCATION_MAP[extracted["location"]]
        extracted["lat"] = coords[0]
        extracted["lon"] = coords[1]
    else:
        extracted["lat"] = None
        extracted["lon"] = None

    return extracted



def warmup_ollama() -> bool:
    """Load model into VRAM before processing. Uses extended timeout (120s).
    Accepts any HTTP 200 response -- works for reasoning models (deepseek-r1)
    that generate <think> tags before actual output."""
    payload = json.dumps({
        "model":   OLLAMA_MODEL,
        "prompt":  "Reply with: ready",
        "stream":  False,
        "options": {"num_predict": 50, "temperature": 0.0}
    }).encode("utf-8")
    try:
        req = urllib.request.Request(
            OLLAMA_URL, data=payload,
            headers={
                "Content-Type": "application/json",
                "ngrok-skip-browser-warning": "skip",
                "User-Agent": "curl/7.0",
            }, method="POST"
        )
        print(f"  Warming up {OLLAMA_MODEL} (may take up to 2 min for large models)...",
              flush=True)
        with urllib.request.urlopen(req, timeout=OLLAMA_WARMUP_TIMEOUT) as resp:
            result = json.loads(resp.read())
            # Accept any HTTP 200 -- even empty response means model is loaded
            # deepseek-r1 may return only <think> tags with short num_predict
            return result.get("response") is not None
    except Exception as e:
        print(f"  Warmup failed: {e}")
        return False


def call_ollama(prompt: str) -> Optional[str]:

    """Call Ollama API. Returns raw text response or None on failure."""
    payload = json.dumps({
        "model":  OLLAMA_MODEL,
        "prompt": prompt,
        "stream": False,
        "options": {
            "temperature":  0.0,
            "num_predict":  400,   # 400 tokens: enough for deepseek-r1 <think> + JSON
            "stop":         ["\n\n\nHeadline:", "\n\nHeadline:", "Extract crime info"],
        }
    }).encode("utf-8")

    try:
        req = urllib.request.Request(
            OLLAMA_URL,
            data=payload,
            headers={
                "Content-Type": "application/json",
                "ngrok-skip-browser-warning": "skip",
                "User-Agent": "curl/7.0",
            },
            method="POST"
        )
        with urllib.request.urlopen(req, timeout=OLLAMA_TIMEOUT) as resp:
            result = json.loads(resp.read())
            return result.get("response", "").strip()
    except Exception as e:
        return None


# ── ENHANCED RULE-BASED FALLBACK ──────────────────────────────────────────────
def rule_based_extract(title: str, description: str) -> Dict:
    """Enhanced rule-based extraction when LLM fails or is unavailable."""
    text = (title + " " + description).lower()

    # Location: scan for all known area names, pick longest match
    found_loc = None
    found_len = 0
    for area in LOCATION_MAP:
        if area in text and len(area) > found_len:
            found_loc = area
            found_len = len(area)

    # Crime type: ordered by specificity (most specific first)
    found_type = "general_crime"
    for kw in ["murder", "killed", "stabbing", "rape", "sexual assault",
                "kidnap", "robbery", "dacoity", "chain snatch",
                "theft", "stolen", "burglary", "assault", "beaten",
                "fraud", "cheated", "arrested", "fir"]:
        if kw in text:
            found_type = CRIME_TYPE_MAP.get(kw, "general_crime")
            break

    coords = LOCATION_MAP.get(found_loc, (None, None))
    return {
        "location":   found_loc,
        "crime_type": found_type,
        "severity":   SEVERITY_MAP.get(found_type, 2),
        "lat":        coords[0],
        "lon":        coords[1],
        "method":     "rule_based",
    }


# ── RISK OVERLAY UPDATE ───────────────────────────────────────────────────────
def build_risk_overlay(extracted_events: List[Dict],
                        decay_lambda: float = 0.01) -> Dict:
    """Build a risk score overlay from extracted crime events.

    Uses exponential decay: risk_delta = severity_weight * exp(-lambda * days_ago)
    where severity_weight is scaled to [0.1, 1.0] from 1-10 CSI severity.
    Keyed by location name → risk delta (to be added to base risk score).

    The router merges this overlay at query time for near-real-time updates.
    """
    overlay = {}
    now = datetime.now(timezone.utc)

    for ev in extracted_events:
        loc = ev.get("location")
        lat = ev.get("lat")
        lon = ev.get("lon")
        sev = ev.get("severity", 2)
        pub = ev.get("published_at", "")

        if not loc or not lat:
            continue

        # Compute days ago from published_at
        try:
            # Parse various date formats
            pub_clean = pub[:25].replace("GMT", "+0000")
            # Try common formats
            for fmt in ["%a, %d %b %Y %H:%M:%S %z",
                        "%Y-%m-%dT%H:%M:%S%z",
                        "%Y%m%dT%H%M%SZ"]:
                try:
                    pub_dt = datetime.strptime(pub_clean, fmt)
                    break
                except ValueError:
                    continue
            else:
                pub_dt = now
            days_ago = max(0, (now - pub_dt).total_seconds() / 86400)
        except Exception:
            days_ago = 0

        # Compute weight from CSI severity (1-10 scale normalized to [0.1, 1.0])
        try:
            sev_val = float(sev)
            weight = max(0.1, min(1.0, sev_val / 10.0))
        except (TypeError, ValueError):
            SEVERITY_WEIGHTS = {"high": 1.0, "medium": 0.6, "low": 0.3}
            weight = SEVERITY_WEIGHTS.get(str(sev).lower(), 0.2)

        delta  = weight * math.exp(-decay_lambda * days_ago)

        if loc not in overlay:
            overlay[loc] = {
                "lat": lat, "lon": lon,
                "risk_delta": 0.0, "event_count": 0,
                "latest_crime": ev.get("crime_type", "unknown")
            }
        overlay[loc]["risk_delta"]   += delta
        overlay[loc]["event_count"]  += 1

    # Normalise to [0, 1]
    if overlay:
        max_delta = max(v["risk_delta"] for v in overlay.values())
        if max_delta > 0:
            for loc in overlay:
                overlay[loc]["risk_delta_norm"] = round(
                    overlay[loc]["risk_delta"] / max_delta, 4
                )
            for loc in overlay:
                overlay[loc]["risk_delta"] = round(overlay[loc]["risk_delta"], 4)

    return overlay


# ── MAIN CONSUMER ─────────────────────────────────────────────────────────────
def run_llm_consumer(input_path:  str = "data/crime_events_stream.json",
                      output_path: str = "data/crime_events_extracted.json",
                      overlay_path: str = "data/risk_overlay.json",
                      max_events:  int = 74,
                      use_llm:     bool = True) -> List[Dict]:
    """Process crime events with LLM + guardrail + fallback."""

    print(f"Loading events from {input_path}...")
    with open(input_path, encoding="utf-8") as f:
        raw_events = json.load(f)
    print(f"Loaded {len(raw_events)} events")

    # Warm up Ollama -- loads model into VRAM (large models take 30-120s)
    if use_llm:
        llm_available = warmup_ollama()
    else:
        llm_available = False
    print(f"Ollama ({OLLAMA_MODEL}): {'available' if llm_available else 'unavailable'}")


    results = []
    llm_count = 0
    rule_count = 0
    success_loc = 0

    print(f"\nProcessing {min(len(raw_events), max_events)} events...")
    print(f"{'='*60}")

    for i, ev_dict in enumerate(raw_events[:max_events]):
        title = ev_dict.get("title", "")
        desc  = ev_dict.get("description", "")
        source = ev_dict.get("source", "?")

        extracted = None

        # NEGATIVE FILTER: skip LLM if article is clearly not about Bengaluru
        blr_article = is_bengaluru_article(title, desc)

        # Try LLM first (only for Bengaluru-scope articles)
        if llm_available and blr_article:
            prompt   = build_prompt(title, desc)
            response = call_ollama(prompt)
            if response:
                parsed = parse_llm_response(response)
                if parsed:
                    extracted = guardrail(parsed, raw_text=ev_dict.get("raw_text",""))
                    extracted["method"] = "llm"
                    llm_count += 1

        # Fallback to rule-based
        if not extracted:
            extracted = rule_based_extract(title, desc)
            rule_count += 1

        # Merge into event dict
        ev_dict.update({
            "location":   extracted.get("location"),
            "crime_type": extracted.get("crime_type"),
            "severity":   extracted.get("severity"),
            "lat":        extracted.get("lat"),
            "lon":        extracted.get("lon"),
            "extract_method": extracted.get("method", "rule_based"),
            "processed":  True,
        })

        if extracted.get("location"):
            success_loc += 1

        # Progress every 10 events
        if (i + 1) % 10 == 0 or i == 0:
            loc_str = extracted.get("location", "null")
            ct_str  = extracted.get("crime_type", "?")
            method  = extracted.get("method", "rule")[:3].upper()
            print(f"  [{i+1:3d}] [{method}] {title[:55]}...")
            print(f"         -> loc={loc_str} | type={ct_str} | "
                  f"sev={extracted.get('severity','?')}")

        results.append(ev_dict)

    print(f"\n{'='*60}")
    print(f"EXTRACTION SUMMARY")
    print(f"{'='*60}")
    print(f"  Total processed:    {len(results)}")
    print(f"  LLM extractions:    {llm_count} ({llm_count/max(len(results),1)*100:.0f}%)")
    print(f"  Rule extractions:   {rule_count} ({rule_count/max(len(results),1)*100:.0f}%)")
    print(f"  Location found:     {success_loc}/{len(results)} "
          f"({success_loc/max(len(results),1)*100:.0f}%)")

    # Crime type breakdown
    ct_counts: Dict[str, int] = {}
    for ev in results:
        ct = ev.get("crime_type", "unknown")
        ct_counts[ct] = ct_counts.get(ct, 0) + 1
    print(f"\n  Crime type breakdown:")
    for ct, cnt in sorted(ct_counts.items(), key=lambda x: -x[1]):
        print(f"    {ct:<22s}: {cnt}")

    # Location breakdown
    loc_counts: Dict[str, int] = {}
    for ev in results:
        loc = ev.get("location")
        if loc:
            loc_counts[loc] = loc_counts.get(loc, 0) + 1
    if loc_counts:
        print(f"\n  Geocoded locations (top 10):")
        for loc, cnt in sorted(loc_counts.items(), key=lambda x: -x[1])[:10]:
            coords = LOCATION_MAP.get(loc, (0, 0))
            in_zone = "STUDY ZONE" if coords[0] < 12.985 and coords[0] > 12.905 else "wider BLR"
            print(f"    {loc:<22s}: {cnt} events [{in_zone}]")

    # Save extracted events
    os.makedirs("data", exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2, ensure_ascii=False)
    print(f"\n  Saved to {output_path}")

    # Build and save risk overlay
    overlay = build_risk_overlay(results)
    with open(overlay_path, "w") as f:
        json.dump(overlay, f, indent=2)
    print(f"  Risk overlay saved to {overlay_path} ({len(overlay)} hotspots)")

    # Show top risk hotspots
    if overlay:
        print(f"\n  TOP RISK HOTSPOTS (from today's news):")
        sorted_hs = sorted(overlay.items(),
                           key=lambda x: x[1]["risk_delta"], reverse=True)
        print(f"  {'Location':<22} {'Events':<8} {'Risk Delta':<12} {'Top Crime'}")
        print(f"  {'-'*22} {'-'*8} {'-'*12} {'-'*20}")
        for loc, data in sorted_hs[:8]:
            print(f"  {loc:<22} {data['event_count']:<8} "
                  f"{data['risk_delta']:<12.3f} {data['latest_crime']}")

    return results


if __name__ == "__main__":
    print("Day 14: Ollama LLM Crime Intelligence Extraction")
    print("CRISP v1.0")
    print(f"Model: {OLLAMA_MODEL} via Ollama")

    t0 = time.time()
    results = run_llm_consumer(
        input_path   = "data/crime_events_stream.json",
        output_path  = "data/crime_events_extracted.json",
        overlay_path = "data/risk_overlay.json",
        max_events   = 74,
        use_llm      = True,
    )
    elapsed = time.time() - t0

    print(f"\n{'='*60}")
    print(f"Day 14 complete in {elapsed:.1f}s")
    print(f"Risk overlay ready for near-real-time routing updates.")
    print(f"Week 2 pipeline fully operational.")
    print(f"{'='*60}")

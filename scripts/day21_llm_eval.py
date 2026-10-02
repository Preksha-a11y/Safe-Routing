"""
day21_llm_eval.py — Day 21: LLM Accuracy Evaluation
CRISP v1.0

Evaluates the Ollama LLM (mistral / tinyllama) on crime intelligence extraction:
  - Location extraction: Does the LLM correctly name the Bengaluru neighbourhood?
  - Crime type: Is the crime category correctly classified?
  - Severity: Is the severity level (high/medium/low) correct?

Ground truth: Regex + keyword pipeline on the raw article text.
LLM output:   Ollama extraction via llm_consumer.py functions.

Outputs:
  data/day21_llm_accuracy.json   — full results per article
  data/day21_llm_summary.json    — Precision / Recall / F1 summary

Usage:
  # If friend's GPU is running Ollama on the same network:
  set OLLAMA_URL=http://192.168.1.X:11434   (friend's IP)
  set OLLAMA_MODEL=mistral                   (or tinyllama)
  python scripts/day21_llm_eval.py

  # Local Ollama:
  python scripts/day21_llm_eval.py

  # Limit to N articles (for quick test):
  python scripts/day21_llm_eval.py --n 20
"""

import os, sys, json, re, time, argparse, math
from datetime import datetime

sys.path.insert(0, "src")

OLLAMA_URL   = os.getenv("OLLAMA_URL",   "http://localhost:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "mistral:7b-instruct-v0.3-q4_K_M")

print("=" * 65)
print("Day 21: LLM Accuracy Evaluation — CRISP v1.0")
print(f"  Model  : {OLLAMA_MODEL}")
print(f"  Server : {OLLAMA_URL}")
print("=" * 65)

# ── KNOWN BENGALURU LOCATIONS (ground truth vocabulary) ────────────────────────
# Include common spellings and aliases
BENGALURU_AREAS = [
    "majestic", "chickpet", "shivajinagar", "indiranagar", "koramangala",
    "whitefield", "electronic city", "jayanagar", "banashankari", "hebbal",
    "yelahanka", "rajajinagar", "malleswaram", "basavanagudi", "jp nagar",
    "btm layout", "hsr layout", "marathahalli", "kr market", "russell market",
    "frazer town", "richards town", "cox town", "benson town", "ulsoor",
    "halasuru", "domlur", "varthur", "kr puram", "yeshwanthpur", "peenya",
    "nagarbhavi", "vijayanagar", "kengeri", "bommanahalli", "begur",
    "sarjapur", "bellandur", "kadugodi", "cv raman nagar", "hal",
    "sadashivanagar", "dollars colony", "rpc layout", "cunningham road",
    "residency road", "mg road", "brigade road", "commercial street",
    "infantry road", "palace road", "jayamahal", "pottery road",
    "cotton pet", "avenue road", "gandhi nagar", "kalasipalyam",
    "upparpet", "chamrajpet", "basavangudi", "hanumanthnagar", "jayanagar",
    "bannerghatta", "gottigere", "hongasandra", "hulimavu",
]

CRIME_TYPES = {
    "theft":      ["theft", "stolen", "steal", "pickpocket", "robbery", "snatch"],
    "assault":    ["assault", "attack", "beat", "hit", "thrash", "violence"],
    "murder":     ["murder", "kill", "death", "homicide", "dead body"],
    "fraud":      ["fraud", "cheat", "scam", "fake", "forgery", "cyber"],
    "drugs":      ["drugs", "narcotics", "ganja", "cocaine", "mdma"],
    "harassment": ["harass", "stalk", "molest", "abuse", "eve teas"],
    "burglary":   ["burglary", "break-in", "break in", "house", "shop broken"],
    "accident":   ["accident", "crash", "collision", "hit and run"],
    "other":      [],
}

SEVERITY_MAP = {
    "high":   ["murder", "kill", "rape", "bomb", "explosion", "riot", "armed"],
    "medium": ["assault", "robbery", "drugs", "burglary", "fraud"],
    "low":    ["theft", "harassment", "accident", "missing"],
}


# ── GROUND TRUTH EXTRACTION (regex-based, on raw article text) ────────────────
# Extra aliases / common spellings not in the main list
AREA_ALIASES = {
    "bangalore": "bengaluru", "bengaluru": "bengaluru",
    "bengalooru": "bengaluru", "blr": "bengaluru",
    "shivaji nagar": "shivajinagar", "cubbon": "cubbon park",
    "k.r. market": "kr market", "kr market": "kr market",
    "s.g. palya": "koramangala", "hsr": "hsr layout",
    "btm": "btm layout", "jp nagar": "jp nagar",
    "j.p. nagar": "jp nagar", "rr nagar": "rajajinagar",
    "malleshwaram": "malleswaram", "basavangudi": "basavanagudi",
}

def extract_gt_location(text: str) -> str | None:
    text_l = text.lower()
    # Check aliases first
    for alias, canonical in AREA_ALIASES.items():
        if alias in text_l:
            return canonical
    # Check main area list
    for area in BENGALURU_AREAS:
        if area in text_l:
            return area
    # Fallback: look for 'bengaluru' or 'bangalore' alone = city-level match
    if "bengaluru" in text_l or "bangalore" in text_l:
        return "bengaluru"
    return None

def extract_gt_crime(text: str) -> str:
    text_l = text.lower()
    for crime, keywords in CRIME_TYPES.items():
        if any(kw in text_l for kw in keywords):
            return crime
    return "other"

def extract_gt_severity(text: str) -> str:
    text_l = text.lower()
    for sev, keywords in SEVERITY_MAP.items():
        if any(kw in text_l for kw in keywords):
            return sev
    return "low"

def extract_gt_time(text: str) -> str | None:
    """Extract time mention from text (morning/afternoon/evening/night/date)."""
    text_l = text.lower()
    for tod in ["midnight", "night", "evening", "afternoon", "morning", "dawn"]:
        if tod in text_l:
            return tod
    # Try to find date
    date_m = re.search(r'\b(\d{1,2})\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\w*', text_l)
    if date_m:
        return date_m.group(0)
    return None


# ── LLM EXTRACTION ────────────────────────────────────────────────────────────
def check_ollama() -> bool:
    import urllib.request, urllib.error
    try:
        r = urllib.request.urlopen(OLLAMA_URL.replace("/api/generate", "") + "/api/tags",
                                   timeout=5)
        data = json.loads(r.read())
        models = [m["name"] for m in data.get("models", [])]
        print(f"  Ollama online | Available models: {models}")
        if not any(OLLAMA_MODEL.split(":")[0] in m for m in models):
            print(f"\n  ⚠ Model '{OLLAMA_MODEL}' not found.")
            print(f"  Run: ollama pull {OLLAMA_MODEL}")
            return False
        return True
    except Exception as e:
        print(f"\n  ✗ Ollama not reachable at {OLLAMA_URL}")
        print(f"  Error: {e}")
        print(f"\n  Is Ollama running? Start with: ollama serve")
        print(f"  Then pull model: ollama pull {OLLAMA_MODEL}")
        return False

def llm_extract(text: str, timeout: int = 120) -> dict:
    import urllib.request, urllib.error

    # Short prompt = fast prefill = fast response (~5s vs 25s)
    snippet = text[:250].replace("\n", " ").strip()
    prompt = (
        f'News: {snippet}\n\n'
        f'Extract JSON with keys: location (Bengaluru area or null), '
        f'crime_type (theft/assault/murder/fraud/drugs/harassment/burglary/accident/other), '
        f'severity (integer 1-10 based on Crime Severity Index), time_of_incident (or null).\n'
        f'Respond with JSON only:'
    )

    payload = json.dumps({
        "model":  OLLAMA_MODEL,
        "prompt": prompt,
        "stream": False,
        "options": {"temperature": 0.0, "num_predict": 200}
    }).encode()

    url = OLLAMA_URL
    if not url.endswith("/api/generate"):
        url = url.rstrip("/") + "/api/generate"

    try:
        req = urllib.request.Request(
            url, data=payload, method="POST",
            headers={"Content-Type": "application/json"}
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read()
            raw = json.loads(body)["response"].strip()

        # Strategy 1: find clean JSON block
        m = re.search(r'\{[^{}]*\}', raw, re.DOTALL)
        if m:
            try:
                return json.loads(m.group(0))
            except json.JSONDecodeError:
                pass

        # Strategy 2: greedy match (handles nested)
        m2 = re.search(r'\{.*\}', raw, re.DOTALL)
        if m2:
            try:
                return json.loads(m2.group(0))
            except json.JSONDecodeError:
                pass

        # Strategy 3: extract fields manually from text
        result = {}
        loc_m = re.search(r'"location"\s*:\s*"([^"]+)"', raw)
        cri_m = re.search(r'"crime_type"\s*:\s*"([^"]+)"', raw)
        sev_m = re.search(r'"severity"\s*:\s*"?(\d+)"?|"severity"\s*:\s*"([^"]+)"', raw)
        tim_m = re.search(r'"time_of_incident"\s*:\s*"([^"]+)"', raw)
        if loc_m: result["location"]         = loc_m.group(1)
        if cri_m: result["crime_type"]       = cri_m.group(1)
        if sev_m: result["severity"]         = sev_m.group(1) or sev_m.group(2)
        if tim_m: result["time_of_incident"] = tim_m.group(1)
        if result:
            return result

        return {"error": "no_json", "raw": raw[:200]}

    except urllib.error.URLError as e:
        return {"error": f"network: {e}"}
    except Exception as e:
        return {"error": str(type(e).__name__) + ": " + str(e)[:100]}


# ── EVALUATION ────────────────────────────────────────────────────────────────
def normalise_location(loc: str | None) -> str | None:
    if not loc:
        return None
    loc_l = loc.lower().strip()
    for area in BENGALURU_AREAS:
        if area in loc_l or loc_l in area:
            return area
    return loc_l

def location_match(llm_loc, gt_loc) -> bool:
    if not llm_loc or not gt_loc:
        return False
    ll = normalise_location(llm_loc)
    gl = normalise_location(gt_loc)
    if not ll or not gl:
        return False
    return ll == gl or ll in gl or gl in ll

def crime_match(llm_crime, gt_crime) -> bool:
    if not llm_crime or not gt_crime:
        return False
    return llm_crime.lower().strip() == gt_crime.lower().strip()

def severity_match(llm_sev, gt_sev) -> bool:
    if not llm_sev or not gt_sev:
        return False
    try:
        s_val = int(float(llm_sev))
        if s_val >= 8: llm_tier = "high"
        elif s_val >= 5: llm_tier = "medium"
        else: llm_tier = "low"
    except (TypeError, ValueError):
        llm_tier = str(llm_sev).lower().strip()
    return llm_tier == str(gt_sev).lower().strip() or str(llm_sev).strip() == str(gt_sev).strip()


# ── MAIN ──────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--n", type=int, default=100,
                        help="Number of articles to evaluate (default: 100)")
    parser.add_argument("--input",  default="data/crime_events_stream.json")
    parser.add_argument("--output", default="data/day21_llm_accuracy.json")
    parser.add_argument("--summary",default="data/day21_llm_summary.json")
    args = parser.parse_args()

    # Load articles
    if not os.path.exists(args.input):
        print(f"✗ Input file not found: {args.input}")
        print("  Run the live pipeline first: python src/live_pipeline.py")
        sys.exit(1)

    with open(args.input, encoding="utf-8", errors="replace") as f:
        events = json.load(f)

    print(f"\nLoaded {len(events)} crime events from {args.input}")
    if not events:
        print("No events found. Run live_pipeline.py first.")
        sys.exit(1)

    # Use any available text field — stream has raw_text, description, or article_text
    def get_text(e):
        return (e.get("article_text") or
                e.get("raw_text") or
                e.get("description") or
                e.get("title") or "")

    eval_events = [e for e in events if get_text(e).strip()]
    eval_events = eval_events[:args.n]
    print(f"Evaluating {len(eval_events)} events (max_n={args.n})")

    # Check Ollama connectivity
    print("\nChecking Ollama connectivity...")
    ollama_ok = check_ollama()
    if not ollama_ok:
        print("\n" + "="*65)
        print("SETUP INSTRUCTIONS FOR FRIEND'S GPU:")
        print("="*65)
        print("1. Install Ollama: https://ollama.ai/download")
        print(f"2. Pull model:     ollama pull {OLLAMA_MODEL}")
        print("3. Start server:   ollama serve")
        print("4. (Optional) Allow external access:")
        print("   set OLLAMA_HOST=0.0.0.0:11434")
        print("   ollama serve")
        print("5. On your machine, set:")
        print("   set OLLAMA_URL=http://<friend_gpu_ip>:11434")
        print("   python scripts/day21_llm_eval.py")
        print("="*65)
        sys.exit(1)

    # Run evaluation
    print(f"\nRunning LLM extraction + accuracy evaluation...")
    print(f"{'─'*65}")

    results     = []
    loc_tp = loc_fp = loc_fn = 0
    crime_tp = crime_fp = crime_fn = 0
    sev_tp = sev_fp = sev_fn = 0
    llm_errors  = 0
    t0 = time.time()

    for i, event in enumerate(eval_events):
        text = get_text(event)
        if not text.strip():
            continue

        # Ground truth (regex)
        gt_loc   = extract_gt_location(text)
        gt_crime = extract_gt_crime(text)
        gt_sev   = extract_gt_severity(text)
        gt_time  = extract_gt_time(text)

        # LLM extraction
        t_llm = time.time()
        llm   = llm_extract(text)
        llm_latency = time.time() - t_llm

        if "error" in llm:
            llm_errors += 1
            status = "ERROR"
        else:
            status = "OK"

        llm_loc   = llm.get("location")
        llm_crime = llm.get("crime_type")
        llm_sev   = llm.get("severity")
        llm_time  = llm.get("time_of_incident")

        # Score
        loc_ok   = location_match(llm_loc, gt_loc) if gt_loc else None
        crime_ok = crime_match(llm_crime, gt_crime)
        sev_ok   = severity_match(llm_sev, gt_sev)

        if gt_loc:
            if loc_ok:   loc_tp += 1
            elif llm_loc: loc_fp += 1
            else:         loc_fn += 1

        if crime_ok: crime_tp += 1
        else:
            if llm_crime: crime_fp += 1
            else:          crime_fn += 1

        if sev_ok: sev_tp += 1
        else:
            if llm_sev: sev_fp += 1
            else:        sev_fn += 1

        result_row = {
            "idx": i, "status": status,
            "gt_location": gt_loc,   "llm_location": llm_loc,   "loc_correct": loc_ok,
            "gt_crime":    gt_crime,  "llm_crime":    llm_crime,  "crime_correct": crime_ok,
            "gt_severity": gt_sev,    "llm_severity": llm_sev,    "sev_correct": sev_ok,
            "gt_time":     gt_time,   "llm_time":     llm_time,
            "llm_latency_s": round(llm_latency, 2),
            "headline": (event.get("title", ""))[:80],
        }
        results.append(result_row)

        elapsed = time.time() - t0
        rate    = (i+1) / elapsed
        eta     = (len(eval_events) - i - 1) / rate if rate > 0 else 0

        print(f"  [{i+1:3d}/{len(eval_events)}] {status} | "
              f"loc={'✓' if loc_ok else ('✗' if loc_ok is False else '–')} "
              f"crime={'✓' if crime_ok else '✗'} "
              f"sev={'✓' if sev_ok else '✗'} | "
              f"{llm_latency:.1f}s/article | ETA {eta:.0f}s")

    # ── COMPUTE METRICS ───────────────────────────────────────────────────────
    def prf(tp, fp, fn):
        prec = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        rec  = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        f1   = 2*prec*rec / (prec+rec) if (prec+rec) > 0 else 0.0
        return round(prec,4), round(rec,4), round(f1,4)

    loc_p,   loc_r,   loc_f1   = prf(loc_tp,   loc_fp,   loc_fn)
    crime_p, crime_r, crime_f1 = prf(crime_tp, crime_fp, crime_fn)
    sev_p,   sev_r,   sev_f1   = prf(sev_tp,   sev_fp,   sev_fn)

    avg_f1  = round((loc_f1 + crime_f1 + sev_f1) / 3, 4)
    total_s = time.time() - t0

    summary = {
        "model":           OLLAMA_MODEL,
        "ollama_url":      OLLAMA_URL,
        "articles_evaluated": len(results),
        "llm_errors":      llm_errors,
        "evaluation_date": datetime.now().isoformat(),
        "total_time_s":    round(total_s, 1),
        "avg_latency_s":   round(total_s / max(len(results), 1), 2),
        "location": {
            "precision": loc_p, "recall": loc_r, "f1": loc_f1,
            "tp": loc_tp, "fp": loc_fp, "fn": loc_fn,
        },
        "crime_type": {
            "precision": crime_p, "recall": crime_r, "f1": crime_f1,
            "tp": crime_tp, "fp": crime_fp, "fn": crime_fn,
        },
        "severity": {
            "precision": sev_p, "recall": sev_r, "f1": sev_f1,
            "tp": sev_tp, "fp": sev_fp, "fn": sev_fn,
        },
        "macro_avg_f1": avg_f1,
    }

    # ── SAVE ─────────────────────────────────────────────────────────────────
    with open(args.output,  "w") as f: json.dump(results,  f, indent=2)
    with open(args.summary, "w") as f: json.dump(summary,  f, indent=2)

    # ── PRINT TABLE ──────────────────────────────────────────────────────────
    print(f"\n{'='*65}")
    print(f"DAY 21: LLM ACCURACY RESULTS — {OLLAMA_MODEL}")
    print(f"{'='*65}")
    print(f"  Articles evaluated : {len(results)}")
    print(f"  LLM errors         : {llm_errors}")
    print(f"  Avg latency        : {summary['avg_latency_s']:.2f}s/article")
    print(f"  Total time         : {total_s:.1f}s")
    print(f"\n  {'Task':<20} {'Precision':>10} {'Recall':>10} {'F1':>10}")
    print(f"  {'─'*20} {'─'*10} {'─'*10} {'─'*10}")
    print(f"  {'Location':<20} {loc_p:>10.3f} {loc_r:>10.3f} {loc_f1:>10.3f}")
    print(f"  {'Crime Type':<20} {crime_p:>10.3f} {crime_r:>10.3f} {crime_f1:>10.3f}")
    print(f"  {'Severity':<20} {sev_p:>10.3f} {sev_r:>10.3f} {sev_f1:>10.3f}")
    print(f"  {'─'*20} {'─'*10} {'─'*10} {'─'*10}")
    print(f"  {'Macro Average':<20} {'':>10} {'':>10} {avg_f1:>10.3f}")
    print(f"\n  Results: {args.output}")
    print(f"  Summary: {args.summary}")
    print(f"{'='*65}")
    print(f"\nNext: git add data/day21_* && git commit -m 'Day 21 LLM accuracy'")

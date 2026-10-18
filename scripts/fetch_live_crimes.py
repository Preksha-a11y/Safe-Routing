import sys, os, json, hashlib, html, urllib.request, re, time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

# Load .env if present
try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(os.path.dirname(__file__), "..", ".env"))
except ImportError:
    pass

sys.stdout.reconfigure(encoding="utf-8")

OLLAMA_URL   = os.getenv("OLLAMA_URL",   "http://100.101.22.38:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "mistral:7b-instruct-v0.3-q4_0")

RSS_FEEDS = [
    ("Google_BLR_Crime",  "https://news.google.com/rss/search?q=bangalore+crime&hl=en-IN&gl=IN&ceid=IN:en"),
    ("Google_BLR_Police", "https://news.google.com/rss/search?q=bengaluru+police+arrested&hl=en-IN&gl=IN&ceid=IN:en"),
    ("Google_Robbery",    "https://news.google.com/rss/search?q=bengaluru+robbery+theft+assault&hl=en-IN&gl=IN&ceid=IN:en"),
    ("IndianExpress_BLR", "https://indianexpress.com/section/cities/bangalore/feed/"),
    ("NDTV_India",        "https://feeds.feedburner.com/ndtvnews-india-news"),
]

BENGALURU_KEYWORDS = ["bengaluru","bangalore","blr","karnataka","majestic","koramangala",
    "indiranagar","shivajinagar","malleshwaram","jayanagar","mg road","brigade road",
    "cubbon park","frazer town","cox town","ulsoor","btm","hsr","hebbal","whitefield",
    "marathahalli","kr market","commercial street","rajajinagar","yeshwanthpur"]
CRIME_KEYWORDS = ["murder","killed","robbery","robbed","theft","stolen","assault","attack",
    "rape","molestation","harassment","burglary","cheating","fraud","drugs","narcotics",
    "arrested","held","nabbed","fir","crime","criminal","gang","stabbed","kidnap",
    "chain snatching","hit and run","eve-teasing"]
GAZETTEER_PATH = os.path.join(os.path.dirname(__file__), "..", "data", "bengaluru_gazetteer.json")

def _load_gazetteer():
    loc_map = {}
    if os.path.exists(GAZETTEER_PATH):
        try:
            with open(GAZETTEER_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
            locs = data.get("locations", {})
            for name, coords in locs.items():
                loc_map[name.lower().strip()] = (float(coords[0]), float(coords[1]))
            for alias, canonical in data.get("aliases", {}).items():
                if canonical in locs:
                    c_coords = locs[canonical]
                    loc_map[alias.lower().strip()] = (float(c_coords[0]), float(c_coords[1]))
            return loc_map
        except Exception:
            pass
    return {
        "majestic":(12.9773,77.5713),"chickpet":(12.9717,77.5767),"kr market":(12.9634,77.5763),
        "malleswaram":(13.0031,77.5696),"malleshwaram":(13.0031,77.5696),"rajajinagar":(12.9929,77.5553),
        "yeshwanthpur":(13.0215,77.5511),"hebbal":(13.0356,77.5970),"shivajinagar":(12.9850,77.6010),
        "commercial street":(12.9825,77.6082),"mg road":(12.9756,77.6085),"brigade road":(12.9716,77.6073),
        "cubbon park":(12.9763,77.5929),"ulsoor":(12.9791,77.6211),"frazer town":(12.9818,77.6117),
        "cox town":(12.9883,77.6052),"indiranagar":(12.9719,77.6412),"koramangala":(12.9352,77.6245),
        "btm layout":(12.9166,77.6101),"btm":(12.9166,77.6101),"hsr layout":(12.9116,77.6389),
        "jayanagar":(12.9252,77.5938),"jp nagar":(12.9063,77.5857),"basavanagudi":(12.9431,77.5756),
        "chamrajpet":(12.9588,77.5660),"marathahalli":(12.9591,77.6970),
        "bengaluru":(12.9716,77.5946),"bangalore":(12.9716,77.5946),
    }

LOCATION_MAP = _load_gazetteer()
CRIME_TYPE_MAP = {
    "murder":"murder","killed":"murder","stabbed":"murder","robbery":"robbery","robbed":"robbery",
    "chain snatching":"robbery","theft":"theft","stolen":"theft","burglary":"burglary",
    "assault":"assault","attack":"assault","eve-teasing":"harassment","harassment":"harassment",
    "molestation":"harassment","rape":"sexual_assault","fraud":"fraud","cheating":"fraud",
    "drugs":"drugs","narcotics":"drugs","kidnap":"kidnapping","kidnapping":"kidnapping",
    "hit and run":"accident",
}
# CSI severity (1-10) grounded in Cambridge CSI and IPC/BNS harm hierarchy.
# Murder S.302 death/life→10, Rape S.376 life→9, Kidnapping S.364A/366 life/10yr→8,
# Robbery S.392 10-14yr→7, Burglary S.380 7yr→6, Assault S.325 3yr→5,
# Harassment→4, Theft S.379 3yr→3, Drugs NDPS→3, Fraud S.420→2, Accident→2
SEVERITY_MAP = {"murder": 10, "sexual_assault": 9, "kidnapping": 8,
                "robbery": 7, "burglary": 6, "assault": 5, "drugs": 3,
                "harassment": 4, "fraud": 2, "theft": 3, "accident": 2, "other": 1}

def fetch_rss(name, url):
    items=[]
    try:
        req=urllib.request.Request(url,headers={"User-Agent":"Mozilla/5.0"})
        with urllib.request.urlopen(req,timeout=12) as r:
            raw=r.read()
        root=ET.fromstring(raw)
        for item in root.findall(".//item"):
            try:
                title=html.unescape((item.findtext("title") or "").strip())
                desc=html.unescape((item.findtext("description") or "").strip())
                link=(item.findtext("link") or "").strip()
                items.append({"source":name,"title":title,"description":desc,"url":link})
            except Exception as e:
                print(f"    [WARN] Skipped malformed item: {e}")
        print(f"  [{name}] {len(items)} items")
    except Exception as e:
        print(f"  [{name}] FAILED: {e}")
    return items

def is_crime_bengaluru(title,desc):
    text=(title+" "+desc).lower()
    return any(k in text for k in BENGALURU_KEYWORDS) and any(k in text for k in CRIME_KEYWORDS)

def extract_crime_type_regex(text):
    text=text.lower()
    for kw,ct in CRIME_TYPE_MAP.items():
        if kw in text: return ct
    return "other"

CITY_ALIASES = {"bengaluru", "bangalore", "blr", "bengalooru"}

def extract_location_regex(text):
    text_l = text.lower()
    matches = [
        (a, c) for a, c in LOCATION_MAP.items()
        if a not in CITY_ALIASES and re.search(r'\b' + re.escape(a) + r'\b', text_l)
    ]
    if matches:
        return max(matches, key=lambda x: len(x[0]))
    if any(re.search(r'\b' + re.escape(city) + r'\b', text_l) for city in CITY_ALIASES):
        return "bengaluru", LOCATION_MAP["bengaluru"]
    return None, None

def check_ollama():
    global OLLAMA_MODEL
    try:
        r = urllib.request.urlopen(OLLAMA_URL.replace("/api/generate", "") + "/api/tags", timeout=5)
        data = json.loads(r.read())
        models = [m["name"] for m in data.get("models", [])]
        if not models:
            print("  ⚠ Ollama is running, but no models are installed.")
            return False
        
        # 1. Exact match
        if OLLAMA_MODEL in models:
            return True
            
        # 2. Match prefix or tag variation (e.g. mistral -> mistral:7b-instruct-v0.3-q4_0)
        prefix = OLLAMA_MODEL.split(":")[0]
        matching = [m for m in models if m.startswith(prefix) or prefix in m]
        if matching:
            OLLAMA_MODEL = matching[0]
            return True

        # 3. Fallback to any installed LLM (skip embedding models)
        llms = [m for m in models if "embed" not in m]
        if llms:
            OLLAMA_MODEL = llms[0]
            return True

        print(f"  ⚠ Model '{OLLAMA_MODEL}' not found. Available: {models}. Falling back to Regex.")
        return False
    except Exception as e:
        return False

def llm_extract(text: str, timeout: int = 120, max_retries: int = 2) -> dict:
    snippet = text[:250].replace("\n", " ").strip()
    prompt = (
        f'You are a crime-event extractor for Bengaluru, India. '
        f'Given a news snippet, return a JSON object with these keys:\n'
        f'  - location: specific Bengaluru area name, or null\n'
        f'  - crime_type: one of theft/assault/murder/fraud/drugs/harassment/burglary/robbery/accident/other\n'
        f'  - severity: integer 1-10 per Crime Severity Index (based on IPC/BNS max sentencing):\n'
        f'      1=petty offense/loitering, 2=minor fraud/accident,\n'
        f'      3=theft/pickpocketing/drug possession, 4=harassment/house theft,\n'
        f'      5=simple assault/battery, 6=burglary/housebreaking,\n'
        f'      7=kidnapping/abduction, 8=robbery/armed theft/dacoity,\n'
        f'      9=sexual assault/rape, 10=murder/homicide\n'
        f'  - time_of_incident: date/time string, or null\n\n'
        f'Example 1:\n'
        f'News: Two men arrested for snatching gold chain from woman in Jayanagar, Bengaluru police said Monday.\n'
        f'{{"location": "jayanagar", "crime_type": "robbery", "severity": 8, "time_of_incident": null}}\n\n'
        f'Example 2:\n'
        f'News: Mobile phone stolen from commuter at Majestic bus stand on Friday evening.\n'
        f'{{"location": "majestic", "crime_type": "theft", "severity": 3, "time_of_incident": "Friday evening"}}\n\n'
        f'News: {snippet}\n'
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
    last_err = None
    for attempt in range(max_retries + 1):
        try:
            req = urllib.request.Request(
                url, data=payload, method="POST",
                headers={"Content-Type": "application/json"}
            )
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                body = resp.read()
                raw = json.loads(body)["response"].strip()
            m = re.search(r'\{.*\}', raw, re.DOTALL)
            if m:
                try:
                    return json.loads(m.group(0))
                except json.JSONDecodeError:
                    pass
            result = {}
            loc_m = re.search(r'"location"\s*:\s*"([^"]+)"', raw)
            cri_m = re.search(r'"crime_type"\s*:\s*"([^"]+)"', raw)
            sev_m = re.search(r'"severity"\s*:\s*"?(\d+)"?|"severity"\s*:\s*"([^"]+)"', raw)
            if loc_m: result["location"] = loc_m.group(1)
            if cri_m: result["crime_type"] = cri_m.group(1)
            if sev_m: result["severity"] = sev_m.group(1) or sev_m.group(2)
            if result: return result
            return {"error": "no_json"}
        except Exception as e:
            last_err = e
            if attempt < max_retries:
                time.sleep(2)
    return {"error": str(last_err)}

def dedup_key(url,title): return hashlib.sha256((url+title).encode()).hexdigest()[:16]

def clean_title(t: str) -> str:
    # Strips " - The Indian Express", " - NDTV", etc.
    t = re.sub(r'\s*[-|–—]\s*(The Indian Express|NDTV|Times of India|Hindustan Times|Deccan Herald|The Hindu).*$', '', t, flags=re.I)
    return t.strip().lower()[:60]

def main():
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print("="*60)
    print("  LIVE RSS CRIME FETCH -- CRISP v1.0")
    print("  " + now_str + " IST")
    print("="*60)
    
    ollama_ready = check_ollama()
    if ollama_ready:
        print(f"  [LLM] Ollama online ({OLLAMA_MODEL}). Using LLM extraction.")
    else:
        print(f"  [LLM] Ollama unreachable or model missing. Falling back to Regex extraction.")

    print("\n[1] Fetching RSS feeds...")
    all_items=[]
    for name,url in RSS_FEEDS:
        all_items.extend(fetch_rss(name,url))
    print(f"\n  Total raw items: {len(all_items)}")

    print("\n[2] Filtering Bengaluru crime articles...")
    seen=set(); crime_articles=[]
    for item in all_items:
        key=dedup_key(item["url"],item["title"])
        if key in seen: continue
        seen.add(key)
        if is_crime_bengaluru(item["title"],item["description"]):
            crime_articles.append(item)
    print(f"  Crime articles found: {len(crime_articles)}")

    print("\n[3] Geocoding + extracting crime types...")
    new_events=[]; geocoded=city_fallback=failed=0
    for i, art in enumerate(crime_articles):
        text=art["title"]+" "+art["description"]
        print(f"  -> Processing article {i+1}/{len(crime_articles)}: {art['title'][:40]}...", end=" ", flush=True)
        
        crime_type = None
        loc_name = None
        coords = None
        sev_score = 1
        method = "regex_location_map"
        
        if ollama_ready:
            llm_out = llm_extract(text)
            if "error" not in llm_out:
                crime_type = llm_out.get("crime_type")
                loc_raw = llm_out.get("location")
                sev_raw = llm_out.get("severity")
                method = "llm_extraction"
                print("[LLM OK]")
                
                if loc_raw and isinstance(loc_raw, str):
                    loc_match, coords_match = extract_location_regex(loc_raw)
                    loc_name = loc_match or loc_raw.lower()
                    coords = coords_match
                
                if not crime_type or not isinstance(crime_type, str):
                    crime_type = extract_crime_type_regex(text)
                
                try:
                    sev_int = int(float(sev_raw))
                    if 1 <= sev_int <= 10:
                        sev_score = sev_int
                    else:
                        sev_score = SEVERITY_MAP.get(crime_type, 1)
                except (TypeError, ValueError):
                    if str(sev_raw).lower() == "high": sev_score = 9
                    elif str(sev_raw).lower() == "medium": sev_score = 6
                    elif str(sev_raw).lower() == "low": sev_score = 3
                    else: sev_score = SEVERITY_MAP.get(crime_type, 1)
            else:
                crime_type = extract_crime_type_regex(text)
                loc_name, coords = extract_location_regex(text)
                err_msg = llm_out.get("error", "unknown error")
                print(f"[REGEX FALLBACK: {err_msg}]")
        else:
            crime_type = extract_crime_type_regex(text)
            loc_name, coords = extract_location_regex(text)
            sev_score = SEVERITY_MAP.get(crime_type, 1)
            print("[REGEX OK]")

        if not coords:
            loc_name, coords = extract_location_regex(text)

        if coords is None: failed+=1; continue
        lat,lon=coords
        if loc_name in ("bengaluru","bangalore"): city_fallback+=1
        else: geocoded+=1
        
        new_events.append({"lat":lat,"lon":lon,"crime_type":crime_type,
            "severity_score":sev_score,
            "source":"rss_live_"+art["source"].lower(),"location":loc_name,
            "geocode_method":method,
            "date":datetime.now(timezone.utc).strftime("%Y-%m-%d"),
            "title":art["title"][:120],"url":art["url"][:200]})
            
    print(f"  Specific location geocoded: {geocoded}")
    print(f"  City-level fallback:        {city_fallback}")
    print(f"  Failed (no location):       {failed}")
    print(f"  Total new events ready:     {len(new_events)}")

    print("\n[4] Merging into crime_events_stream.json...")
    stream_path="data/crime_events_stream.json"
    existing=[]
    if os.path.exists(stream_path):
        with open(stream_path,encoding="utf-8") as f: existing=json.load(f)
        print(f"  Existing stream: {len(existing)} events")
    seen_titles = {clean_title(e.get("title", "")) for e in existing}
    truly_new = []
    for ev in new_events:
        ct = clean_title(ev.get("title", ""))
        if ct and ct not in seen_titles:
            seen_titles.add(ct)
            truly_new.append(ev)
    print(f"  Truly new (after dedup): {len(truly_new)}")
    for ev in truly_new:
        existing.append({"event_id":dedup_key(ev["url"],ev["title"]),
            "source":ev["source"],"title":ev["title"],"description":"","url":ev["url"],
            "published_at":ev["date"]+"T00:00:00Z",
            "fetched_at":datetime.now(timezone.utc).isoformat(),
            "keywords_hit":[ev["crime_type"]],"raw_text":ev["title"],
            "location":ev["location"],"crime_type":ev["crime_type"],
            "severity":str(ev["severity_score"]),"lat":ev["lat"],"lon":ev["lon"],"processed":True})
    with open(stream_path,"w",encoding="utf-8") as f:
        json.dump(existing,f,indent=2,ensure_ascii=False)
    print(f"  Saved -> {stream_path}  ({len(existing)} total events)")

    print("\n[5] Running merge_rss_crimes.py to update crime signals...")
    os.system("python -X utf8 scripts/merge_rss_crimes.py")

    print("\n" + "="*60)
    print("  TOP NEW CRIMES FETCHED TODAY:")
    for ev in truly_new[:15]:
        loc = (str(ev.get("location")) or "unknown")[:18]
        ct  = (str(ev.get("crime_type")) or "unknown").upper()[:10]
        ttl = str(ev.get("title", ""))[:48]
        print(f"  [{ct:10}] {loc:18} | {ttl}")
    if not truly_new:
        print("  (No new events -- all articles already in dataset)")
    print("="*60)

if __name__ == "__main__":
    main()

"""
live_pipeline.py -- Crime News Streaming Pipeline
CRISP v1.0

Architecture:
  RSS Feeds  --[Producer]--> [Kafka Topic: crime_news_raw]  --[Consumer]--> LLM

Fallback (no Kafka broker needed):
  RSS ---> InMemoryQueue ---> Consumer (same interface as Kafka consumer)

Sources (8 total, all verified working -- June 2026):

  PRIMARY (Google News keyword search -- high precision):
    GNews_BLR_crime   : "bangalore crime" last 3 days
    GNews_BLR_police  : "bengaluru police arrested" last 3 days
    GNews_KSP         : "karnataka crime FIR" last 2 days
    GNews_BLR_robbery : "bengaluru robbery theft assault" last 3 days

  SUPPLEMENTARY (Direct Indian newspaper RSS -- high volume, keyword-filtered):
    IndianExpress_BLR : indianexpress.com/bangalore  ~200 items/fetch
    Hindu_Bangalore   : thehindu.com/bangalore        ~60 items/fetch
    TOI_Crime         : timesofindia.com crime RSS    ~20 items/fetch
    NDTV_India        : ndtv.com India news           ~20 items/fetch

  GDELT: DISABLED -- tested, returns 0 India-specific crime articles.
         Code kept for reference. See fetch_gdelt() below.

Event count: ~298 unique crime events per fetch cycle (was 74 with Google News only)
"""

import sys
import os
import re
import time
import json
import queue
import hashlib
import urllib.request
import urllib.parse
import urllib.error
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from dataclasses import dataclass, field, asdict
from typing import List, Optional, Dict
from threading import Thread, Event

# ── CRIME NEWS EVENT SCHEMA ───────────────────────────────────────────────────
@dataclass
class CrimeNewsEvent:
    """Structured event extracted from an RSS or GDELT item.

    This is the message that flows through the pipeline (Kafka message value).
    Day 14's LLM consumer receives this and populates location/crime_type.
    """
    event_id:       str             # SHA256 of url (deduplication key)
    source:         str             # "RSS_TOI" | "RSS_DH" | "GDELT" | ...
    title:          str
    description:    str             # truncated to 500 chars
    url:            str
    published_at:   str             # ISO 8601
    fetched_at:     str             # ISO 8601
    keywords_hit:   List[str]       # which crime keywords matched
    raw_text:       str             # title + description for LLM
    # Populated by Day 14 LLM consumer:
    location:       Optional[str]   = None
    crime_type:     Optional[str]   = None
    severity:       Optional[str]   = None
    lat:            Optional[float] = None
    lon:            Optional[float] = None
    processed:      bool            = False

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False)

    @classmethod
    def from_json(cls, s: str) -> "CrimeNewsEvent":
        return cls(**json.loads(s))


# ── CRIME KEYWORD FILTER ──────────────────────────────────────────────────────
# Bengaluru-specific crime keywords for relevance filtering
CRIME_KEYWORDS = [
    "murder", "robbery", "theft", "rape", "assault", "arrested",
    "attack", "crime", "criminal", "police", "FIR", "stabbing",
    "dacoity", "chain snatching", "eve teasing", "kidnap", "fraud",
    "bangalore", "bengaluru", "karnataka", "HSR", "Koramangala",
    "Indiranagar", "Whitefield", "Majestic", "Jayanagar", "BTM",
    "Yelahanka", "Hebbal", "Electronic City", "Marathahalli"
]
CRIME_KEYWORDS_LOWER = [k.lower() for k in CRIME_KEYWORDS]

def score_relevance(title: str, desc: str) -> List[str]:
    """Return list of matched keywords; empty = not crime-related."""
    text = (title + " " + desc).lower()
    return [kw for kw in CRIME_KEYWORDS_LOWER if kw in text]


# ── RSS SOURCES ───────────────────────────────────────────────────────────────
RSS_SOURCES = {
    # ── PRIMARY: Google News RSS (keyword-targeted crime searches) ─────────────
    # These search specifically for crime terms -- high precision, lower volume
    "GNews_BLR_crime":   ("https://news.google.com/rss/search"
                          "?q=bangalore+crime+when:3d&hl=en-IN&gl=IN&ceid=IN:en"),
    "GNews_BLR_police":  ("https://news.google.com/rss/search"
                          "?q=bengaluru+police+arrested+when:3d&hl=en-IN&gl=IN&ceid=IN:en"),
    "GNews_KSP":         ("https://news.google.com/rss/search"
                          "?q=karnataka+crime+FIR+when:2d&hl=en-IN&gl=IN&ceid=IN:en"),
    "GNews_BLR_robbery": ("https://news.google.com/rss/search"
                          "?q=bengaluru+robbery+theft+assault+when:3d&hl=en-IN&gl=IN&ceid=IN:en"),

    # ── SUPPLEMENTARY: Direct Indian Newspaper RSS (GDELT replacement) ─────────
    # Tested and verified working (June 2026). Filtered by CRIME_KEYWORDS.
    # These give broader volume; keyword filter ensures crime relevance.
    #
    # Indian Express Bangalore -- 200 items, direct Bengaluru/Karnataka coverage
    # First headline seen: "Karnataka HC declares Gameskraft ED arrest illegal"
    "IndianExpress_BLR": "https://indianexpress.com/section/cities/bangalore/feed/",

    # The Hindu Bangalore -- 60 items, premium quality journalism
    # Dedicated Bangalore city section, covers crime, courts, police
    "Hindu_Bangalore":   "https://www.thehindu.com/news/cities/bangalore/feeder/default.rss",

    # Times of India Crime -- 20 items, dedicated crime RSS section
    # Pan-India crime news; our keyword filter keeps Karnataka/Bengaluru items
    "TOI_Crime":         "https://timesofindia.indiatimes.com/rssfeeds/-2128936835.cms",

    # NDTV India -- 20 items, strong crime reporting bureau
    # National coverage with dedicated crime desk
    "NDTV_India":        "https://feeds.feedburner.com/ndtvnews-india-news",
}

def parse_rss(xml_text: str, source_id: str) -> List[CrimeNewsEvent]:
    """Parse RSS XML and return CrimeNewsEvents for crime-relevant items."""
    events = []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as e:
        print(f"    [WARN] RSS parse error ({source_id}): {e}")
        return []

    # Handle both RSS 2.0 and Atom feeds
    namespace = ""
    if root.tag.startswith("{"):
        namespace = root.tag.split("}")[0] + "}"

    items = (root.findall(f".//{namespace}item") or
             root.findall(".//item") or
             root.findall(f".//{namespace}entry") or
             root.findall(".//entry"))

    now_iso = datetime.now(timezone.utc).isoformat()

    for item in items:
        def get(tag):
            el = item.find(tag)
            if el is None:
                el = item.find(f"{namespace}{tag}")
            return (el.text or "").strip() if el is not None else ""

        title       = get("title")[:200]
        description = get("description")[:500] or get("summary")[:500]
        url         = get("link") or get("guid") or get("id")
        pub_date    = get("pubDate") or get("published") or now_iso

        if not title:
            continue

        keywords = score_relevance(title, description)
        if not keywords:
            continue

        event_id = hashlib.sha256(url.encode()).hexdigest()[:16]
        raw_text = f"{title}. {description}"

        events.append(CrimeNewsEvent(
            event_id=event_id,
            source=source_id,
            title=title,
            description=description,
            url=url,
            published_at=pub_date,
            fetched_at=now_iso,
            keywords_hit=keywords,
            raw_text=raw_text,
        ))

    return events


def fetch_rss(source_id: str, url: str,
              timeout: int = 10) -> List[CrimeNewsEvent]:
    """Fetch one RSS feed and return crime-relevant events."""
    try:
        req = urllib.request.Request(url, headers={
            "User-Agent": "CRISP/2.7b Research (+github.com)"
        })
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            content = resp.read().decode("utf-8", errors="replace")
        events = parse_rss(content, source_id)
        print(f"    [{source_id}] Fetched {len(events)} crime-relevant items")
        return events
    except urllib.error.URLError as e:
        print(f"    [{source_id}] Network error: {e.reason}")
        return []
    except Exception as e:
        print(f"    [{source_id}] Error: {e}")
        return []


# ── GDELT SOURCE ──────────────────────────────────────────────────────────────
# Multiple India-focused GDELT queries (mirrors our 4-query RSS strategy)
# BUG FIXED: was using 'socialimage' (image URL) as description -- now uses
# domain as context + title only. GDELT basic API has no article body text.
GDELT_QUERIES = [
    # Primary: Bengaluru crime, Indian English sources only
    ("GDELT_BLR",
     "https://api.gdeltproject.org/api/v2/doc/doc"
     "?query=bangalore+OR+bengaluru+crime+arrested"
     "&mode=artlist&maxrecords=25&format=json"
     "&timespan=3d&sourcelang=english&sourcecountry=IN"),
    # Secondary: Karnataka police, broader
    ("GDELT_KSP",
     "https://api.gdeltproject.org/api/v2/doc/doc"
     "?query=karnataka+police+murder+robbery+rape"
     "&mode=artlist&maxrecords=25&format=json"
     "&timespan=3d&sourcelang=english&sourcecountry=IN"),
    # Tertiary: global English (catches BBC/Reuters Bengaluru coverage)
    ("GDELT_GLB",
     "https://api.gdeltproject.org/api/v2/doc/doc"
     "?query=bengaluru+crime&mode=artlist&maxrecords=15"
     "&format=json&timespan=3d&sourcelang=english"),
]


def _parse_gdelt_date(seendate: str, fallback: str) -> str:
    """Convert GDELT seendate (20240616T120000Z) to ISO 8601."""
    try:
        # GDELT format: YYYYMMDDTHHmmssZ
        dt = datetime.strptime(seendate, "%Y%m%dT%H%M%SZ")
        return dt.replace(tzinfo=timezone.utc).isoformat()
    except Exception:
        return fallback


def fetch_gdelt(timeout: int = 15) -> List[CrimeNewsEvent]:
    """Fetch crime news from GDELT v2 DocSearch API (multiple queries).

    GDELT API fields used:
      title      -- article headline (primary text for LLM)
      url        -- article URL (dedup key)
      seendate   -- when GDELT first saw it (YYYYMMDDTHHmmssZ format)
      domain     -- source domain e.g. 'timesofindia.com' (used as context)
      sourcecountry -- ISO country code (IN = India)

    Fields NOT used:
      socialimage -- this is an image URL, NOT article text (was a bug)
    """
    now_iso = datetime.now(timezone.utc).isoformat()
    all_events: List[CrimeNewsEvent] = []
    seen_urls: set = set()

    for i, (query_id, api_url) in enumerate(GDELT_QUERIES):
        # Delay between queries to respect GDELT rate limits
        # GDELT free API: ~1 req/s sustained, bursts cause HTTP 429
        if i > 0:
            time.sleep(3)

        fetched = False
        for attempt in range(2):  # 1 retry with backoff
            try:
                req = urllib.request.Request(api_url, headers={
                    "User-Agent": "Mozilla/5.0 (compatible; CRISP/2.7b Research)"
                })
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    try:
                        data = json.loads(resp.read().decode("utf-8", errors="replace"))
                    except json.JSONDecodeError:
                        data = {}
                fetched = True
                break

            except urllib.error.HTTPError as e:
                if e.code == 429:
                    wait = 15 * (attempt + 1)  # 15s, then 30s
                    print(f"    [{query_id}] Rate limited (429). Waiting {wait}s...")
                    time.sleep(wait)
                else:
                    print(f"    [{query_id}] HTTP error {e.code}: {e.reason}")
                    break
            except urllib.error.URLError as e:
                if "Too Many Requests" in str(e.reason):
                    wait = 15 * (attempt + 1)
                    print(f"    [{query_id}] Rate limited. Waiting {wait}s...")
                    time.sleep(wait)
                else:
                    print(f"    [{query_id}] Network error: {e.reason}")
                    break
            except Exception as e:
                print(f"    [{query_id}] Error: {e}")
                break

        if not fetched:
            continue

        articles = data.get("articles", [])
        new_events = 0

        for art in articles:
            title    = art.get("title", "").strip()[:300]
            url      = art.get("url", "").strip()
            domain   = art.get("domain", "").strip()
            country  = art.get("sourcecountry", "")
            seendate = art.get("seendate", "")

            if not title or not url:
                continue
            if url in seen_urls:
                continue
            seen_urls.add(url)

            description = f"[{domain} / {country}]"
            raw_text    = title  # GDELT basic API has no body text
            keywords    = score_relevance(title, raw_text)
            pub_date    = _parse_gdelt_date(seendate, now_iso)
            event_id    = hashlib.sha256(url.encode()).hexdigest()[:16]

            all_events.append(CrimeNewsEvent(
                event_id=event_id,
                source=query_id,
                title=title,
                description=description,
                url=url,
                published_at=pub_date,
                fetched_at=now_iso,
                keywords_hit=keywords,
                raw_text=raw_text,
            ))
            new_events += 1

        print(f"    [{query_id}] Fetched {new_events} new articles"
              f" (total so far: {len(all_events)})")

    print(f"    [GDELT] Total unique articles: {len(all_events)}")
    return all_events


# ── KAFKA ADAPTER (optional) ──────────────────────────────────────────────────
class KafkaAdapter:
    """Wraps kafka-python producer/consumer. Falls back to in-memory if unavailable."""

    TOPIC = "crime_news_raw"

    def __init__(self, bootstrap_servers: str = "localhost:9092"):
        self.bootstrap_servers = bootstrap_servers
        self._producer = None
        self._consumer = None
        self._available = False
        self._try_connect()

    def _try_connect(self):
        try:
            from kafka import KafkaProducer
            self._producer = KafkaProducer(
                bootstrap_servers=self.bootstrap_servers,
                value_serializer=lambda v: v.encode("utf-8"),
                request_timeout_ms=3000,
                api_version_auto_timeout_ms=3000,
            )
            self._available = True
            print(f"  [Kafka] Connected to {self.bootstrap_servers}")
        except ImportError:
            print("  [Kafka] kafka-python not installed. Using in-memory queue.")
        except Exception as e:
            print(f"  [Kafka] Broker unavailable ({e}). Using in-memory queue.")

    @property
    def available(self) -> bool:
        return self._available

    def publish(self, event: CrimeNewsEvent):
        if self._available and self._producer:
            self._producer.send(self.TOPIC, event.to_json())


# ── DEDUPLICATION CONSTANTS ──────────────────────────────────────────────────
DEDUP_STORE     = os.path.join("data", "seen_events.json")
DEDUP_TTL_HOURS = 24    # events older than 24h are expired from cache
DEDUP_SAVE_EVERY = 20   # persist to disk every N new events

# English + Hindi stopwords to ignore in title fingerprinting
_STOPWORDS = {
    "a","an","the","in","on","at","of","to","for","by","is","was",
    "are","were","be","been","has","have","had","with","from","after",
    "over","two","one","man","men","woman","police","says","say","said",
    "new","news","india","indian","report","case","claims","after","amid",
    "as","up","out","into","that","this","it","he","she","they","his",
    "her","their","who","what","when","where","how","not","no","and","or",
}


# ── IN-MEMORY QUEUE (Kafka fallback) ─────────────────────────────────────────
class InMemoryQueue:
    """Thread-safe FIFO queue with 3-layer persistent deduplication.

    Layer 1 -- URL hash (event_id):  catches exact same article
    Layer 2 -- Title fingerprint:    catches same crime story from different feeds
                                     e.g. IndianExpress + Hindu + TOI + NDTV
                                     all covering the same Koramangala murder
    Layer 3 -- Persistent TTL store: seen_ids survive pipeline restarts
                                     (avoids re-processing same events hourly)

    Without Layer 2: same crime counted up to 4x (one per feed) -> inflated r_crime
    Without Layer 3: all events reprocessed every hour -> LLM waste + wrong scores
    """

    def __init__(self, maxsize: int = 10000):
        self._q             = queue.Queue(maxsize=maxsize)
        self._published     = 0
        self._consumed      = 0
        self._dup_url       = 0   # Layer 1 duplicates caught
        self._dup_title     = 0   # Layer 2 duplicates caught
        self._save_counter  = 0

        # {event_id: timestamp_float}       -- Layer 1 (URL dedup)
        self._seen_ids:   Dict[str, float]      = {}
        # {event_id: [word, word, ...]}     -- Layer 2 (Jaccard similarity)
        self._seen_words: Dict[str, list]       = {}
        # {event_id: timestamp_float}       -- Layer 2 TTL timestamps
        self._seen_words_ts: Dict[str, float]   = {}

        # Load persisted store + expire old entries
        self._load_dedup_store()

    # ── Title similarity (Layer 2) ────────────────────────────────
    @staticmethod
    def _title_words(title: str) -> list:
        """Normalise title to a sorted list of content keywords."""
        cleaned = re.sub(r'[^a-z0-9 ]', ' ', title.lower())
        return sorted(w for w in cleaned.split()
                      if w not in _STOPWORDS and len(w) > 3)

    @staticmethod
    def _jaccard(words_a: list, words_b: list) -> float:
        """Jaccard similarity on word sets. Range [0.0, 1.0]."""
        a, b = set(words_a), set(words_b)
        if not a or not b:
            return 0.0
        return len(a & b) / len(a | b)

    JACCARD_THRESHOLD = 0.3   # >= 30% word overlap -> same story

    def _is_cross_feed_duplicate(self, words: list) -> bool:
        """Check if this title overlaps enough with any stored title.

        Example (threshold=0.3):
          New:    {murder, koramangala, property, dispute, killed}
          Stored: {murder, koramangala, property, accused, arrested, case}
          Shared: {murder, koramangala, property}  |union|=8
          Jaccard = 3/8 = 0.375 > 0.3  --> DUPLICATE blocked
        """
        for stored_words in self._seen_words.values():
            if self._jaccard(words, stored_words) >= self.JACCARD_THRESHOLD:
                return True
        return False

    # ── Persistence (Layer 3) ─────────────────────────────────────
    def _load_dedup_store(self):
        """Load seen_ids from disk and expire entries older than TTL."""
        if os.path.exists(DEDUP_STORE):
            try:
                with open(DEDUP_STORE) as f:
                    data = json.load(f)
                self._seen_ids      = data.get("seen_ids",      {})
                self._seen_words    = data.get("seen_words",    {})
                self._seen_words_ts = data.get("seen_words_ts", {})
            except (json.JSONDecodeError, IOError):
                self._seen_ids = {}; self._seen_words = {}; self._seen_words_ts = {}
        self._expire_old_entries()
        print(f"  [Dedup] Loaded {len(self._seen_ids)} URL hashes + "
              f"{len(self._seen_words)} title word sets from store")

    def _save_dedup_store(self, force: bool = False):
        """Persist to disk every DEDUP_SAVE_EVERY events."""
        self._save_counter += 1
        if force or self._save_counter >= DEDUP_SAVE_EVERY:
            os.makedirs("data", exist_ok=True)
            with open(DEDUP_STORE, "w") as f:
                json.dump({"seen_ids":      self._seen_ids,
                           "seen_words":    self._seen_words,
                           "seen_words_ts": self._seen_words_ts}, f)
            self._save_counter = 0

    def _expire_old_entries(self):
        """Remove entries older than DEDUP_TTL_HOURS. Called at startup."""
        cutoff = time.time() - DEDUP_TTL_HOURS * 3600
        before = len(self._seen_ids) + len(self._seen_words)
        self._seen_ids      = {k: v for k, v in self._seen_ids.items()      if v > cutoff}
        self._seen_words_ts = {k: v for k, v in self._seen_words_ts.items() if v > cutoff}
        self._seen_words    = {k: v for k, v in self._seen_words.items()
                               if k in self._seen_words_ts}
        expired = before - len(self._seen_ids) - len(self._seen_words)
        if expired > 0:
            print(f"  [Dedup] Expired {expired} entries older than {DEDUP_TTL_HOURS}h")

    # ── Core publish / consume ──────────────────────────────────────────
    def publish(self, event: CrimeNewsEvent) -> bool:
        """Publish event. Returns False if any dedup layer catches it."""
        now = time.time()

        # Layer 1: URL deduplication (same article, same feed)
        if event.event_id in self._seen_ids:
            self._dup_url += 1
            return False

        # Layer 2: Jaccard title similarity (same story, different feed)
        words = self._title_words(event.title)
        if words and self._is_cross_feed_duplicate(words):
            self._dup_title += 1
            return False

        # New unique event -- record in both stores
        self._seen_ids[event.event_id]      = now
        self._seen_words[event.event_id]    = words
        self._seen_words_ts[event.event_id] = now
        self._save_dedup_store()

        self._q.put(event, block=False)
        self._published += 1
        return True

    def consume(self, timeout: float = 1.0) -> Optional[CrimeNewsEvent]:
        """Consume next event. Returns None if timeout exceeded."""
        try:
            event = self._q.get(timeout=timeout)
            self._consumed += 1
            return event
        except queue.Empty:
            return None

    def flush(self):
        """Force-save dedup store to disk. Call at pipeline shutdown."""
        self._save_dedup_store(force=True)

    def stats(self) -> dict:
        return {
            "published":     self._published,
            "consumed":      self._consumed,
            "pending":       self._q.qsize(),
            "dup_url":       self._dup_url,
            "dup_title":     self._dup_title,
            "total_blocked": self._dup_url + self._dup_title,
            "unique_ids":    len(self._seen_ids),
            "unique_words":  len(self._seen_words),
        }


# ── PRODUCER ─────────────────────────────────────────────────────────────────
class CrimeNewsProducer:
    """Fetches RSS + GDELT, publishes crime events to queue/Kafka."""

    def __init__(self, event_queue: InMemoryQueue,
                 kafka: Optional[KafkaAdapter] = None):
        self.queue  = event_queue
        self.kafka  = kafka
        self._total_published = 0
        self._total_fetched   = 0

    def fetch_and_publish(self) -> int:
        """One poll cycle: fetch all sources, publish new events. Returns # published."""
        published = 0

        # RSS sources
        for source_id, url in RSS_SOURCES.items():
            events = fetch_rss(source_id, url)
            self._total_fetched += len(events)
            for ev in events:
                if self.queue.publish(ev):
                    if self.kafka and self.kafka.available:
                        self.kafka.publish(ev)
                    published += 1

        # NOTE: GDELT disabled -- consistently returns 0 India-specific crime
        # articles and wastes 45+ seconds on rate-limit retries.
        # fetch_gdelt() code preserved below for reference.
        # gdelt_events = fetch_gdelt()  # <-- disabled

        self._total_published += published
        return published

    def run_loop(self, poll_interval_s: int = 300, max_polls: int = 1,
                 stop_event: Event = None) -> int:
        """Background polling loop. Returns total events published."""
        total = 0
        for poll_num in range(max_polls):
            print(f"\n  [Producer] Poll {poll_num + 1}/{max_polls}...")
            n = self.fetch_and_publish()
            total += n
            print(f"  [Producer] Published {n} new events | "
                  f"Total: {self._total_published} | "
                  f"Queue size: {self.queue.stats()['pending']}")

            if stop_event and stop_event.is_set():
                break
            if poll_num < max_polls - 1:
                print(f"  [Producer] Sleeping {poll_interval_s}s...")
                time.sleep(poll_interval_s)
        return total


# ── CONSUMER (Day 13 placeholder, Day 14 adds LLM) ───────────────────────────
class CrimeNewsConsumer:
    """Reads events from queue, applies basic rule-based extraction.

    Day 13: Regex + keyword rules only.
    Day 14: Replaces with Ollama LLM extraction.
    """

    # Bengaluru area mapping (rough bounding boxes)
    AREA_COORDS = {
        "majestic":      (12.9775, 77.5716),
        "koramangala":   (12.9350, 77.6245),
        "indiranagar":   (12.9784, 77.6408),
        "whitefield":    (12.9698, 77.7500),
        "yelahanka":     (13.1005, 77.5963),
        "hebbal":        (13.0353, 77.5969),
        "electronic city": (12.8399, 77.6770),
        "marathahalli":  (12.9591, 77.6972),
        "hsr layout":    (12.9116, 77.6389),
        "btm layout":    (12.9165, 77.6101),
        "jayanagar":     (12.9250, 77.5938),
        "jp nagar":      (12.9062, 77.5855),
        "cubbon park":   (12.9763, 77.5929),
        "shivajinagar":  (12.9830, 77.6000),
        "domlur":        (12.9600, 77.6500),
    }

    CRIME_TYPES = {
        "murder":         "homicide",
        "stabbing":       "homicide",
        "rape":           "sexual_assault",
        "assault":        "assault",
        "robbery":        "robbery",
        "theft":          "theft",
        "chain snatching": "theft",
        "dacoity":        "robbery",
        "kidnap":         "kidnapping",
        "fraud":          "fraud",
        "arrested":       "general_crime",
        "FIR":            "general_crime",
    }

    def process(self, event: CrimeNewsEvent) -> CrimeNewsEvent:
        """Apply rule-based extraction to populate location/crime_type."""
        text_lower = event.raw_text.lower()

        # Location extraction
        for area, coords in self.AREA_COORDS.items():
            if area in text_lower:
                event.location = area.title()
                event.lat, event.lon = coords
                break

        # Crime type extraction
        for keyword, crime_type in self.CRIME_TYPES.items():
            if keyword.lower() in text_lower:
                event.crime_type = crime_type
                break

        # Severity (placeholder logic)
        if any(k in text_lower for k in ["murder", "rape", "kidnap"]):
            event.severity = "high"
        elif any(k in text_lower for k in ["robbery", "assault", "stabbing"]):
            event.severity = "medium"
        else:
            event.severity = "low"

        event.processed = True
        return event

    def consume_all(self, event_queue: InMemoryQueue,
                     max_events: int = 200) -> List[CrimeNewsEvent]:
        """Drain the queue and process all events."""
        processed = []
        while len(processed) < max_events:
            ev = event_queue.consume(timeout=0.5)
            if ev is None:
                break
            processed.append(self.process(ev))
        return processed


# ── PIPELINE STATS ────────────────────────────────────────────────────────────
def print_pipeline_stats(events: List[CrimeNewsEvent], queue_stats: dict):
    """Print pipeline statistics for Day 13 report."""
    total = len(events)
    located   = sum(1 for e in events if e.location)
    typed     = sum(1 for e in events if e.crime_type)
    processed = sum(1 for e in events if e.processed)

    # Source breakdown
    source_counts: Dict[str, int] = {}
    for e in events:
        source_counts[e.source] = source_counts.get(e.source, 0) + 1

    # Crime type breakdown
    crime_counts: Dict[str, int] = {}
    for e in events:
        if e.crime_type:
            crime_counts[e.crime_type] = crime_counts.get(e.crime_type, 0) + 1

    print(f"\n{'='*60}")
    print(f"PIPELINE STATS (Day 13)")
    print(f"{'='*60}")
    print(f"\n  Queue metrics:")
    for k, v in queue_stats.items():
        print(f"    {k:15s}: {v}")

    print(f"\n  Events processed: {processed}/{total}")
    print(f"  Location found:   {located}/{total} ({located/max(total,1)*100:.0f}%)")
    print(f"  Crime type found: {typed}/{total} ({typed/max(total,1)*100:.0f}%)")

    print(f"\n  Source breakdown:")
    for src, cnt in sorted(source_counts.items(), key=lambda x: -x[1]):
        print(f"    {src:<15s}: {cnt}")

    print(f"\n  Crime type breakdown:")
    for ct, cnt in sorted(crime_counts.items(), key=lambda x: -x[1]):
        print(f"    {ct:<20s}: {cnt}")

    # Sample events
    located_events = [e for e in events if e.location and e.crime_type]
    if located_events:
        print(f"\n  Sample geocoded events (first 5):")
        for e in located_events[:5]:
            print(f"    [{e.crime_type}/{e.severity}] {e.title[:60]}...")
            print(f"      Location: {e.location} ({e.lat:.4f}, {e.lon:.4f})")
            print(f"      Source: {e.source} | ID: {e.event_id}")

    # Save events for Day 14
    output_path = "data/crime_events_stream.json"
    os.makedirs("data", exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump([asdict(e) for e in events], f, indent=2, ensure_ascii=False)
    print(f"\n  Events saved to {output_path} ({len(events)} total)")


# ── MAIN: Run Day 13 pipeline ─────────────────────────────────────────────────
if __name__ == "__main__":
    print("Day 13: Live Crime News Pipeline")
    print("CRISP v1.0")
    print("Architecture: RSS + GDELT --> InMemoryQueue --> Consumer\n")

    # Try Kafka (graceful fallback)
    kafka = KafkaAdapter("localhost:9092")
    mode = "Kafka" if kafka.available else "InMemoryQueue (Kafka fallback)"
    print(f"  Queue mode: {mode}\n")

    # Create queue + producer + consumer
    event_queue = InMemoryQueue(maxsize=5000)
    producer    = CrimeNewsProducer(event_queue, kafka=kafka if kafka.available else None)
    consumer    = CrimeNewsConsumer()

    # Phase 1: Fetch and publish (one poll cycle)
    print("PHASE 1: Fetching crime news from RSS + GDELT...")
    t0 = time.time()
    n_published = producer.run_loop(max_polls=1)
    fetch_time = time.time() - t0
    print(f"\n  Fetch complete in {fetch_time:.1f}s | {n_published} new events published")

    # Phase 2: Consume and extract
    print("\nPHASE 2: Processing events (rule-based extraction)...")
    t0 = time.time()
    events = consumer.consume_all(event_queue, max_events=500)
    process_time = time.time() - t0
    print(f"  Processed {len(events)} events in {process_time:.2f}s")

    # Phase 3: Report
    print_pipeline_stats(events, event_queue.stats())

    print(f"\n{'='*60}")
    print(f"Day 13 complete.")
    print(f"  Total pipeline time: {fetch_time + process_time:.1f}s")
    print(f"  Events ready for Day 14 LLM extraction: data/crime_events_stream.json")
    print(f"  Next: Day 14 -- Ollama LLM consumer replaces rule-based extraction")
    print(f"{'='*60}")

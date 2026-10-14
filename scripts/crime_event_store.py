"""
crime_event_store.py  --  Unified Crime Event Store
=====================================================
CRISP v2.7c  |  Step 1: Unified Temporal Decay

Persistent, append-only JSONL log of all crime events
(historical FIRs + live streaming crimes).

Each line is one event:
  {"lat": 12.971, "lon": 77.594, "severity": 7.5,
   "date_str": "2023-03-15", "source": "historical"}

The daily rebuild reads this store, computes today's temporal
weight for every event, and recomputes crime_influence from scratch.

Usage
-----
  # One-time seed from historical CSV:
  from crime_event_store import seed_from_csv
  seed_from_csv("data/bengaluru_crimes_2023_geocoded.csv")

  # Append a new live crime:
  from crime_event_store import append_event
  append_event(lat=12.985, lon=77.612, severity=8.0, source="live")

  # Load all events with today's temporal weights:
  from crime_event_store import load_events
  events = load_events()   # returns list of dicts with eff_severity
"""

from __future__ import annotations

import json
import math
import os
import platform
import threading
from datetime import datetime, date, timezone
from typing import List, Dict, Optional

# ── Defaults ──────────────────────────────────────────────────────────────────
DEFAULT_STORE_PATH  = os.path.join("data", "crime_events.jsonl")
DEFAULT_CSV_PATH    = os.path.join("data", "bengaluru_crimes_2023_geocoded.csv")
LAMBDA_T            = 0.0231      # per day  → half-life = ln(2)/0.0231 ≈ 30 days
MAX_AGE_DAYS        = 150         # cap maximum age to slightly over 4 months
MIN_TEMPORAL_W      = 0.0625      # skip events below 6.25% remaining influence (120-day cutoff)

_store_lock = threading.Lock()    # thread-safe appends from live crime workers


def _file_lock(f):
    """Acquire cross-process file lock (Windows + Unix)."""
    try:
        if platform.system() == 'Windows':
            import msvcrt
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except (OSError, IOError):
        pass   # best-effort: if lock fails, proceed anyway


def _file_unlock(f):
    """Release cross-process file lock."""
    try:
        if platform.system() == 'Windows':
            import msvcrt
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_UN)
    except (OSError, IOError):
        pass


# ── Core helpers ──────────────────────────────────────────────────────────────

def _temporal_weight(date_str: str,
                     ref_date: Optional[date] = None,
                     lambda_t: float = LAMBDA_T) -> float:
    """
    Compute exp(-lambda * age_days) for a crime event.

    Parameters
    ----------
    date_str : ISO-8601 date or datetime string  (e.g. "2023-03-15" or
               "2023-03-15 22:57:49")
    ref_date : reference date (default = today UTC)
    lambda_t : decay constant per day

    Returns float in (0, 1].  Returns 1.0 on any parse error (fresh event).
    """
    if ref_date is None:
        ref_date = datetime.now(timezone.utc).date()
    try:
        # Accept both date-only and datetime strings
        dt_str = date_str.strip()
        if "T" in dt_str or " " in dt_str:
            dt = datetime.fromisoformat(dt_str.replace("Z", "+00:00"))
            event_date = dt.date()
        else:
            event_date = date.fromisoformat(dt_str)
        age_days = (ref_date - event_date).days
        age_days = max(0, age_days)
        return round(math.exp(-lambda_t * age_days), 6)
    except Exception:
        return 1.0   # parse failure → treat as fresh


# ── Seed from historical CSV ──────────────────────────────────────────────────

def seed_from_csv(
    csv_path:   str = DEFAULT_CSV_PATH,
    store_path: str = DEFAULT_STORE_PATH,
    overwrite:  bool = False,
) -> int:
    """
    One-time: read the historical geocoded FIR CSV and write crime_events.jsonl.

    Parameters
    ----------
    csv_path   : path to bengaluru_crimes_2023_geocoded.csv
    store_path : output JSONL path (default data/crime_events.jsonl)
    overwrite  : if False and store already exists, skip (idempotent)

    Returns number of events written.

    CSV columns used:
      incident_lat, incident_lon  -- crime coordinates
      severity_score              -- raw severity (1–10)
      date_reported               -- ISO datetime string
    """
    if os.path.exists(store_path) and not overwrite:
        # Count existing events
        with open(store_path, "r", encoding="utf-8") as f:
            n = sum(1 for line in f if line.strip())
        print("[CrimeStore] Store already exists ({} events). "
              "Use overwrite=True to re-seed.".format(n))
        return n

    try:
        import pandas as pd
    except ImportError:
        raise ImportError("pandas required for seed_from_csv()")

    print("[CrimeStore] Seeding from {}...".format(csv_path))
    df = pd.read_csv(csv_path)

    # Flexible column detection
    lat_col  = next((c for c in df.columns if "incident_lat"  in c.lower()), None)
    lon_col  = next((c for c in df.columns if "incident_lon"  in c.lower()), None)
    sev_col  = next((c for c in df.columns if "severity"      in c.lower()), None)
    date_col = next((c for c in df.columns if "date"          in c.lower()), None)

    missing = [n for n, c in [("incident_lat", lat_col), ("incident_lon", lon_col),
                               ("severity", sev_col), ("date", date_col)]
               if c is None]
    if missing:
        raise ValueError("CSV missing columns: {}. Available: {}".format(
            missing, df.columns.tolist()))

    df = df.dropna(subset=[lat_col, lon_col, sev_col, date_col])

    os.makedirs(os.path.dirname(store_path) or ".", exist_ok=True)
    written = 0
    with open(store_path, "w", encoding="utf-8") as f:
        for _, row in df.iterrows():
            event = {
                "lat":      float(row[lat_col]),
                "lon":      float(row[lon_col]),
                "severity": float(row[sev_col]),
                "date_str": str(row[date_col]).strip(),
                "source":   "historical",
            }
            f.write(json.dumps(event) + "\n")
            written += 1

    print("[CrimeStore] Seeded {} historical events -> {}".format(written, store_path))
    return written


# ── Append a live crime ───────────────────────────────────────────────────────

def append_event(
    lat:        float,
    lon:        float,
    severity:   float,
    source:     str = "live",
    date_str:   Optional[str] = None,
    store_path: str = DEFAULT_STORE_PATH,
) -> None:
    """
    Append one crime event to the store (thread-safe).

    Parameters
    ----------
    lat, lon   : WGS-84 coordinates
    severity   : raw severity score (same scale as historical, typically 1–10)
    source     : "live" | "historical" | any label
    date_str   : ISO date string; defaults to today UTC if None
    store_path : JSONL file path
    """
    if date_str is None:
        date_str = datetime.now(timezone.utc).date().isoformat()

    event = {
        "lat":      round(float(lat), 6),
        "lon":      round(float(lon), 6),
        "severity": round(float(severity), 4),
        "date_str": date_str,
        "source":   source,
    }

    os.makedirs(os.path.dirname(store_path) or ".", exist_ok=True)
    with _store_lock:
        with open(store_path, "a", encoding="utf-8") as f:
            _file_lock(f)
            f.write(json.dumps(event) + "\n")
            f.flush()
            _file_unlock(f)


# ── Load events with temporal weights ─────────────────────────────────────────

def load_events(
    store_path: str = DEFAULT_STORE_PATH,
    ref_date:   Optional[date] = None,
    lambda_t:   float = LAMBDA_T,
    min_weight: float = MIN_TEMPORAL_W,
    use_dataset_ref: bool = False,
) -> List[Dict]:
    """
    Load all crime events from the store and compute temporal weights.

    Parameters
    ----------
    store_path      : JSONL file
    ref_date        : reference date for age computation (default = today UTC)
    lambda_t        : decay constant per day
    min_weight      : events with temporal_w < min_weight are excluded (expired)
    use_dataset_ref : if True, ref_date is set to the day AFTER the latest event
                      in the store. Use this when evaluating with a historical
                      dataset where 'today' for the model is the dataset end date
                      (e.g., 2023 FIRs -> ref_date = 2024-01-01, not 2026-07-02).

    Returns
    -------
    List of dicts, each with:
      lat, lon, severity, date_str, source,
      age_days, temporal_w, eff_severity
    """
    if not os.path.exists(store_path):
        print("[CrimeStore] WARNING: store not found at {}. "
              "Run seed_from_csv() first.".format(store_path))
        return []

    # First pass: find latest date for use_dataset_ref mode
    if use_dataset_ref or ref_date is None and use_dataset_ref:
        latest_date = None
        with open(store_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    ev = json.loads(line)
                    ds = ev.get("date_str", "")
                    if ds:
                        dt_str = ds.strip()
                        if "T" in dt_str or " " in dt_str:
                            ed = datetime.fromisoformat(
                                dt_str.replace("Z", "+00:00")).date()
                        else:
                            ed = date.fromisoformat(dt_str.split()[0])
                        if latest_date is None or ed > latest_date:
                            latest_date = ed
                except Exception:
                    pass
        if latest_date is not None:
            from datetime import timedelta
            ref_date = latest_date + timedelta(days=1)
            print("[CrimeStore] use_dataset_ref=True -> ref_date={} "
                  "(day after latest event {})".format(ref_date, latest_date))

    if ref_date is None:
        ref_date = datetime.now(timezone.utc).date()

    events = []
    skipped_parse  = 0
    skipped_expired = 0

    with open(store_path, "r", encoding="utf-8") as f:
        for lineno, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                ev = json.loads(line)
            except json.JSONDecodeError:
                skipped_parse += 1
                continue

            tw = _temporal_weight(ev.get("date_str", ""), ref_date, lambda_t)
            if tw < min_weight:
                skipped_expired += 1
                continue

            # Compute age_days for logging
            try:
                dt_str = ev["date_str"].strip()
                if "T" in dt_str or " " in dt_str:
                    event_date = datetime.fromisoformat(
                        dt_str.replace("Z", "+00:00")).date()
                else:
                    event_date = date.fromisoformat(dt_str)
                age_days = max(0, (ref_date - event_date).days)
            except Exception:
                age_days = 0

            ev_out = dict(ev)
            ev_out["age_days"]     = age_days
            ev_out["temporal_w"]   = tw
            ev_out["eff_severity"] = round(float(ev["severity"]) * tw, 6)
            events.append(ev_out)

    print("[CrimeStore] Loaded {} active events "
          "(skipped: {} expired, {} parse errors) "
          "| ref_date={}".format(
              len(events), skipped_expired, skipped_parse, ref_date))

    return events


# ── Prune expired events ───────────────────────────────────────────────────────

def prune_expired(
    store_path:   str = DEFAULT_STORE_PATH,
    max_age_days: int = MAX_AGE_DAYS,
) -> int:
    """
    Remove events older than max_age_days from the store (in-place rewrite).

    Parameters
    ----------
    store_path   : JSONL file
    max_age_days : events older than this are removed

    Returns number of events pruned.
    """
    if not os.path.exists(store_path):
        return 0

    ref_date = datetime.now(timezone.utc).date()
    kept    = []
    pruned  = 0

    with open(store_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                ev = json.loads(line)
                tw = _temporal_weight(ev.get("date_str", ""), ref_date, LAMBDA_T)
                if tw < MIN_TEMPORAL_W or (  # expired by weight
                    (ref_date - date.fromisoformat(
                        ev["date_str"].split()[0])).days > max_age_days):
                    pruned += 1
                else:
                    kept.append(line)
            except Exception:
                pruned += 1   # malformed lines pruned too

    tmp_path = store_path + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        for line in kept:
            f.write(line + "\n")
    os.replace(tmp_path, store_path)

    print("[CrimeStore] Pruned {} expired events. {} remaining.".format(
        pruned, len(kept)))
    return pruned


# ── Store stats ───────────────────────────────────────────────────────────────

def store_stats(store_path: str = DEFAULT_STORE_PATH) -> Dict:
    """Return quick stats about the event store without loading full data."""
    if not os.path.exists(store_path):
        return {"exists": False, "total": 0}

    total = hist = live = 0
    with open(store_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                ev = json.loads(line)
                total += 1
                if ev.get("source") == "historical":
                    hist += 1
                else:
                    live += 1
            except Exception:
                pass

    return {
        "exists":     True,
        "total":      total,
        "historical": hist,
        "live":       live,
        "path":       store_path,
    }


# ── CLI / smoke test ──────────────────────────────────────────────────────────
if __name__ == "__main__":
    import sys
    cmd = sys.argv[1] if len(sys.argv) > 1 else "stats"

    if cmd == "seed":
        csv = sys.argv[2] if len(sys.argv) > 2 else DEFAULT_CSV_PATH
        seed_from_csv(csv, overwrite=True)

    elif cmd == "stats":
        s = store_stats()
        print("[CrimeStore] Stats:", json.dumps(s, indent=2))

    elif cmd == "load":
        evs = load_events()
        if evs:
            print("Sample event:", json.dumps(evs[0], indent=2))
            sev_arr = [e["eff_severity"] for e in evs]
            print("eff_severity  min={:.4f} max={:.4f} mean={:.4f}".format(
                min(sev_arr), max(sev_arr),
                sum(sev_arr) / len(sev_arr)))

    elif cmd == "prune":
        prune_expired()

    elif cmd == "test-decay":
        # Verify 30-day half-life (LAMBDA_T = 0.0231)
        from datetime import timedelta
        today = date.today()
        d0  = _temporal_weight(today.isoformat(), today)
        d30 = _temporal_weight((today - timedelta(days=30)).isoformat(), today)
        d120= _temporal_weight((today - timedelta(days=120)).isoformat(), today)
        print("Decay at   0 days: {:.4f} (expect 1.0000)".format(d0))
        print("Decay at  30 days: {:.4f} (expect ~0.5000)".format(d30))
        print("Decay at 120 days: {:.4f} (expect ~0.0625)".format(d120))
        assert abs(d0   - 1.0) < 0.001, "Day-0 decay wrong"
        assert abs(d30  - 0.5) < 0.02,  "30-day half-life wrong"
        assert abs(d120 - 0.0625) < 0.01, "120-day cutoff wrong"
        print("[PASS] Decay formula correct")

    else:
        print("Usage: python crime_event_store.py [seed|stats|load|prune|test-decay]")

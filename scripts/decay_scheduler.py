"""
decay_scheduler.py  --  Windows-Compatible Daily Rebuild Scheduler
==================================================================
CRISP v2.7c  |  Step 3: Automated Daily Rebuild

Runs crime_graph_rebuild.py every day at 00:05 IST (18:35 UTC),
and optionally prunes expired events from crime_events.jsonl.

Usage
-----
  # Start the scheduler (runs forever as a background process):
  python scripts/decay_scheduler.py

  # Run immediately + then schedule:
  python scripts/decay_scheduler.py --run-now

  # Custom time (24-hour HH:MM in IST):
  python scripts/decay_scheduler.py --time 02:00

  # Also schedule a weekly prune of expired events:
  python scripts/decay_scheduler.py --prune

Deployment
----------
On Windows, run this script at login/startup via Task Scheduler:
  Action: python  C:\\...\\Security\\scripts\\decay_scheduler.py
  Trigger: At log on (or At startup)

On Linux/WSL, add to crontab:
  5 18 * * * cd /path/to/Security && python scripts/decay_scheduler.py --run-now

The scheduler uses the 'schedule' library (pure Python).
Install if missing: pip install schedule
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import time
from datetime import datetime, timezone

# ── Path setup ────────────────────────────────────────────────────────────────
_SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
_ROOT_DIR    = os.path.abspath(os.path.join(_SCRIPTS_DIR, ".."))
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

# ── Logging ───────────────────────────────────────────────────────────────────
LOG_PATH = os.path.join(_ROOT_DIR, "data", "decay_scheduler.log")
os.makedirs(os.path.dirname(LOG_PATH), exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler(LOG_PATH, encoding="utf-8"),
        logging.StreamHandler(sys.stdout),
    ]
)
log = logging.getLogger("DecayScheduler")

# ── File-based lock (Bug #12: prevent race with crime_graph_rebuild) ──────────
LOCK_FILE = os.path.join(_ROOT_DIR, "data", ".rebuild.lock")

def acquire_lock():
    """Acquire a file-based lock. Returns True on success, False if locked."""
    if os.path.exists(LOCK_FILE):
        # Check if lock is stale (older than 10 minutes)
        if time.time() - os.path.getmtime(LOCK_FILE) > 600:
            log.warning("Stale lock detected (>10 min), removing: %s", LOCK_FILE)
            os.remove(LOCK_FILE)
        else:
            return False
    with open(LOCK_FILE, 'w') as f:
        f.write(str(os.getpid()))
    return True

def release_lock():
    """Release the file-based lock."""
    if os.path.exists(LOCK_FILE):
        os.remove(LOCK_FILE)


# ── Rebuild job ───────────────────────────────────────────────────────────────
def _do_rebuild() -> None:
    log.info("=" * 55)
    log.info("Scheduled rebuild triggered")
    if not acquire_lock():
        log.warning("Rebuild skipped — another rebuild is already in progress (lock: %s)", LOCK_FILE)
        return
    try:
        from crime_graph_rebuild import run_rebuild
        stats = run_rebuild()
        log.info("Rebuild complete: %s", json.dumps({
            k: stats.get(k)
            for k in ["status", "events_processed", "edges_updated",
                      "total_elapsed_s", "ref_date"]
        }))
    except Exception as e:
        log.error("Rebuild FAILED: %s", e, exc_info=True)
    finally:
        release_lock()


def _do_prune() -> None:
    log.info("Scheduled prune triggered")
    try:
        from crime_event_store import prune_expired
        n = prune_expired()
        log.info("Pruned %d expired events from store", n)
    except Exception as e:
        log.error("Prune FAILED: %s", e, exc_info=True)


# ── Scheduler ─────────────────────────────────────────────────────────────────
def start_scheduler(
    rebuild_time_ist: str = "00:05",
    run_now: bool = False,
    do_prune: bool = False,
) -> None:
    """
    Start the daily rebuild scheduler.

    Parameters
    ----------
    rebuild_time_ist : "HH:MM" in IST (UTC+5:30)
    run_now          : run one rebuild immediately before entering loop
    do_prune         : also schedule a weekly prune on Sunday 01:00 IST
    """
    try:
        import schedule
    except ImportError:
        log.warning("'schedule' library not found. Installing...")
        import subprocess
        subprocess.check_call([sys.executable, "-m", "pip", "install", "schedule", "-q"])
        import schedule
        log.info("'schedule' installed successfully")

    # Convert IST time to UTC for schedule (IST = UTC+5:30)
    h_ist, m_ist = map(int, rebuild_time_ist.split(":"))
    total_min_utc = (h_ist * 60 + m_ist) - 330   # subtract 5h30m
    total_min_utc %= 1440                          # wrap around midnight
    h_utc = total_min_utc // 60
    m_utc = total_min_utc % 60
    utc_time_str = "{:02d}:{:02d}".format(h_utc, m_utc)

    log.info("Scheduler starting")
    log.info("  Rebuild: %s IST = %s UTC (daily)", rebuild_time_ist, utc_time_str)
    if do_prune:
        log.info("  Prune: Sunday 01:00 IST = weekly")

    # Register jobs
    schedule.every().day.at(utc_time_str).do(_do_rebuild)
    if do_prune:
        prune_h = (1 * 60 - 330) % 1440 // 60
        prune_m = (1 * 60 - 330) % 1440 % 60
        schedule.every().sunday.at("{:02d}:{:02d}".format(prune_h, prune_m)).do(_do_prune)

    if run_now:
        log.info("--run-now flag: executing immediate rebuild...")
        _do_rebuild()

    log.info("Entering scheduler loop (check every 60s)...")
    while True:
        schedule.run_pending()
        time.sleep(60)


# ── Manual trigger helpers ─────────────────────────────────────────────────────
def rebuild_now() -> None:
    """Trigger a rebuild immediately (callable from Python)."""
    _do_rebuild()


def prune_now() -> None:
    """Trigger a prune immediately (callable from Python)."""
    _do_prune()


def status() -> dict:
    """Return status of last rebuild from last_rebuild.json."""
    results_path = os.path.join(_ROOT_DIR, "data", "last_rebuild.json")
    if not os.path.exists(results_path):
        return {"status": "never_run", "results_path": results_path}
    with open(results_path) as f:
        return json.load(f)


# ── CLI ───────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="CRISP daily crime graph rebuild scheduler"
    )
    parser.add_argument("--time",    default="00:05",
                        help="Rebuild time HH:MM in IST (default 00:05)")
    parser.add_argument("--run-now", action="store_true",
                        help="Run one rebuild immediately, then schedule")
    parser.add_argument("--prune",   action="store_true",
                        help="Also schedule weekly event store prune")
    parser.add_argument("--status",  action="store_true",
                        help="Show last rebuild status and exit")
    parser.add_argument("--rebuild-now", action="store_true",
                        help="Run a single rebuild and exit (no scheduler)")
    args = parser.parse_args()

    if args.status:
        s = status()
        print(json.dumps(s, indent=2))
        sys.exit(0)

    if args.rebuild_now:
        _do_rebuild()
        sys.exit(0)

    start_scheduler(
        rebuild_time_ist = args.time,
        run_now          = args.run_now,
        do_prune         = args.prune,
    )

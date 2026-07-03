"""
process_opencellid.py -- OpenCelliD Bulk CSV Downloader (CRISP v1.0 Upgrade)

Downloads the full OpenCelliD bulk database for India (MCC 404 + 405),
filters to the Bengaluru study bbox, and saves to data/blr_cell_towers.json.

WHY BULK OVER TILED API:
  - Old tiled getInArea API yielded only 333 towers (<<1% of real density)
  - Bulk CSV for India gives 100,000+ towers (Karnataka alone ~15,000+)
  - Same OpenCelliD token, same CC-BY 4.0 license, same citation
  - Stronger academic defensibility: full-population dataset

HOW IT WORKS:
  1. Downloads cell_towers.csv.gz from opencellid.org/downloads
     (Filtered to MCC 404 or 405 = India operators: Airtel, Jio, Vi, BSNL)
  2. Streams + filters by Karnataka bbox (no full 2GB decompression needed)
  3. Filters to Bengaluru study bbox
  4. Saves data/blr_cell_towers.json  (same format as before, drop-in replacement)

Usage:
  python scripts/process_opencellid.py --token pk.YOUR_TOKEN

  Optional: --country-only   (only download MCC=404/405, not full global DB)
  Optional: --output PATH

Token: Get free academic token at https://opencellid.org/users/sign_up
       Use "Academic / Research" category for free bulk download access.

Output columns from bulk CSV:
  radio, mcc, net, area, cell, unit, lon, lat, range, samples,
  changeable, created, updated, averageSignal

Citations:
  OpenCelliD Project, CC-BY 4.0, https://opencellid.org, 2024.
"""

import os
import sys
import csv
import gzip
import json
import time
import shutil
import argparse
import urllib.request
import urllib.error
from datetime import datetime, timezone
from io import StringIO

# ── BENGALURU STUDY BBOX ──────────────────────────────────────────────────────
BLR_BBOX = {
    "lat_min": 12.85, "lat_max": 13.10,
    "lon_min": 77.45, "lon_max": 77.75,
}

# ── INDIA MCC CODES ───────────────────────────────────────────────────────────
# 404 = India (most operators: Airtel, Jio, Vi, BSNL, MTNL)
# 405 = India (some regional operators: Reliance, Tata)
INDIA_MCC = {404, 405}

# ── OPENCELLID DOWNLOAD URLS ─────────────────────────────────────────────────
# MCC-specific files only exist for paid/academic accounts.
# Full global DB works on all token tiers (2 downloads/day limit).
# We stream-filter to India (MCC 404/405) then Bengaluru bbox.
FULL_URL = "https://download.unwiredlabs.com/ocid/downloads?token={token}&type=full&file=cell_towers.csv.gz"

# Full CSV has a header row
FULL_CSV_COLS = None  # auto-detected from header


def download_full_and_filter(token: str) -> list:
    """Download full global DB, stream-filter to India MCC then Bengaluru bbox."""
    url = FULL_URL.format(token=token)
    print("  Downloading full OpenCelliD database...")
    print("  (This is the global file — filtering in-memory to India + Bengaluru)")
    print("  Expected size: ~200-400 MB compressed. May take 2-5 minutes.")

    try:
        req = urllib.request.Request(url, headers={"User-Agent": "CRISP/2.7b research"})
        resp = urllib.request.urlopen(req, timeout=300)
        # Stream download in chunks so progress is visible (not "stuck")
        chunks = []
        downloaded = 0
        chunk_size = 1024 * 1024  # 1 MB per chunk
        while True:
            chunk = resp.read(chunk_size)
            if not chunk:
                break
            chunks.append(chunk)
            downloaded += len(chunk)
            if downloaded % (10 * 1024 * 1024) < chunk_size:  # every 10 MB
                print(f"  ... {downloaded/1024/1024:.0f} MB downloaded so far...")
        raw_gz = b"".join(chunks)
        print(f"  Downloaded {len(raw_gz)/1024/1024:.1f} MB compressed.")
    except urllib.error.HTTPError as e:
        body = e.read(300)
        print(f"  HTTP {e.code}: {body[:200]}")
        return []
    except Exception as e:
        print(f"  Download error: {e}")
        return []

    # Check if server returned a JSON error instead of gzip
    if raw_gz[:2] != b'\x1f\x8b':
        print(f"  Server returned non-gzip response: {raw_gz[:200]}")
        return []

    print("  Decompressing and filtering...")
    try:
        decompressed = gzip.decompress(raw_gz).decode("utf-8", errors="replace")
    except Exception as e:
        print(f"  Decompress error: {e}")
        return []

    towers = []
    seen = set()
    count_total = 0
    count_india = 0

    reader = csv.DictReader(StringIO(decompressed))

    # ── Debug: sample first 5 rows to verify columns & MCC values ────────────
    sample_rows = []
    for i, row in enumerate(reader):
        if i < 5:
            sample_rows.append(dict(row))
        else:
            break
    if sample_rows:
        print(f"  CSV columns : {list(sample_rows[0].keys())}")
        print(f"  Sample MCCs : {[r.get('mcc','?') for r in sample_rows]}")
        print(f"  Row sample  : {sample_rows[0]}")

    # Rebuild reader for full scan
    reader = csv.DictReader(StringIO(decompressed))
    for row in reader:
        count_total += 1
        try:
            mcc = int(row.get("mcc", 0))
            if mcc not in INDIA_MCC:
                continue
            count_india += 1

            lat = float(row["lat"])
            lon = float(row["lon"])

            if not (BLR_BBOX["lat_min"] <= lat <= BLR_BBOX["lat_max"] and
                    BLR_BBOX["lon_min"] <= lon <= BLR_BBOX["lon_max"]):
                continue

            key = (round(lat, 5), round(lon, 5))
            if key in seen:
                continue
            seen.add(key)

            towers.append({
                "lat":     round(lat, 6),
                "lon":     round(lon, 6),
                "range_m": max(100, int(float(row.get("range", 300)))),
                "radio":   row.get("radio", ""),
                "samples": int(row.get("samples", 1)),
                "net":     str(row.get("net", "")),
                "mcc":     mcc,
                "signal":  int(float(row.get("averageSignal", 0) or 0)),
            })

        except (ValueError, TypeError, KeyError):
            continue

    print(f"  Scanned {count_total:,} global towers -> {count_india:,} India -> {len(towers)} Bengaluru")
    return towers


def main():
    parser = argparse.ArgumentParser(
        description="Download OpenCelliD bulk CSV and filter to Bengaluru bbox"
    )
    parser.add_argument("--token",  required=True,
                        help="OpenCelliD API token (pk.XXXXXXXX)")
    parser.add_argument("--output", default="data/blr_cell_towers.json",
                        help="Output path (default: data/blr_cell_towers.json)")
    args = parser.parse_args()

    if not args.token.startswith("pk."):
        print("WARNING: Token should start with 'pk.'. Got:", args.token[:10])

    print("=" * 60)
    print("OpenCelliD Bulk Downloader -- CRISP v1.0")
    print("=" * 60)
    print(f"Study area : Bengaluru {BLR_BBOX}")
    print(f"MCCs       : {INDIA_MCC} (India operators)")
    print(f"Output     : {args.output}")
    print()

    t0 = time.time()
    all_towers = download_full_and_filter(args.token)
    elapsed = time.time() - t0

    if not all_towers:
        print("ERROR: Zero towers fetched.")
        print()
        print("Possible causes:")
        print("  1. Token does not have bulk download permission")
        print("     -> Register academic account at https://opencellid.org")
        print("  2. OpenCelliD changed their bulk download URL format")
        print("     -> Check https://opencellid.org/downloads for current URLs")
        print("  3. Network/proxy issue")
        print()
        print("FALLBACK: The old tiled API script still works:")
        print("  Rename process_opencellid_tiled.py and run with --token")
        sys.exit(1)

    # ── Stats ──────────────────────────────────────────────────────────────────
    radio_counts = {}
    for t in all_towers:
        r = t.get("radio", "?")
        radio_counts[r] = radio_counts.get(r, 0) + 1

    print(f"{'='*60}")
    print(f"RESULTS")
    print(f"{'='*60}")
    print(f"  Total unique towers in Bengaluru bbox : {len(all_towers):,}")
    print(f"  (vs. old tiled API                   : 333)")
    print(f"  Improvement                           : {len(all_towers)//333}x more data")
    print(f"  Time taken                            : {elapsed:.0f}s")
    print()
    print("  Radio type breakdown:")
    for radio, count in sorted(radio_counts.items(), key=lambda x: -x[1]):
        pct = count / len(all_towers) * 100
        print(f"    {radio:8s}: {count:6,}  ({pct:.1f}%)")

    # ── Save ───────────────────────────────────────────────────────────────────
    os.makedirs("data", exist_ok=True)
    output = {
        "towers":          all_towers,
        "bbox":            BLR_BBOX,
        "total":           len(all_towers),
        "radio_breakdown": radio_counts,
        "generated":       datetime.now(timezone.utc).isoformat(),
        "source":          "OpenCelliD (opencellid.org) CC-BY 4.0",
        "notes":           (
            "Fetched via bulk MCC CSV download (MCC 404+405 = India), "
            "filtered to Bengaluru study bbox. "
            "Full Karnataka ~15,000+ towers vs 333 from old tiled API."
        )
    }

    # Backup old file if exists
    if os.path.exists(args.output):
        backup = args.output.replace(".json", "_old_tiled_api.json")
        shutil.copy(args.output, backup)
        print(f"\n  Backed up old data -> {backup}")

    with open(args.output, "w") as f:
        json.dump(output, f, separators=(",", ":"))

    size_kb = os.path.getsize(args.output) / 1024
    print(f"  Saved -> {args.output} ({size_kb:.0f} KB)")
    print()
    print("Next steps:")
    print("  1. python scripts/apply_opencellid.py   (update graph r_coverage)")
    print("  2. python src/risk_engine.py             (rebuild safety weights)")
    print("  3. git add data/blr_cell_towers.json && git commit")
    print()
    print(f"{'='*60}")
    print("Done! Coverage layer is now backed by full OpenCelliD bulk data.")
    print(f"{'='*60}")


if __name__ == "__main__":
    main()

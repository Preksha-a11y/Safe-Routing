"""
process_opencellid.py -- OpenCelliD Cell Tower Processor
Vigilant Minds V2.7b

Downloads and processes the OpenCelliD cell tower database for Bengaluru
to produce a compact JSON used by static_layers.py for network coverage scoring.

Why OpenCelliD over OSM masts:
  - OSM telecom masts in Bengaluru: ~few hundred (sparse, incomplete)
  - OpenCelliD towers in Bengaluru: ~10,000+ (all Jio/Airtel/BSNL/Vi towers)
  - OpenCelliD includes signal range estimates per tower

Usage:
  1. Register at https://opencellid.org (free, CC-BY license)
  2. Get API token from: https://opencellid.org/users/token
  3. Run: python scripts/process_opencellid.py --token YOUR_TOKEN
  4. Output: data/blr_cell_towers.json  (~few MB, loaded once at graph build)

Output format (data/blr_cell_towers.json):
  {
    "towers": [
      {"lat": 12.97, "lon": 77.59, "range_m": 500, "radio": "LTE", "samples": 120},
      ...
    ],
    "bbox": {"lat_min": 12.85, "lat_max": 13.10, "lon_min": 77.45, "lon_max": 77.75},
    "total": 9823,
    "generated": "2026-06-17T..."
  }

The processed JSON is committed to the repo (small, ~2MB) so others don't need to re-download.
"""

import os
import sys
import json
import csv
import gzip
import shutil
import argparse
import urllib.request
import urllib.parse
from datetime import datetime, timezone
from io import StringIO

# \u2500\u2500 BENGALURU BOUNDING BOX \u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500
# Study area: ~50x50 km square covering Bengaluru urban district
BLR_BBOX = {
    "lat_min": 12.85,
    "lat_max": 13.10,
    "lon_min": 77.45,
    "lon_max": 77.75,
}

# India MCCs (Mobile Country Codes)
INDIA_MCC = {404, 405}

# OpenCelliD download URL (full database, gzipped CSV)
# Requires API token from opencellid.org
OCID_DOWNLOAD_URL = "https://opencellid.org/ocid/downloads?token={token}&type=mcc&file=mcc-{mcc}.csv.gz"

# Minimum samples for a tower to be included (filters low-quality entries)
MIN_SAMPLES = 2


def download_mcc_file(token: str, mcc: int, output_path: str) -> bool:
    """Download cell tower CSV for a specific MCC (country code)."""
    url = OCID_DOWNLOAD_URL.format(token=token, mcc=mcc)
    print(f"  Downloading MCC={mcc} database from OpenCelliD...")
    print(f"  URL: {url[:60]}...")

    try:
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "VigilantMinds/2.7b research-project"}
        )
        with urllib.request.urlopen(req, timeout=120) as resp:
            total = int(resp.headers.get("Content-Length", 0))
            downloaded = 0
            with open(output_path, "wb") as f:
                while True:
                    chunk = resp.read(65536)
                    if not chunk:
                        break
                    f.write(chunk)
                    downloaded += len(chunk)
                    if total > 0:
                        pct = downloaded / total * 100
                        print(f"  Progress: {pct:.0f}% ({downloaded // 1024 // 1024} MB)", end="\r")
        print(f"\n  Downloaded: {downloaded // 1024 // 1024} MB -> {output_path}")
        return True
    except Exception as e:
        print(f"  ERROR downloading MCC={mcc}: {e}")
        return False


def filter_bengaluru_towers(gz_path: str) -> list:
    """Extract and filter Bengaluru towers from gzipped CSV."""
    towers = []
    bbox = BLR_BBOX
    total_rows = 0
    in_bbox = 0

    print(f"  Filtering towers in Bengaluru bbox: "
          f"lat=[{bbox['lat_min']},{bbox['lat_max']}] "
          f"lon=[{bbox['lon_min']},{bbox['lon_max']}]")

    # OpenCelliD CSV columns:
    # radio,mcc,net,area,cell,unit,lon,lat,range,samples,changeable,created,updated,averageSignal
    try:
        with gzip.open(gz_path, "rt", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                total_rows += 1
                if total_rows % 100000 == 0:
                    print(f"  Scanned {total_rows:,} rows, found {in_bbox:,} in Bengaluru...", end="\r")

                try:
                    lat = float(row.get("lat", 0))
                    lon = float(row.get("lon", 0))
                    samples = int(row.get("samples", 0))
                except (ValueError, TypeError):
                    continue

                # Bbox filter
                if not (bbox["lat_min"] <= lat <= bbox["lat_max"] and
                        bbox["lon_min"] <= lon <= bbox["lon_max"]):
                    continue

                # Quality filter
                if samples < MIN_SAMPLES:
                    continue

                in_bbox += 1
                towers.append({
                    "lat":      round(lat, 6),
                    "lon":      round(lon, 6),
                    "range_m":  int(float(row.get("range", 300))),
                    "radio":    row.get("radio", ""),
                    "samples":  samples,
                    "net":      row.get("net", ""),   # MNC (operator code)
                })

    except Exception as e:
        print(f"\n  ERROR reading {gz_path}: {e}")
        return []

    print(f"\n  Scanned {total_rows:,} total rows | "
          f"Found {len(towers):,} Bengaluru towers (min {MIN_SAMPLES} samples)")
    return towers


def save_processed(towers: list, output_path: str):
    """Save filtered towers to compact JSON."""
    os.makedirs(os.path.dirname(output_path), exist_ok=True)

    # Radio type breakdown
    radio_counts = {}
    for t in towers:
        r = t.get("radio", "unknown")
        radio_counts[r] = radio_counts.get(r, 0) + 1

    output = {
        "towers":    towers,
        "bbox":      BLR_BBOX,
        "total":     len(towers),
        "radio_breakdown": radio_counts,
        "generated": datetime.now(timezone.utc).isoformat(),
        "source":    "OpenCelliD (opencellid.org) CC-BY 4.0",
        "notes": (
            "Filtered to Bengaluru bbox, min 2 samples. "
            "Used by static_layers.py for r_coverage edge scoring."
        )
    }

    with open(output_path, "w") as f:
        json.dump(output, f, separators=(",", ":"))  # compact JSON

    size_mb = os.path.getsize(output_path) / 1024 / 1024
    print(f"  Saved {len(towers):,} towers -> {output_path} ({size_mb:.1f} MB)")

    print("\n  Tower breakdown by radio type:")
    for radio, count in sorted(radio_counts.items(), key=lambda x: -x[1]):
        print(f"    {radio:8s}: {count:,}")


def main():
    parser = argparse.ArgumentParser(
        description="Download and process OpenCelliD cell towers for Bengaluru"
    )
    parser.add_argument(
        "--token", required=True,
        help="OpenCelliD API token (from opencellid.org/users/token)"
    )
    parser.add_argument(
        "--output", default="data/blr_cell_towers.json",
        help="Output JSON path (default: data/blr_cell_towers.json)"
    )
    parser.add_argument(
        "--cache-dir", default="data/ocid_cache",
        help="Directory to cache downloaded .gz files"
    )
    parser.add_argument(
        "--skip-download", action="store_true",
        help="Skip download, use cached .gz files in --cache-dir"
    )
    args = parser.parse_args()

    print("=" * 60)
    print("OpenCelliD Cell Tower Processor -- Vigilant Minds V2.7b")
    print("=" * 60)

    os.makedirs(args.cache_dir, exist_ok=True)
    all_towers = []

    for mcc in sorted(INDIA_MCC):
        gz_path = os.path.join(args.cache_dir, f"mcc-{mcc}.csv.gz")

        # Download if needed
        if not args.skip_download or not os.path.exists(gz_path):
            success = download_mcc_file(args.token, mcc, gz_path)
            if not success:
                print(f"  Skipping MCC={mcc}")
                continue
        else:
            print(f"  Using cached file: {gz_path}")

        # Filter for Bengaluru
        print(f"\n  Processing MCC={mcc}...")
        towers = filter_bengaluru_towers(gz_path)
        all_towers.extend(towers)
        print(f"  MCC={mcc}: {len(towers):,} towers added")

    if not all_towers:
        print("\nERROR: No towers found. Check your token and try again.")
        sys.exit(1)

    print(f"\n  Total towers across all MCCs: {len(all_towers):,}")

    # Deduplicate by (lat, lon) -- same tower might appear in both MCC files
    seen = set()
    unique = []
    for t in all_towers:
        key = (t["lat"], t["lon"])
        if key not in seen:
            seen.add(key)
            unique.append(t)
    print(f"  After dedup: {len(unique):,} unique towers")

    print(f"\n  Saving to {args.output}...")
    save_processed(unique, args.output)

    print("\n  DONE. Next step:")
    print("  Run: python src/risk_engine.py  (to rebuild graph with OpenCelliD coverage)")
    print("  Or:  static_layers.py will auto-load data/blr_cell_towers.json if present")


if __name__ == "__main__":
    main()

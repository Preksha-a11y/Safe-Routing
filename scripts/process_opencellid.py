"""
process_opencellid.py -- OpenCelliD Cell Tower Processor (Fixed)
Vigilant Minds V2.7b

Uses OpenCelliD's getInArea API to fetch all cell towers in the
Bengaluru study area. Splits the bbox into tiles of 1000 towers max.

Why tile-based API > bulk download:
  - Bulk download URL changed (returns 404 in 2025+)
  - getInArea API works reliably with pk. tokens
  - Only fetches Bengaluru towers (no 2GB India-wide download)
  - 16-25 API calls total (well within free tier limits)

Usage:
  python scripts/process_opencellid.py --token pk.YOUR_TOKEN

Output:
  data/blr_cell_towers.json  -- loaded by static_layers.py
"""

import os, sys, json, time, argparse
import urllib.request, urllib.parse, urllib.error
from datetime import datetime, timezone

# \u2500\u2500 BENGALURU BOUNDING BOX \u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500
BLR_BBOX = {
    "lat_min": 12.85, "lat_max": 13.10,
    "lon_min": 77.45, "lon_max": 77.75,
}

# Split bbox into tiles — OpenCelliD limit: 4,000,000 m² per tile
# Bengaluru bbox: 0.25° lat x 0.30° lon → each tile must be < 0.017° lat x 0.020° lon
# 16x16 grid gives ~1734m x 2027m ≈ 3.5 km² per tile (safely under limit)
TILE_ROWS = 16   # 16 rows x 16 cols = 256 tiles (~2 min at 0.5s/tile)
TILE_COLS = 16

# API endpoint
OCID_API = "https://opencellid.org/cell/getInArea"


def fetch_tile(token: str, lat_min: float, lon_min: float,
               lat_max: float, lon_max: float,
               tile_id: str = "") -> list:
    """Fetch all cell towers in one bounding box tile."""
    params = {
        "token":  token,
        "BBOX":   f"{lat_min},{lon_min},{lat_max},{lon_max}",
        "format": "json",
        "limit":  1000,
    }
    url = OCID_API + "?" + urllib.parse.urlencode(params)

    try:
        req = urllib.request.Request(
            url, headers={"User-Agent": "VigilantMinds/2.7b research"}
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))

        towers = []
        for cell in data.get("cells", []):
            try:
                towers.append({
                    "lat":     round(float(cell["lat"]), 6),
                    "lon":     round(float(cell["lon"]), 6),
                    "range_m": int(float(cell.get("range", 300))),
                    "radio":   cell.get("radio", ""),
                    "samples": int(cell.get("samples", 1)),
                    "net":     str(cell.get("mnc", "")),
                })
            except (KeyError, ValueError, TypeError):
                continue
        return towers

    except urllib.error.HTTPError as e:
        if e.code == 401:
            print(f"  [Tile {tile_id}] Token invalid (401). Check your token.")
        elif e.code == 429:
            print(f"  [Tile {tile_id}] Rate limited. Waiting 10s...")
            time.sleep(10)
            return fetch_tile(token, lat_min, lon_min, lat_max, lon_max, tile_id)
        else:
            print(f"  [Tile {tile_id}] HTTP {e.code}: {e.reason}")
        return []
    except Exception as e:
        print(f"  [Tile {tile_id}] Error: {e}")
        return []


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--token", required=True)
    parser.add_argument("--output", default="data/blr_cell_towers.json")
    args = parser.parse_args()

    print("=" * 60)
    print("OpenCelliD Cell Tower Fetch -- Vigilant Minds V2.7b")
    print("=" * 60)
    print(f"Study area: Bengaluru ({BLR_BBOX})")
    print(f"Grid: {TILE_ROWS}x{TILE_COLS} = {TILE_ROWS*TILE_COLS} tiles")
    print()

    # Build tile grid
    lat_step = (BLR_BBOX["lat_max"] - BLR_BBOX["lat_min"]) / TILE_ROWS
    lon_step = (BLR_BBOX["lon_max"] - BLR_BBOX["lon_min"]) / TILE_COLS

    all_towers = []
    seen = set()
    total_tiles = TILE_ROWS * TILE_COLS
    tile_num = 0

    for r in range(TILE_ROWS):
        for c in range(TILE_COLS):
            tile_num += 1
            lat0 = BLR_BBOX["lat_min"] + r * lat_step
            lon0 = BLR_BBOX["lon_min"] + c * lon_step
            lat1 = lat0 + lat_step
            lon1 = lon0 + lon_step
            tile_id = f"{tile_num}/{total_tiles}"

            towers = fetch_tile(args.token, lat0, lon0, lat1, lon1, tile_id)

            # Deduplicate by (lat, lon)
            new = 0
            for t in towers:
                key = (t["lat"], t["lon"])
                if key not in seen:
                    seen.add(key)
                    all_towers.append(t)
                    new += 1

            print(f"  Tile {tile_id} ({lat0:.3f},{lon0:.3f})->({lat1:.3f},{lon1:.3f}): "
                  f"{len(towers)} towers ({new} new) | Total: {len(all_towers)}")

            # Polite delay to avoid hammering the API
            time.sleep(0.5)

    print(f"\nTotal unique towers: {len(all_towers)}")

    if not all_towers:
        print("ERROR: No towers fetched. Check token and try again.")
        sys.exit(1)

    # Radio type breakdown
    radio_counts = {}
    for t in all_towers:
        r = t.get("radio", "?")
        radio_counts[r] = radio_counts.get(r, 0) + 1

    print("\nRadio type breakdown:")
    for radio, count in sorted(radio_counts.items(), key=lambda x: -x[1]):
        print(f"  {radio:8s}: {count:,}")

    # Save
    os.makedirs("data", exist_ok=True)
    output = {
        "towers":          all_towers,
        "bbox":            BLR_BBOX,
        "total":           len(all_towers),
        "radio_breakdown": radio_counts,
        "generated":       datetime.now(timezone.utc).isoformat(),
        "source":          "OpenCelliD (opencellid.org) CC-BY 4.0",
        "notes":           "Fetched via getInArea API, 5x5 tile grid, Bengaluru bbox"
    }
    with open(args.output, "w") as f:
        json.dump(output, f, separators=(",", ":"))

    size_kb = os.path.getsize(args.output) / 1024
    print(f"\nSaved -> {args.output} ({size_kb:.0f} KB)")
    print("Done! Next: python src/risk_engine.py to rebuild graph with coverage data.")


if __name__ == "__main__":
    main()

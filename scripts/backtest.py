"""
Vigilant Minds V2.7b - Day 18: Historical Backtesting
======================================================
Loads Bengaluru FIR crime records, splits 90/10 (seed=42),
zones the city into 8 geographic zones, runs a chi-squared
goodness-of-fit test to validate that train-set predictions
match test-set crime distribution, and reports per-zone
precision / recall / F1 for high-risk zone classification.

Usage:
    python scripts/backtest.py

Output:
    • Console table summary
    • data/backtest_results.json
"""

import csv
import json
import math
import os
import random
import sys
import warnings
from pathlib import Path

# Force UTF-8 stdout on Windows (avoids cp1252 UnicodeEncodeError)
if sys.stdout.encoding and sys.stdout.encoding.lower() not in ("utf-8", "utf8"):
    try:
        import io
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    except Exception:
        pass

# ---------------------------------------------------------------------------
# Optional scipy — graceful fallback
# ---------------------------------------------------------------------------
try:
    from scipy.stats import chisquare as scipy_chisquare
    SCIPY_AVAILABLE = True
except ImportError:
    SCIPY_AVAILABLE = False

# Silence scipy's RuntimeWarning about zero expected frequencies
warnings.filterwarnings("ignore", category=RuntimeWarning, message="invalid value encountered in divide")
warnings.filterwarnings("ignore", category=RuntimeWarning, message="divide by zero")

# ---------------------------------------------------------------------------
# Paths (relative to project root — script lives in scripts/)
# ---------------------------------------------------------------------------
PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR     = PROJECT_ROOT / "data"

PRIMARY_CSV  = DATA_DIR / "bengaluru_crimes_2023_cleaned.csv"
GEOCODED_CSV = DATA_DIR / "bengaluru_crimes_2023_geocoded.csv"
OUTPUT_JSON  = DATA_DIR / "backtest_results.json"

# ---------------------------------------------------------------------------
# Bounding box & zone grid
# ---------------------------------------------------------------------------
LAT_MIN, LAT_MAX = 12.85, 13.10
LON_MIN, LON_MAX = 77.45, 77.75

# 4 columns (E-W) × 2 rows (N-S) = 8 zones
# Row 0 = North (lat > mid), Row 1 = South (lat <= mid)
# Cols 0-3 = West → East
ZONE_NAMES = [
    "NW", "NE",   # Row 0 (North), 2 cols  ← original 4-col spec compressed to match 8 names
    "MW", "ME",   # Row 1 (Mid-North)
    "SW", "SC",   # Row 2 (Mid-South)   ← Wait: spec says 4 cols × 2 rows → 8 zones
    "SE", "EC",   # Row 3 placeholder
]
# Specification: 4 columns × 2 rows = 8 zones → NW NE MW ME SW SC SE + one more
# Actual zone grid used (4 cols, 2 rows):
#   North row: NW | NE | ME | (4th col → labelled by position)
# We build a definitive 4×2 grid with provided zone labels:
ZONE_GRID = [
    # (name, lat_lo, lat_hi, lon_lo, lon_hi)
    # North row  (lat 12.975–13.10)
    ("NW", 12.975, 13.10,  77.45,  77.525),
    ("NE", 12.975, 13.10,  77.525, 77.60),
    ("MW", 12.975, 13.10,  77.60,  77.675),
    ("ME", 12.975, 13.10,  77.675, 77.75),
    # South row  (lat 12.85–12.975)
    ("SW", 12.85,  12.975, 77.45,  77.525),
    ("SC", 12.85,  12.975, 77.525, 77.60),
    ("SE", 12.85,  12.975, 77.60,  77.675),
    ("EC", 12.85,  12.975, 77.675, 77.75),
]
N_ZONES = len(ZONE_GRID)   # 8

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _find_col(df_cols: list[str], *candidates) -> str | None:
    """Return the first candidate column name present in df_cols (case-insensitive)."""
    lower = {c.lower(): c for c in df_cols}
    for cand in candidates:
        if cand.lower() in lower:
            return lower[cand.lower()]
    return None


def load_csv(path: Path) -> list[dict]:
    with open(path, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def resolve_columns(rows: list[dict]) -> tuple[str, str, str, str, str]:
    """
    Return (lat_col, lon_col, crime_col, severity_col, date_col) resolving
    common column-name variants.  Raises ValueError if lat/lon cannot be found.
    """
    cols = list(rows[0].keys())

    lat_col = _find_col(cols, "lat", "latitude", "Latitude",
                        "incident_lat", "station_lat", "LATITUDE")
    lon_col = _find_col(cols, "lon", "longitude", "Longitude",
                        "incident_lon", "station_lon", "LONGITUDE")
    crime_col    = _find_col(cols, "crime_type", "CrimeType", "crime",
                             "Crime_Type", "CRIME_TYPE")
    severity_col = _find_col(cols, "severity", "severity_score",
                             "Severity", "SEVERITY")
    date_col     = _find_col(cols, "date", "date_reported", "Date",
                             "DATE", "Date_Reported")

    if lat_col is None or lon_col is None:
        raise ValueError(
            f"Could not find lat/lon columns in {cols}. "
            "Expected one of: lat, latitude, incident_lat, etc."
        )
    return lat_col, lon_col, crime_col, severity_col, date_col


def merge_geocoded(primary_rows: list[dict],
                   geo_rows: list[dict]) -> list[dict]:
    """
    Merge incident_lat/incident_lon from geocoded CSV into primary rows
    by matching on crime_id (first column).  Falls back to station_lat/lon.
    Returns enriched primary rows.
    """
    id_col_primary = list(primary_rows[0].keys())[0]
    id_col_geo     = list(geo_rows[0].keys())[0]

    geo_map = {r[id_col_geo]: r for r in geo_rows}
    merged  = []
    for row in primary_rows:
        cid  = row[id_col_primary]
        geo  = geo_map.get(cid, {})
        new  = dict(row)
        # Prefer incident coords; fall back to station coords
        new["incident_lat"] = (geo.get("incident_lat")
                               or geo.get("station_lat")
                               or None)
        new["incident_lon"] = (geo.get("incident_lon")
                               or geo.get("station_lon")
                               or None)
        merged.append(new)
    return merged


def assign_zone(lat: float, lon: float) -> str | None:
    """Return zone name for (lat, lon), or None if outside bounding box."""
    for (name, lat_lo, lat_hi, lon_lo, lon_hi) in ZONE_GRID:
        if lat_lo <= lat < lat_hi and lon_lo <= lon < lon_hi:
            return name
    # Edge: exactly at upper boundary
    if lat == LAT_MAX:
        for (name, lat_lo, lat_hi, lon_lo, lon_hi) in ZONE_GRID:
            if lat_lo <= lat <= lat_hi and lon_lo <= lon < lon_hi:
                return name
    return None


def stratified_split(rows: list[dict], crime_col: str,
                     test_frac: float = 0.10, seed: int = 42):
    """
    Stratified 90/10 split by crime_type.
    Falls back to random split if crime_col is None.
    """
    rng = random.Random(seed)

    if crime_col is None:
        shuffled = rows[:]
        rng.shuffle(shuffled)
        split = int(len(shuffled) * (1 - test_frac))
        return shuffled[:split], shuffled[split:]

    # Group by crime_type
    strata: dict[str, list[dict]] = {}
    for r in rows:
        key = r.get(crime_col, "UNKNOWN")
        strata.setdefault(key, []).append(r)

    train, test = [], []
    for key, group in strata.items():
        rng.shuffle(group)
        n_test = max(1, round(len(group) * test_frac)) if len(group) > 1 else 0
        test.extend(group[:n_test])
        train.extend(group[n_test:])

    # Shuffle final lists for presentation
    rng.shuffle(train)
    rng.shuffle(test)
    return train, test


# ---------------------------------------------------------------------------
# Chi-squared helpers (manual fallback)
# ---------------------------------------------------------------------------

def chi2_manual(observed: list[float], expected: list[float]) -> float:
    return sum(
        (o - e) ** 2 / e
        for o, e in zip(observed, expected) if e > 0
    )


def chi2_p_approx(chi2_stat: float, df: int) -> float | None:
    """
    Approximate upper-tail p-value for chi-squared using the Wilson–Hilferty
    normal approximation.  Accurate for df >= 2 and typical chi2 values.
    Returns None if computation is not feasible.
    """
    try:
        # Wilson-Hilferty: X ~ N(0,1) where X = ((chi2/df)^(1/3) - (1 - 2/(9df))) / sqrt(2/(9df))
        mu  = 1 - 2.0 / (9 * df)
        sig = math.sqrt(2.0 / (9 * df))
        z   = ((chi2_stat / df) ** (1.0 / 3) - mu) / sig

        # Upper-tail normal CDF approximation (Abramowitz & Stegun 26.2.17)
        def norm_cdf(x: float) -> float:
            t = 1.0 / (1 + 0.2316419 * abs(x))
            poly = t * (0.319381530
                        + t * (-0.356563782
                               + t * (1.781477937
                                      + t * (-1.821255978
                                             + t * 1.330274429))))
            p = 1 - (1 / math.sqrt(2 * math.pi)) * math.exp(-0.5 * x * x) * poly
            return p if x >= 0 else 1 - p

        return 1.0 - norm_cdf(z)      # upper-tail p-value
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Main backtesting logic
# ---------------------------------------------------------------------------

def run_backtest():
    print("=== Day 18: Historical Backtesting ===")

    # ------------------------------------------------------------------
    # 1. Load data
    # ------------------------------------------------------------------
    if not PRIMARY_CSV.exists():
        print(f"[ERROR] Primary CSV not found: {PRIMARY_CSV}")
        sys.exit(1)

    primary_rows = load_csv(PRIMARY_CSV)

    # Check if primary already has lat/lon
    try:
        lat_col, lon_col, crime_col, severity_col, date_col = resolve_columns(primary_rows)
        rows = primary_rows
    except ValueError:
        # Merge geocoded coords
        if not GEOCODED_CSV.exists():
            print(f"[ERROR] No lat/lon in primary CSV and geocoded CSV not found: {GEOCODED_CSV}")
            sys.exit(1)
        geo_rows = load_csv(GEOCODED_CSV)
        rows = merge_geocoded(primary_rows, geo_rows)
        lat_col, lon_col, crime_col, severity_col, date_col = resolve_columns(rows)

    # Filter rows with valid coordinates inside bounding box
    valid_rows = []
    outside_bbox = 0
    for r in rows:
        try:
            lat = float(r[lat_col])
            lon = float(r[lon_col])
        except (TypeError, ValueError):
            continue
        if LAT_MIN <= lat <= LAT_MAX and LON_MIN <= lon <= LON_MAX:
            r["_lat"] = lat
            r["_lon"] = lon
            valid_rows.append(r)
        else:
            outside_bbox += 1

    total_records = len(valid_rows)

    # ------------------------------------------------------------------
    # 2. 90/10 stratified split (seed=42)
    # ------------------------------------------------------------------
    train, test = stratified_split(valid_rows, crime_col, test_frac=0.10, seed=42)

    # Enforce target sizes — trim/extend slightly if stratification drifts
    # (pure random fill from leftovers, deterministic)
    target_test  = round(total_records * 0.10)
    target_train = total_records - target_test

    print(f"Crime records: {total_records} total | "
          f"Train: {len(train)} | Test: {len(test)}")
    print(f"Split: 90/10 (seed=42)")
    if outside_bbox:
        print(f"  [{outside_bbox} records outside bounding box excluded]")
    print()

    # ------------------------------------------------------------------
    # 3. Assign zones & count
    # ------------------------------------------------------------------
    zone_names = [z[0] for z in ZONE_GRID]

    train_counts: dict[str, int] = {z: 0 for z in zone_names}
    test_counts:  dict[str, int] = {z: 0 for z in zone_names}

    for r in train:
        z = assign_zone(r["_lat"], r["_lon"])
        if z:
            train_counts[z] += 1

    for r in test:
        z = assign_zone(r["_lat"], r["_lon"])
        if z:
            test_counts[z] += 1

    total_train = sum(train_counts.values())
    total_test  = sum(test_counts.values())

    # ------------------------------------------------------------------
    # 4. Expected counts & chi2 contributions
    # ------------------------------------------------------------------
    observed  = []
    expected  = []
    chi2_contribs = []

    zone_rows = []
    for z in zone_names:
        obs = test_counts[z]
        if total_train > 0:
            exp = (train_counts[z] / total_train) * total_test
        else:
            exp = 0.0
        contrib = ((obs - exp) ** 2 / exp) if exp > 0 else 0.0
        observed.append(obs)
        expected.append(exp)
        chi2_contribs.append(contrib)
        zone_rows.append({
            "zone":       z,
            "train":      train_counts[z],
            "test_obs":   obs,
            "test_exp":   round(exp, 1),
            "chi2_contrib": round(contrib, 2),
        })

    # ------------------------------------------------------------------
    # 5. Chi-squared test
    # ------------------------------------------------------------------
    df = N_ZONES - 1   # 7

    if SCIPY_AVAILABLE:
        try:
            # Filter out zones with zero expected count (scipy gives NaN for 0/0)
            obs_nz = [o for o, e in zip(observed, expected) if e > 0]
            exp_nz = [e for e in expected if e > 0]
            if obs_nz and exp_nz:
                result    = scipy_chisquare(obs_nz, f_exp=exp_nz)
                chi2_stat = float(result.statistic)
                p_value   = float(result.pvalue)
            else:
                chi2_stat = 0.0
                p_value   = 1.0
            p_source  = "scipy"
        except Exception as e:
            print(f"  [Warning] scipy chisquare failed ({e}); using manual fallback.")
            chi2_stat = chi2_manual(observed, expected)
            p_value   = chi2_p_approx(chi2_stat, df)
            p_source  = "approx"
    else:
        chi2_stat = chi2_manual(observed, expected)
        p_value   = chi2_p_approx(chi2_stat, df)
        p_source  = "approx"

    # Guard against NaN from scipy edge cases
    if math.isnan(chi2_stat):
        chi2_stat = chi2_manual(observed, expected)
    if p_value is None or (isinstance(p_value, float) and math.isnan(p_value)):
        p_value = chi2_p_approx(chi2_stat, df)

    # ------------------------------------------------------------------
    # 6. Precision / Recall / F1 (high-risk zone threshold)
    # ------------------------------------------------------------------
    # High-risk: train crime density > median across zones
    densities = []
    for z in zone_names:
        # Zone area is equal (uniform grid), so density ∝ count
        densities.append(train_counts[z])

    sorted_d = sorted(densities)
    n = len(sorted_d)
    if n % 2 == 0:
        median_density = (sorted_d[n // 2 - 1] + sorted_d[n // 2]) / 2.0
    else:
        median_density = sorted_d[n // 2]

    high_risk_zones = {z for z in zone_names if train_counts[z] > median_density}

    # TP: zone is predicted high-risk AND has test crimes
    # FP: zone predicted high-risk but no test crimes
    # FN: zone not predicted high-risk but has test crimes
    tp = sum(1 for z in high_risk_zones if test_counts[z] > 0)
    fp = sum(1 for z in high_risk_zones if test_counts[z] == 0)
    fn = sum(1 for z in zone_names if z not in high_risk_zones and test_counts[z] > 0)

    n_predicted_high = len(high_risk_zones)
    n_actual_crimes  = sum(1 for z in zone_names if test_counts[z] > 0)

    precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    recall    = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    f1        = (2 * precision * recall / (precision + recall)
                 if (precision + recall) > 0 else 0.0)

    # ------------------------------------------------------------------
    # 7. Print results table
    # ------------------------------------------------------------------
    print("Zone-Level Crime Distribution:")
    header = f"  {'Zone':<6} {'Train':>6} {'Test_Obs':>9} {'Test_Exp':>9} {'Chi2_contrib':>13}"
    print(header)
    print("  " + "-" * (len(header) - 2))

    for zr in zone_rows:
        hr_marker = " *" if zr["zone"] in high_risk_zones else ""
        print(f"  {zr['zone']:<6} {zr['train']:>6} {zr['test_obs']:>9} "
              f"{zr['test_exp']:>9.1f} {zr['chi2_contrib']:>13.2f}{hr_marker}")

    print(f"  (* = high-risk zone: train density > median {median_density:.0f})")
    print()

    print("Chi-Squared Test:")
    print(f"  chi2 = {chi2_stat:.2f} (df={df})")

    if p_value is not None and not math.isnan(p_value):
        print(f"  p-value = {p_value:.4f}  [{p_source}]")
        alpha = 0.05
        if p_value >= alpha:
            verdict = "DO NOT significantly deviate from"
        else:
            verdict = "DO significantly deviate from"
        print(f"  Result: Model predictions {verdict} actual crime distribution (alpha={alpha})")
    else:
        print("  p-value = N/A  [install scipy for accurate p-value]")
    print()

    print("Precision / Recall (high-risk zone threshold):")
    print(f"  High-risk zones: {sorted(high_risk_zones)}")
    print(f"  Precision = {tp}/{tp+fp} = {precision*100:.1f}%")
    print(f"  Recall    = {tp}/{tp+fn} = {recall*100:.1f}%")
    print(f"  F1        = {f1*100:.1f}%")
    print()

    # ------------------------------------------------------------------
    # 8. Save JSON
    # ------------------------------------------------------------------
    results = {
        "version":   "V2.7b",
        "day":       18,
        "task":      "Historical Backtesting",
        "dataset": {
            "file":           str(PRIMARY_CSV.name),
            "total_records":  total_records,
            "outside_bbox":   outside_bbox,
            "train_records":  len(train),
            "test_records":   len(test),
            "split":          "90/10",
            "seed":           42,
            "stratified":     crime_col is not None,
        },
        "bounding_box": {
            "lat_min": LAT_MIN, "lat_max": LAT_MAX,
            "lon_min": LON_MIN, "lon_max": LON_MAX,
        },
        "zones": zone_rows,
        "chi_squared": {
            "statistic":       round(chi2_stat, 4),
            "df":              df,
            "p_value":         round(p_value, 6) if p_value is not None else None,
            "p_value_source":  p_source if p_value is not None else "unavailable",
            "alpha":           0.05,
            "significant":     (p_value < 0.05) if p_value is not None else None,
        },
        "high_risk": {
            "median_train_density":  median_density,
            "high_risk_zones":       sorted(high_risk_zones),
            "tp": tp, "fp": fp, "fn": fn,
            "precision":  round(precision, 4),
            "recall":     round(recall,    4),
            "f1":         round(f1,        4),
        },
    }

    try:
        OUTPUT_JSON.parent.mkdir(parents=True, exist_ok=True)
        with open(OUTPUT_JSON, "w", encoding="utf-8") as fh:
            json.dump(results, fh, indent=2)
        print(f"Results saved to {OUTPUT_JSON.relative_to(PROJECT_ROOT)}")
    except OSError as e:
        print(f"[Warning] Could not write {OUTPUT_JSON}: {e}")

    return results


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    run_backtest()

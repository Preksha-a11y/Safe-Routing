#!/usr/bin/env python3
"""
rename_night_results.py — Archive pre-fix night results
========================================================
Renames existing tsa_live_results_night*.json files to
*_before_fix.json so post-fix evaluation results are clean.

Usage:
    python scripts/rename_night_results.py           # dry-run (preview)
    python scripts/rename_night_results.py --apply   # actually rename
"""
import os
import sys
import glob

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(_ROOT, "data")

def main():
    apply = "--apply" in sys.argv
    pattern = os.path.join(DATA_DIR, "tsa_live_results_night*.json")
    files = sorted(glob.glob(pattern))

    if not files:
        print("No night result files found to rename.")
        return

    for fpath in files:
        base = os.path.basename(fpath)
        name, ext = os.path.splitext(base)
        # Skip files already renamed
        if name.endswith("_before_fix"):
            continue
        new_name = f"{name}_before_fix{ext}"
        new_path = os.path.join(DATA_DIR, new_name)
        if apply:
            os.rename(fpath, new_path)
            print(f"  ✓ {base} → {new_name}")
        else:
            print(f"  [dry-run] {base} → {new_name}")

    if not apply:
        print("\nRe-run with --apply to actually rename files.")
    else:
        print(f"\nDone. {len(files)} file(s) archived.")


if __name__ == "__main__":
    main()

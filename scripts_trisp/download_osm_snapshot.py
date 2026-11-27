"""
download_osm_snapshot.py
========================
Downloads the official historical Geofabrik snapshot:
southern-zone-261001.osm.pbf (October 1, 2026)

Verifies checksums and logs full provenance metadata.
"""

import os
import sys
import hashlib
import json
import time
import requests

PBF_URL = "https://download.geofabrik.de/asia/india/southern-zone/southern-zone-261001.osm.pbf"
MD5_URL = "https://download.geofabrik.de/asia/india/southern-zone/southern-zone-261001.osm.pbf.md5"
EXPECTED_MD5 = "ee478a7d5581b887625f8fc792c23fd4"
DEST_FILE = "data/southern-zone-261001.osm.pbf"
PROVENANCE_FILE = "data/osm_source_provenance.json"

def download_file(url, dest_path, chunk_size=1024*1024*4): # 4MB chunks
    os.makedirs(os.path.dirname(dest_path), exist_ok=True)
    temp_path = dest_path + ".tmp"
    
    headers = {"User-Agent": "TRISP-Research/1.0 (Bengaluru Historical Reconstruction)"}
    print(f"Connecting to {url}...")
    
    # Check existing partial download
    start_byte = 0
    if os.path.exists(temp_path):
        start_byte = os.path.getsize(temp_path)
        if start_byte > 0:
            headers["Range"] = f"bytes={start_byte}-"
            print(f"Resuming download from byte {start_byte} ({start_byte / (1024*1024):.2f} MB)...")
            
    mode = "ab" if start_byte > 0 else "wb"
    response = requests.get(url, stream=True, headers=headers, timeout=60)
    
    if response.status_code == 416: # Range not satisfiable, start over
        start_byte = 0
        mode = "wb"
        headers.pop("Range", None)
        response = requests.get(url, stream=True, headers=headers, timeout=60)
        
    response.raise_for_status()
    total_length = response.headers.get("content-length")
    if total_length is not None:
        total_length = int(total_length) + start_byte
        
    downloaded = start_byte
    t0 = time.time()
    last_log = t0
    
    with open(temp_path, mode) as f:
        for chunk in response.iter_content(chunk_size=chunk_size):
            if chunk:
                f.write(chunk)
                downloaded += len(chunk)
                now = time.time()
                if now - last_log > 10.0: # log every 10 seconds
                    elapsed = now - t0
                    speed = (downloaded - start_byte) / (1024 * 1024) / max(elapsed, 0.001)
                    pct = (downloaded / total_length * 100) if total_length else 0
                    print(f"Downloaded: {downloaded / (1024*1024):.1f} MB / {total_length / (1024*1024):.1f} MB ({pct:.1f}%) at {speed:.2f} MB/s")
                    last_log = now
                    
    print(f"Download complete: {downloaded / (1024*1024):.2f} MB total.")
    if os.path.exists(dest_path):
        os.remove(dest_path)
    os.rename(temp_path, dest_path)
    return dest_path

def compute_checksums(file_path):
    print("Computing SHA-256 and MD5 checksums...")
    md5_hash = hashlib.md5()
    sha256_hash = hashlib.sha256()
    with open(file_path, "rb") as f:
        for chunk in iter(lambda: f.read(1024*1024*4), b""):
            md5_hash.update(chunk)
            sha256_hash.update(chunk)
    return md5_hash.hexdigest(), sha256_hash.hexdigest()

def main():
    print("=== TRISP Historical OSM Data Acquisition ===")
    t_start = time.time()
    
    # Check if file already exists and is valid
    if os.path.exists(DEST_FILE):
        print(f"Found existing file at {DEST_FILE}. Verifying checksum...")
        md5_val, sha256_val = compute_checksums(DEST_FILE)
        if md5_val == EXPECTED_MD5:
            print("Existing file is valid and matches expected MD5!")
        else:
            print(f"Checksum mismatch (got {md5_val}, expected {EXPECTED_MD5}). Re-downloading...")
            download_file(PBF_URL, DEST_FILE)
            md5_val, sha256_val = compute_checksums(DEST_FILE)
    else:
        download_file(PBF_URL, DEST_FILE)
        md5_val, sha256_val = compute_checksums(DEST_FILE)
        
    print(f"Computed MD5:    {md5_val}")
    print(f"Expected MD5:    {EXPECTED_MD5}")
    print(f"Computed SHA256: {sha256_val}")
    
    if md5_val != EXPECTED_MD5:
        raise ValueError(f"MD5 verification failed! Expected {EXPECTED_MD5}, got {md5_val}")
        
    provenance = {
        "status": "verified",
        "file_name": os.path.basename(DEST_FILE),
        "source_url": PBF_URL,
        "md5_url": MD5_URL,
        "snapshot_date": "2026-10-01",
        "download_date": time.strftime("%Y-%m-%d %H:%M:%SZ", time.gmtime()),
        "file_size_bytes": os.path.getsize(DEST_FILE),
        "md5": md5_val,
        "sha256": sha256_val,
        "alignment_notes": "Matches October 2026 live evaluation benchmark (last_rebuild.json ref_date 2026-10-20)."
    }
    
    with open(PROVENANCE_FILE, "w") as f:
        json.dump(provenance, f, indent=2)
        
    print(f"Provenance recorded in {PROVENANCE_FILE}")
    print(f"Total time: {time.time() - t_start:.1f} s")

if __name__ == "__main__":
    main()

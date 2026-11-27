import zipfile
import os

desktop = r"C:\Users\mmddf\Desktop"
zips = [os.path.join(desktop, f) for f in ["Safe-Routing.zip", "Safe-Routing (2).zip"]]

for zpath in zips:
    if os.path.exists(zpath):
        print(f"\n--- Checking {zpath} (Size: {os.path.getsize(zpath) / (1024*1024):.2f} MB) ---")
        try:
            with zipfile.ZipFile(zpath, 'r') as zf:
                files = zf.namelist()
                print(f"Total files in zip: {len(files)}")
                matches = [f for f in files if any(ext in f.lower() for ext in [".graphml", ".pbf", ".gpickle", ".pkl", "bengaluru_network"])]
                print(f"Graph/PBF matches ({len(matches)}):")
                for m in matches:
                    info = zf.getinfo(m)
                    print(f"  {m} ({info.file_size / (1024*1024):.2f} MB)")
        except Exception as e:
            print("Error reading zip:", e)

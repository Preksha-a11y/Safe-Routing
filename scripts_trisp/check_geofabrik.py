import urllib.request
import re

url = "https://download.geofabrik.de/asia/india/"
req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
try:
    with urllib.request.urlopen(req, timeout=15) as resp:
        html = resp.read().decode("utf-8")
        files = re.findall(r'href="([^"]+\.osm\.pbf)"', html)
        print("PBF files found on Geofabrik India:")
        for f in sorted(set(files)):
            if "southern" in f.lower() or "india" in f.lower():
                print(" ", f)
        print("\nAll southern entries:")
        for line in html.splitlines():
            if "southern" in line.lower():
                print(" ", line.strip())
except Exception as e:
    print("Error querying Geofabrik:", e)

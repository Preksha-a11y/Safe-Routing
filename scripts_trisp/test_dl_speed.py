import requests
import time

url = "https://download.geofabrik.de/asia/india/southern-zone/southern-zone-261001.osm.pbf"
headers = {"Range": "bytes=0-5242880"}  # 5 MB
t0 = time.time()
resp = requests.get(url, headers=headers)
elapsed = time.time() - t0
print(f"Downloaded {len(resp.content)/(1024*1024):.2f} MB in {elapsed:.2f} s ({len(resp.content)/(1024*1024)/elapsed:.2f} MB/s)")

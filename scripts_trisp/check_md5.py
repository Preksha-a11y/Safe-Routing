import requests

url = "https://download.geofabrik.de/asia/india/southern-zone/southern-zone-261001.osm.pbf.md5"
resp = requests.get(url)
print("Status:", resp.status_code)
print("MD5 file content:", resp.text.strip())

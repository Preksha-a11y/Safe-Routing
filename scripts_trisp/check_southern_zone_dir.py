import requests
import re

url = "https://download.geofabrik.de/asia/india/southern-zone/"
resp = requests.get(url)
print("Status:", resp.status_code)
links = re.findall(r'href="([^"]+)"', resp.text)
for link in links:
    if "pbf" in link:
        print("Link:", link)

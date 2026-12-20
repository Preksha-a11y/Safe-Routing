import requests

url = "https://download.geofabrik.de/asia/india/southern-zone/southern-zone-260101.osm.pbf"
resp = requests.head(url, allow_redirects=True)
print("URL:", resp.url)
print("Status:", resp.status_code)
if resp.headers.get("content-length"):
    size_mb = int(resp.headers.get("content-length")) / (1024 * 1024)
    print(f"Size: {size_mb:.2f} MB")
print("Last-Modified:", resp.headers.get("last-modified"))
print("MD5 available:", resp.status_code == 200)

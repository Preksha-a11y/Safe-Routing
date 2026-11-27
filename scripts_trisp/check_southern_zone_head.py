import requests

url = "https://download.geofabrik.de/asia/india/southern-zone/southern-zone-latest.osm.pbf"
resp = requests.head(url, allow_redirects=True)
print("Final URL:", resp.url)
print("Status:", resp.status_code)
print("Content-Length:", resp.headers.get("content-length"))
if resp.headers.get("content-length"):
    size_mb = int(resp.headers.get("content-length")) / (1024 * 1024)
    print(f"Size: {size_mb:.2f} MB")
print("Last-Modified:", resp.headers.get("last-modified"))
print("ETag:", resp.headers.get("etag"))

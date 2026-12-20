import requests

overpass_url = "https://overpass.kumi.systems/api/interpreter"
headers = {"User-Agent": "SafeRoutingResearch/1.0 (Academic Research; contact@research.edu)"}

query = """
[out:json][timeout:25][date:"2026-06-15T00:00:00Z"];
node(13381213907);
out meta;
"""

try:
    resp = requests.post(overpass_url, data={"data": query}, headers=headers, timeout=30)
    print("Status:", resp.status_code)
    if resp.status_code == 200:
        data = resp.json()
        print("Elements returned:", len(data.get("elements", [])))
        if data.get("elements"):
            print("Element:", data["elements"][0])
    else:
        print("Response:", resp.text[:300])
except Exception as e:
    print("Error:", e)

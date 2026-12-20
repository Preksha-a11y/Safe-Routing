import requests

node_id = 13381213907
url = f"https://api.openstreetmap.org/api/0.6/node/{node_id}.json"
resp = requests.get(url)
print("Status:", resp.status_code)
if resp.status_code == 200:
    data = resp.json()
    print("Node info:", data)
else:
    print("Response text:", resp.text[:200])

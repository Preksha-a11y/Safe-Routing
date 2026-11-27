import json
import requests

with open("data/eval_od_pairs.json", "r") as f:
    od_data = json.load(f)

nodes = sorted(list({item["src_node"] for item in od_data} | {item["tgt_node"] for item in od_data}))

node_details = []
batch_size = 50
for i in range(0, len(nodes), batch_size):
    batch = nodes[i:i+batch_size]
    url = f"https://api.openstreetmap.org/api/0.6/nodes.json?nodes={','.join(batch)}"
    resp = requests.get(url)
    if resp.status_code == 200:
        data = resp.json()
        for elem in data.get("elements", []):
            node_details.append({
                "id": str(elem["id"]),
                "version": elem.get("version"),
                "timestamp": elem.get("timestamp"),
                "lat": elem.get("lat"),
                "lon": elem.get("lon"),
            })

node_details.sort(key=lambda x: x["timestamp"])
print("Top 5 newest nodes:")
for n in node_details[-10:]:
    print(f"  ID {n['id']}: version={n['version']}, timestamp={n['timestamp']}, lat={n['lat']}, lon={n['lon']}")

post_june = [n for n in node_details if n["timestamp"] > "2026-06-15T00:00:00Z"]
print(f"\nNodes modified/created after 2026-06-15: {len(post_june)}")
for n in post_june:
    print(f"  ID {n['id']}: v{n['version']} at {n['timestamp']}")

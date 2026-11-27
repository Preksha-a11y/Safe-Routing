import json
import requests

with open("data/eval_od_pairs.json", "r") as f:
    od_data = json.load(f)

nodes = set()
for item in od_data:
    nodes.add(item["src_node"])
    nodes.add(item["tgt_node"])

nodes = sorted(list(nodes))
print(f"Total unique OD nodes: {len(nodes)}")

# Check in batches of 50 via OSM multi-node API
# e.g. https://api.openstreetmap.org/api/0.6/nodes?nodes=id1,id2,...
timestamps = []
versions = []
missing = []

batch_size = 50
for i in range(0, len(nodes), batch_size):
    batch = nodes[i:i+batch_size]
    url = f"https://api.openstreetmap.org/api/0.6/nodes.json?nodes={','.join(batch)}"
    resp = requests.get(url)
    if resp.status_code == 200:
        data = resp.json()
        found_ids = set()
        for elem in data.get("elements", []):
            found_ids.add(str(elem["id"]))
            timestamps.append(elem.get("timestamp"))
            versions.append(elem.get("version"))
        for nid in batch:
            if nid not in found_ids:
                missing.append(nid)
    else:
        print(f"Batch {i} failed: {resp.status_code}")

print(f"Nodes found in live OSM: {len(timestamps)} / {len(nodes)}")
print(f"Missing nodes: {missing}")
if timestamps:
    sorted_ts = sorted(timestamps)
    print(f"Earliest creation/update: {sorted_ts[0]}")
    print(f"Latest creation/update: {sorted_ts[-1]}")
    versions_gt1 = [v for v in versions if v > 1]
    print(f"Nodes with version > 1: {len(versions_gt1)} of {len(versions)}")

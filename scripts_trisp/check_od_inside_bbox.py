import json

with open("data/eval_od_pairs.json", "r") as f:
    od_pairs = json.load(f)

bbox = (12.85, 77.48, 13.08, 77.72)
s, w, n, e = bbox

all_inside = True
for i, item in enumerate(od_pairs):
    slat, slon = item["src_lat"], item["src_lon"]
    tlat, tlon = item["tgt_lat"], item["tgt_lon"]
    if not (s <= slat <= n and w <= slon <= e):
        print(f"src outside: {item['src_node']} at {slat}, {slon}")
        all_inside = False
    if not (s <= tlat <= n and w <= tlon <= e):
        print(f"tgt outside: {item['tgt_node']} at {tlat}, {tlon}")
        all_inside = False

print(f"All 100 OD nodes inside (12.85, 77.48, 13.08, 77.72)? {all_inside}")

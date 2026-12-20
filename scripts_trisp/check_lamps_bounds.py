import json

with open("data/bengaluru_street_lamps.json", "r") as f:
    lamps = json.load(f)

lats = [lamp["lat"] for lamp in lamps if "lat" in lamp]
lons = [lamp["lon"] for lamp in lamps if "lon" in lamp]

print(f"Street lamps count: {len(lamps)}")
print(f"Lamps Lat min: {min(lats):.4f}, max: {max(lats):.4f}")
print(f"Lamps Lon min: {min(lons):.4f}, max: {max(lons):.4f}")

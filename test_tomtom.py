import sys, os
sys.path.insert(0, "src")

TOMTOM_KEY = "fvhM2xkoV2O72XdDajwWtIRhDhHXd76W"

from dynamic_factors import fetch_traffic_tomtom

print("Testing TomTom Traffic Flow API (1 call)...")
print("Location: Bengaluru city centre (MG Road area)")
print()

result = fetch_traffic_tomtom(lat=12.9716, lon=77.5946, api_key=TOMTOM_KEY)

if result:
    print("LIVE Bengaluru Traffic RIGHT NOW:")
    print(f"  Current speed   : {result['current_speed']} km/h")
    print(f"  Free-flow speed : {result['free_flow_speed']} km/h")
    print(f"  Congestion      : {result['traffic_label']}")
    print(f"  traffic_mult    : {result['traffic_mult']}  (1.0=clear, 2.0=gridlock)")
    print(f"  Confidence      : {result['confidence']}")
    print(f"  Source          : {result['source']}")
    print()
    pct = round((1 - result['current_speed'] / max(result['free_flow_speed'], 1)) * 100, 1)
    print(f"  Roads are {pct}% slower than normal right now")
    print()
    print("TomTom key ACTIVE! Total API calls made: 1")
else:
    print("Key not active yet or Traffic Flow API not enabled.")
    print("Check TomTom dashboard: both 'Traffic API' and 'Traffic Flow API' must be checked.")

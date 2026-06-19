import os, sys
os.environ["OWM_API_KEY"] = "b39f422f6d5be852e06b26a326df2116"
sys.path.insert(0, "src")

from dynamic_factors import fetch_weather_risk

# ONE single API call to verify key works
result = fetch_weather_risk(lat=12.9716, lon=77.5946,
                            api_key="b39f422f6d5be852e06b26a326df2116")

print("Live Bengaluru Weather (1 API call):")
print(f"  Condition  : {result['weather_desc']}")
print(f"  r_weather  : {result['r_weather']}  (0.0=safe, 1.0=dangerous)")
print(f"  Source     : {result['source']}")   # fixed key name
print(f"  Temp       : {result.get('temp_c', 'N/A')} C")
print(f"  Rain mm/h  : {result.get('rain_mm_h', 0.0)}")

if result["source"] == "live_owm":
    print()
    print("API key ACTIVE and working!")
else:
    print()
    print("NOTE: API key not active yet.")
    print("OWM new keys take 1-2 hours to activate.")
    print("The system falls back to clear (r=0.0) until activated.")
    print("Re-run this script after ~2 hours to confirm.")

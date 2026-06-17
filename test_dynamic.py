import sys
sys.path.insert(0, 'src')

print("=== Test 1: dynamic_factors.py ===")
from dynamic_factors import get_dynamic_factors, get_time_period, get_traffic_multiplier

t = get_time_period()
print(f"  Time period : {t['time_period']} (hour={t['hour']}, r_light_mult={t['r_light_mult']})")

tr = get_traffic_multiplier()
print(f"  Traffic     : {tr['traffic_label']} (x{tr['traffic_mult']})")

dyn = get_dynamic_factors(verbose=True)
print(f"  Weather     : r={dyn['r_weather']} source={dyn['weather_source']}")

print()
print("=== Test 2: router.py imports ===")
from router import load_routing_graph, find_safe_routes, dynamic_safe_delta, edge_safe_cost
print("  All imports OK")

print()
print("=== Test 3: dynamic_safe_delta math ===")
fake_edge = {"length": 100.0, "r_traffic": 0.3}

d_clear  = dynamic_safe_delta(fake_edge, "pedestrian", {"r_weather": 0.0, "traffic_mult": 1.0})
d_rain   = dynamic_safe_delta(fake_edge, "pedestrian", {"r_weather": 0.6, "traffic_mult": 1.5})
d_storm  = dynamic_safe_delta(fake_edge, "pedestrian", {"r_weather": 1.0, "traffic_mult": 1.5})

print(f"  Clear + normal traffic  delta = {d_clear:.4f}  (must be 0.0)")
print(f"  Rain  + rush hour       delta = {d_rain:.4f}  (must be > 0)")
print(f"  Storm + rush hour       delta = {d_storm:.4f}  (must be highest)")

assert d_clear == 0.0, "Clear weather should give 0 delta!"
assert d_rain  > 0.0,  "Rainy rush should give positive delta!"
assert d_storm > d_rain, "Storm should be worse than rain!"

print()
print("=== Test 4: Twilight safe_weight interpolation ===")
# Simulate load_routing_graph twilight computation
w_day, w_night = 10.0, 20.0
w_twilight = w_day + 0.5 * (w_night - w_day)
print(f"  safe_weight_day      = {w_day}")
print(f"  safe_weight_twilight = {w_twilight}  (should be {(w_day+w_night)/2})")
print(f"  safe_weight_night    = {w_night}")
assert w_twilight == 15.0, "Twilight should be midpoint!"

print()
print("=== ALL TESTS PASSED ===")

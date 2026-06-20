import json, sys
sys.stdout.reconfigure(encoding='utf-8')

with open('data/tsa_evaluation_results.json') as f:
    data = json.load(f)

print(f"Total queries loaded: {len(data)}")
if data:
    print(f"First query_id: {data[0]['query_id']}")
    print(f"Last query_id:  {data[-1]['query_id']}")

def mean(xs): return sum(xs)/len(xs) if xs else 0.0

if len(data) < 50:
    print("[WARNING] Only", len(data), "queries -- need at least 50 for statistical tests")
    sys.exit(1)

# TOD breakdown
print()
print(f"{'TOD':<10} {'n':>4}  {'NAMOA*_gain':>13}  {'TSA_gain':>10}  {'TSA_vs_NAMOA':>14}  {'Fallbacks':>10}  {'Avg_sigma':>10}")
print("-"*75)
for tod_name in ['day', 'twilight', 'night']:
    rows = [r for r in data if r['tod'] == tod_name]
    if not rows: continue
    ng = [r['namoa_gain_pct'] for r in rows]
    tg = [r['tsa_gain_pct'] for r in rows]
    vn = [r['tsa_vs_namoa_pct'] for r in rows]
    sig = [r['sigma'] for r in rows]
    fbs = sum(1 for r in rows if r['fallback_triggered'])
    print(f"{tod_name.upper():<10} {len(rows):>4}  {mean(ng):>+12.3f}%  {mean(tg):>+9.3f}%  {mean(vn):>+13.3f}%  {fbs:>6}/{len(rows)}   {mean(sig):>9.3f}")

print("-"*75)
all_ng = [r['namoa_gain_pct'] for r in data]
all_tg = [r['tsa_gain_pct'] for r in data]
all_vn = [r['tsa_vs_namoa_pct'] for r in data]
all_fb = sum(1 for r in data if r['fallback_triggered'])
all_sg = [r['sigma'] for r in data]
print(f"{'OVERALL':<10} {len(data):>4}  {mean(all_ng):>+12.3f}%  {mean(all_tg):>+9.3f}%  {mean(all_vn):>+13.3f}%  {all_fb:>6}/{len(data)}   {mean(all_sg):>9.3f}")

print()
print("By mode:")
for m in ['pedestrian', 'twowheeler', 'auto', 'car']:
    rows = [r for r in data if r['mode'] == m]
    ng = [r['namoa_gain_pct'] for r in rows]
    tg = [r['tsa_gain_pct'] for r in rows]
    if rows:
        print(f"  {m:<14}: NAMOA* {mean(ng):+.3f}% | TSA {mean(tg):+.3f}%")

print()
lat_n = [r['namoa_latency_s'] for r in data]
lat_t = [r['tsa_latency_s'] for r in data]
lat_t_sorted = sorted(lat_t)
p99_idx = int(len(lat_t_sorted)*0.99)
print(f"Avg latency:   NAMOA* = {mean(lat_n):.3f}s | TSA = {mean(lat_t):.3f}s (overhead: +{mean(lat_t)-mean(lat_n):.3f}s)")
print(f"p99 TSA latency: {lat_t_sorted[p99_idx]:.3f}s")

max_gain = max(data, key=lambda r: r['tsa_gain_pct'])
print(f"Max TSA gain single query: {max_gain['tsa_gain_pct']:+.3f}% (mode={max_gain['mode']}, tod={max_gain['tod']})")

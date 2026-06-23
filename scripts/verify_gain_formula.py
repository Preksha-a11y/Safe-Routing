import sys, json
sys.stdout.reconfigure(encoding='utf-8')

d = json.load(open('data/evaluation_results.json'))
r = d[0]

print('=== Gain Formula Verification ===')
print()
print('Keys with gain:', [k for k in r if 'gain' in k])
print()

b1     = r['b1_safety_cost']
namoa  = r['namoa_safest_cost']
b1n    = r['b1_safety_cost_norm']
namoaN = r['namoa_safest_cost_norm']
stored = r['safety_gain_pct']

print(f'b1_cost  = {b1}')
print(f'namoa_cost = {namoa}')
print(f'b1_norm  = {b1n}')
print(f'namoa_norm = {namoaN}')
print(f'stored safety_gain_pct = {stored}')
print()
abs_formula  = (b1 - namoa) / max(b1, 1e-6) * 100
norm_formula = (b1n - namoaN) / max(b1n, 1e-6) * 100
print(f'Abs formula (b1-namoa)/b1*100    = {abs_formula:.4f}%')
print(f'Norm formula (b1n-namoaN)/b1n*100 = {norm_formula:.4f}%')

def mean(xs): return sum(xs)/len(xs) if xs else 0.0

days = [r for r in d if r['tod']=='day']
twi  = [r for r in d if r['tod']=='twilight']
ngt  = [r for r in d if r['tod']=='night']

print()
print('=== Original NAMOA* Results ===')
print('Absolute (safety_gain_pct):')
print(f'  Day:      {mean([r["safety_gain_pct"] for r in days]):+.2f}%')
print(f'  Twilight: {mean([r["safety_gain_pct"] for r in twi]):+.2f}%')
print(f'  Night:    {mean([r["safety_gain_pct"] for r in ngt]):+.2f}%')

print('Normalised (safety_gain_norm_pct):')
print(f'  Day:      {mean([r["safety_gain_norm_pct"] for r in days]):+.2f}%')
print(f'  Twilight: {mean([r["safety_gain_norm_pct"] for r in twi]):+.2f}%')
print(f'  Night:    {mean([r["safety_gain_norm_pct"] for r in ngt]):+.2f}%')

print('Safest absolute (safety_gain_safest_pct):')
print(f'  Day:      {mean([r["safety_gain_safest_pct"] for r in days]):+.2f}%')
print(f'  Twilight: {mean([r["safety_gain_safest_pct"] for r in twi]):+.2f}%')
print(f'  Night:    {mean([r["safety_gain_safest_pct"] for r in ngt]):+.2f}%')

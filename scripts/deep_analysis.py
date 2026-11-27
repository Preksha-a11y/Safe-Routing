import json, glob, os
import numpy as np

files = sorted(glob.glob('data/tsa_live_results_*.json'))

by_tod = {'day': [], 'twilight': [], 'night': []}

print(f"{'Filename':38s} | {'TOD':8s} | {'N':3s} | {'TSA ACR%':9s} | {'B2 ACR%':8s} | {'B3 ACR%':8s} | {'SC%':5s} | {'Pareto':6s}")
print('-'*100)

for f in files:
    with open(f) as fp:
        data = json.load(fp)
    if not data: continue
    tod = data[0].get('tod', 'unknown')
    acr_tsa = [q['tsa_gain_acr_pct'] for q in data if not np.isnan(q.get('tsa_gain_acr_pct', np.nan))]
    acr_b2 = [q['b2_gain_acr_pct'] for q in data if not np.isnan(q.get('b2_gain_acr_pct', np.nan))]
    acr_b3 = [q['b3_gain_acr_pct'] for q in data if not np.isnan(q.get('b3_gain_acr_pct', np.nan))]
    sc = sum(1 for q in data if q.get('short_circuited', False))
    pareto = [q.get('tsa_pareto_size', 0) for q in data]
    
    if tod in by_tod:
        by_tod[tod].extend(data)
        
    print(f"{os.path.basename(f):38s} | {tod:8s} | {len(data):3d} | {np.mean(acr_tsa):7.2f}% | {np.mean(acr_b2):6.2f}% | {np.mean(acr_b3):6.2f}% | {sc/len(data)*100:4.1f}% | {np.mean(pareto):6.2f}")

print('='*100)
for tod, qlist in by_tod.items():
    if not qlist: continue
    acr = [q['tsa_gain_acr_pct'] for q in qlist if not np.isnan(q.get('tsa_gain_acr_pct', np.nan))]
    acr_b2 = [q['b2_gain_acr_pct'] for q in qlist if not np.isnan(q.get('b2_gain_acr_pct', np.nan))]
    sc = sum(1 for q in qlist if q.get('short_circuited', False))
    pareto = [q.get('tsa_pareto_size', 0) for q in qlist]
    b1_safe = [q['b1_safety_cost'] for q in qlist]
    tsa_safe = [q['tsa_safety_cost'] for q in qlist]
    dist = [q['dist_m'] for q in qlist]
    
    # Check cost difference: b1_safe - tsa_safe
    raw_reduction = [b1 - tsa for b1, tsa in zip(b1_safe, tsa_safe)]
    
    print(f"Overall {tod.upper():8s} (N={len(qlist):4d}):")
    print(f"  Mean ACR Gain (TSA)   : {np.mean(acr):.2f}% (std={np.std(acr):.2f}%, median={np.median(acr):.2f}%)")
    print(f"  Mean ACR Gain (B2)    : {np.mean(acr_b2):.2f}%")
    print(f"  Short-Circuit Rate    : {sc/len(qlist)*100:.1f}% ({sc}/{len(qlist)})")
    print(f"  Mean Pareto Front Size: {np.mean(pareto):.2f}")
    print(f"  Mean B1 Safety Cost   : {np.mean(b1_safe):.1f}")
    print(f"  Mean TSA Safety Cost  : {np.mean(tsa_safe):.1f}")
    print(f"  Mean Raw Safety Diff  : {np.mean(raw_reduction):.1f}")
    print(f"  Fraction of Queries with ACR == 0%: {sum(1 for a in acr if abs(a) < 1e-4)/len(acr)*100:.1f}%")
    print(f"  Fraction of Queries with ACR > 1% : {sum(1 for a in acr if a > 1.0)/len(acr)*100:.1f}%")
    print()

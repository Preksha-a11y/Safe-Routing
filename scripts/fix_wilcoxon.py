"""Fix Wilcoxon results with correct mode names."""
import json, numpy as np
from scipy.stats import wilcoxon
from datetime import datetime

d = json.load(open('data/evaluation_results.json', encoding='utf-8'))

def run_w(records, label):
    namoa    = np.array([r['namoa_safest_cost_norm'] for r in records])
    dijkstra = np.array([r['b1_safety_cost_norm']    for r in records])
    diffs    = dijkstra - namoa
    n     = len(records)
    n_pos = int((diffs > 0).sum())
    n_neg = int((diffs < 0).sum())
    mean_d  = float(diffs.mean())
    nonzero = int((diffs != 0).sum())
    if nonzero < 2:
        return {'label': label, 'n': n, 'note': 'all tied', 'significance': 'tied', 'conclusion': 'TIED'}
    stat, p2 = wilcoxon(diffs, alternative='two-sided')
    _,    p1 = wilcoxon(diffs, alternative='greater')
    sig = '***' if p1 < 0.001 else ('**' if p1 < 0.01 else ('*' if p1 < 0.05 else 'ns'))
    return {
        'label':           label,
        'n':               n,
        'n_namoa_safer':   n_pos,
        'n_dijkstra_safer':n_neg,
        'mean_norm_gain':  round(mean_d, 4),
        'wilcoxon_stat':   round(float(stat), 2),
        'p_one_sided':     round(float(p1), 6),
        'significance':    sig,
        'conclusion':      'SIGNIFICANT' if p1 < 0.05 else 'NOT significant'
    }

results = []
results.append(run_w(d, 'Overall (n=600)'))

mode_map = [
    ('pedestrian',  'Pedestrian'),
    ('twowheeler',  'Two-Wheeler'),
    ('auto',        'Auto-Rickshaw'),
    ('car',         'Car'),
]
for key, label in mode_map:
    sub = [r for r in d if r['mode'] == key]
    results.append(run_w(sub, 'Mode: ' + label + ' (n=' + str(len(sub)) + ')'))

for t in ['day', 'twilight', 'night']:
    sub = [r for r in d if r['tod'] == t]
    results.append(run_w(sub, 'TOD: ' + t.title() + ' (n=' + str(len(sub)) + ')'))

out = {
    'test':      'Wilcoxon signed-rank (corrected)',
    'generated': datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ'),
    'note':      'Bug fix: mode names now twowheeler/auto (not two_wheeler/auto_rickshaw)',
    'results':   results
}
json.dump(out, open('data/wilcoxon_results.json', 'w'), indent=2)

print('CORRECTED WILCOXON RESULTS:')
for r in results:
    if 'note' in r:
        print('  ' + r['label'] + ': all tied')
        continue
    safer_str = str(r['n_namoa_safer']) + '/' + str(r['n'])
    print('  ' + r['label'] + ' | p=' + str(r['p_one_sided']) + ' ' + r['significance'] + '  (' + safer_str + ' safer)')
print('\nSaved -> data/wilcoxon_results.json')

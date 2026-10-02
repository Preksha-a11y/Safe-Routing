import json, sys
sys.stdout.reconfigure(encoding='utf-8')

for v in ['no_cell', 'no_police', 'no_hospital']:
    with open(f'data_trisp/ablation_results_{v}.json') as f:
        data = json.load(f)
    
    sorted_q = sorted(data, key=lambda q: q['cost_increase_pct'], reverse=True)
    print(f'\n=== {v} (top 5 affected queries) ===')
    for q in sorted_q[:5]:
        qid = q["query_id"]
        tod = q["tod"]
        orig = q["orig_8f_safety_cost"]
        ab = q["ab_safety_cost_eval_8f"]
        delta = q["cost_increase_pct"]
        sc = q["short_circuited"]
        print(f'  q{qid:>3} {tod:>8} | orig_8f={orig:>10.2f} | ab_eval_8f={ab:>10.2f} | delta={delta:>+6.2f}% | sc={sc}')
    
    identical = sum(1 for q in data if abs(q['cost_increase_pct']) < 0.001)
    print(f'  Identical paths (delta<0.001%): {identical}/600')
    
    non_sc = [q for q in data if not q.get('short_circuited')]
    if non_sc:
        non_sc_avg = sum(q['cost_increase_pct'] for q in non_sc) / len(non_sc)
        print(f'  Non-short-circuited: n={len(non_sc)}, avg_increase={non_sc_avg:+.4f}%')
    sc_only = [q for q in data if q.get('short_circuited')]
    if sc_only:
        sc_avg = sum(q['cost_increase_pct'] for q in sc_only) / len(sc_only)
        print(f'  Short-circuited:     n={len(sc_only)}, avg_increase={sc_avg:+.4f}%')

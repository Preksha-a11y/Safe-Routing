import json
results = json.load(open('data/evaluation_results.json'))
good = [r for r in results if r.get('namoa_pareto_size',1)>=2 and r.get('tod')!='twilight' and r.get('status')=='PASS']
good.sort(key=lambda r: r.get('safety_gain_safest_pct',0), reverse=True)
for r in good[:5]:
    print(f"gain={r['safety_gain_safest_pct']:+.2f}% pareto={r['namoa_pareto_size']} tod={r['tod']} mode={r['mode']} src={r['src_node']} tgt={r['tgt_node']}")

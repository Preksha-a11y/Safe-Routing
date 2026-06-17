import sys
sys.path.insert(0, 'src')
from live_pipeline import InMemoryQueue, CrimeNewsEvent
from datetime import datetime, timezone

q = InMemoryQueue()

def make_event(eid, title, source):
    return CrimeNewsEvent(
        event_id=eid, source=source, title=title,
        description='', url=f'http://{source}/{eid}',
        published_at=datetime.now(timezone.utc).isoformat(),
        fetched_at=datetime.now(timezone.utc).isoformat(),
        keywords_hit=['murder'], raw_text=title
    )

events = [
    make_event('id1', 'Murder in Koramangala man killed property dispute', 'IndianExpress'),
    make_event('id2', 'Koramangala murder accused arrested property case',  'Hindu'),
    make_event('id3', 'Bengaluru Koramangala murder property dispute arrest', 'TOI'),
    make_event('id4', 'Bengaluru killing property dispute Koramangala accused', 'NDTV'),
    make_event('id5', 'Robbery in Whitefield jewellery stolen bike chase',  'IndianExpress'),
]

print("Testing 3-layer deduplication:")
print("-" * 70)
for e in events:
    result = q.publish(e)
    status = "PUBLISHED" if result else "DUPLICATE (blocked)"
    print(f"  [{e.source:<15s}] {e.title[:48]:<48s} -> {status}")

print()
s = q.stats()
print(f"Published : {s['published']}")
print(f"Dup URL   : {s['dup_url']}  (Layer 1 -- same URL)")
print(f"Dup Title : {s['dup_title']}  (Layer 2 -- cross-feed same story)")
print(f"Total blocked: {s['total_blocked']}")
print()

if s['published'] == 2 and s['dup_title'] >= 2:
    print("PASSED -- Same Koramangala murder from 4 feeds counted only ONCE")
elif s['published'] <= 3:
    print("PARTIAL PASS -- Some duplicates caught")
else:
    print("NEEDS TUNING -- Fingerprint not catching all cross-feed duplicates")

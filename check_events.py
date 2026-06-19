import json
with open('data/crime_events_stream.json', encoding='utf-8') as f:
    events = json.load(f)

print(f'Total events: {len(events)}')
print()
print('Publication dates and titles:')
for i, e in enumerate(events, 1):
    pub = e.get('published_at', 'unknown')[:25]
    src = e.get('source', '?')
    title = e.get('title', '')[:70]
    print(f'  [{i:2d}] {pub} | {src} | {title}')

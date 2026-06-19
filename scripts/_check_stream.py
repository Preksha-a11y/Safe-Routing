import json
from collections import Counter

d = json.load(open('data/crime_events_stream.json', encoding='utf-8'))
with_coords = [e for e in d if e.get('lat') and e.get('lon')]
with_loc = [e for e in d if e.get('location')]
print(f'Total events: {len(d)}')
print(f'With lat/lon: {len(with_coords)}')
print(f'With location name: {len(with_loc)}')
if with_loc:
    locs = [e['location'] for e in with_loc]
    top = Counter(locs).most_common(25)
    print('Top 25 locations:')
    for loc, cnt in top:
        print(f'  {cnt:3d}x  {loc}')

# Show sample with coords
if with_coords:
    print('\nSample with coords:')
    print(json.dumps(with_coords[0], indent=2))

import urllib.request
import json

# Second round - fix broken ones + find better URLs
sources2 = [
    # Deccan Herald alternatives
    ("DH_State",         "https://www.deccanherald.com/rss-feed/state.rss"),
    ("DH_National",      "https://www.deccanherald.com/rss-feed/national.rss"),
    ("DH_Crime",         "https://www.deccanherald.com/rss-feed/crime.rss"),
    # The Hindu Karnataka (more specific)
    ("Hindu_Karnataka",  "https://www.thehindu.com/news/national/karnataka/feeder/default.rss"),
    # TOI Crime section
    ("TOI_Crime",        "https://timesofindia.indiatimes.com/rssfeeds/-2128936835.cms"),
    # News Minute alternatives
    ("TNM_Karnataka",    "https://www.thenewsminute.com/karnataka/rss"),
    ("TNM_Crime",        "https://www.thenewsminute.com/crime/rss"),
    # India Today alternatives
    ("IT_Crime",         "https://www.indiatoday.in/rss/1206514"),
    ("IT_India",         "https://www.indiatoday.in/rss/home"),
    # Bangalore-specific
    ("BLR_Mirror2",      "https://bangaloremirror.indiatimes.com/rssfeeds/1522164.cms"),
    # Oneindia Karnataka
    ("Oneindia_KA",      "https://kannada.oneindia.com/rss/karnataka-crime-news.xml"),
    ("Oneindia_BLR",     "https://www.oneindia.com/rss/news-bangalore.xml"),
    # Asianet News
    ("Asianet_KA",       "https://asianetnews.com/rss/karnataka"),
    # Indian Express
    ("IndianExpress",    "https://indianexpress.com/section/cities/bangalore/feed/"),
    # Bangalore based
    ("Citizen_Matters",  "https://citizenmatters.in/feed"),
]

headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}

print("Round 2: Finding More Working Sources")
print("=" * 65)

working = []
for name, url in sources2:
    try:
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=8) as r:
            raw = r.read()
            content = raw.decode("utf-8", errors="replace")

        size_kb = len(raw) // 1024
        item_count = content.count("<item>")
        entry_count = content.count("<entry>")
        has_desc = "<description>" in content or "<summary>" in content
        total = item_count + entry_count

        # Get first headline
        first_title = ""
        for tag in ["<item>", "<entry>"]:
            idx = content.find(tag)
            if idx >= 0:
                t_start = content.find("<title>", idx)
                t_end = content.find("</title>", t_start)
                if t_start > 0 and t_end > 0:
                    first_title = content[t_start+7:t_end].replace("<![CDATA[","").replace("]]>","").strip()[:65]
                    break

        status = "OK" if total > 0 else "EMPTY"
        print(f"  [{status}]  {name:<20} {size_kb:>4}KB | {total:>2} items | {first_title}")
        if total > 0:
            working.append((name, url, total))

    except Exception as e:
        print(f"  [ERR] {name:<20} {str(e)[:55]}")

print("=" * 65)
print(f"\nWorking in Round 2: {len(working)}")
for n, u, c in working:
    print(f"  {n}: {c} items")

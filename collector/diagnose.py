"""Hit each source once with a short timeout and print what came back."""
import sys, os, time, urllib.request
from datetime import date, timedelta
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from trendlib import UA
d = date.today() - timedelta(days=2)
tests = {
  "wiki_top": f"https://wikimedia.org/api/rest_v1/metrics/pageviews/top/en.wikipedia/all-access/{d:%Y/%m/%d}",
  "wiki_top_old": f"https://wikimedia.org/api/rest_v1/metrics/pageviews/top/en.wikipedia/all-access/{d - timedelta(days=20):%Y/%m/%d}",
  "wiki_series": f"https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/en.wikipedia/all-access/user/Albert_Einstein/daily/{d - timedelta(days=60):%Y%m%d}/{d:%Y%m%d}",
  "wiki_search": "https://en.wikipedia.org/w/api.php?action=opensearch&search=neurofeedback&limit=1&namespace=0&format=json",
  "google_rss": "https://trends.google.com/trending/rss?geo=US",
  "gdelt": 'https://api.gdeltproject.org/api/v2/doc/doc?query=%22neurofeedback%22&mode=timelinevolraw&format=json&timespan=3m',
  "google_news": "https://news.google.com/rss/search?q=%22neurofeedback%22+after:2026-11-01&hl=en-US&gl=US&ceid=US:en",
  "hn": "https://hn.algolia.com/api/v1/search?query=%22neurofeedback%22&tags=story&hitsPerPage=0",
}
for name, url in tests.items():
    t = time.time()
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=15) as r:
            body = r.read()
            print(f"{name}: HTTP {r.status} {len(body)} bytes {time.time()-t:.1f}s :: {body[:120]!r}", flush=True)
    except Exception as e:
        print(f"{name}: FAILED {type(e).__name__} {getattr(e,'code','')} {e} {time.time()-t:.1f}s", flush=True)

"""Shared fetching and scoring logic for Atomic Trends. Standard library only."""
import json, math, time, urllib.parse, urllib.request, xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone

UA = "AtomicTrends/1.0 (https://github.com/NodivOS/trend-finder; personal trend dashboard)"
WIKI = "https://wikimedia.org/api/rest_v1/metrics/pageviews"
SKIP_PREFIX = ("Special:", "Wikipedia:", "Portal:", "File:", "Help:", "Category:",
               "Template:", "Talk:", "User:", "Draft:", "List_of_", "Deaths_in_")
SKIP_EXACT = {"Main_Page", "-", "Search", "Wikipedia", "YouTube", "Google", "Facebook",
              "Cookie_(internet)", "Bible", "ChatGPT", "XXX", "Pornhub", "XXXX",
              "Porn", "Sex", "XNXX", "XVideos", ".xxx", "Undefined", "Index_(statistics)"}


def http_json(url, retries=3, pause=2.0):
    last = None
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read().decode("utf-8", "replace"))
        except Exception as e:  # network or parse failure: retry, then give up on this call
            last = e
            if getattr(e, "code", None) == 404:
                break  # no data for this item; retrying will not help
            time.sleep(pause * (i + 1))
    raise RuntimeError(f"fetch failed: {url} ({last})")


def http_text(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", "replace")


def skip_title(t):
    return t in SKIP_EXACT or t.startswith(SKIP_PREFIX)


# ---------- sources ----------
def wiki_top(day):
    """Top viewed English Wikipedia articles for one day -> {title: views}."""
    url = f"{WIKI}/top/en.wikipedia/all-access/{day:%Y/%m/%d}"
    arts = http_json(url)["items"][0]["articles"]
    return {a["article"]: a["views"] for a in arts if not skip_title(a["article"])}


def wiki_series(title, start, end):
    """Daily human pageviews for one article -> list of (date, views), gaps filled with 0."""
    t = urllib.parse.quote(title.replace(" ", "_"), safe="")
    url = f"{WIKI}/per-article/en.wikipedia/all-access/user/{t}/daily/{start:%Y%m%d}/{end:%Y%m%d}"
    items = http_json(url)["items"]
    got = {datetime.strptime(i["timestamp"][:8], "%Y%m%d").date(): i["views"] for i in items}
    out, d = [], start
    while d <= end:
        out.append((d, got.get(d, 0)))
        d += timedelta(days=1)
    return out


def wiki_lookup(term):
    """Best matching Wikipedia article title for a free text term, or None."""
    q = urllib.parse.quote(term)
    url = f"https://en.wikipedia.org/w/api.php?action=opensearch&search={q}&limit=1&namespace=0&format=json"
    res = http_json(url)
    return res[1][0].replace(" ", "_") if len(res) > 1 and res[1] else None


def wiki_summary(title):
    t = urllib.parse.quote(title.replace(" ", "_"), safe="")
    try:
        s = http_json(f"https://en.wikipedia.org/api/rest_v1/page/summary/{t}", retries=1)
        return {"description": s.get("description", ""),
                "url": s.get("content_urls", {}).get("desktop", {}).get("page", "")}
    except Exception:
        return {"description": "", "url": f"https://en.wikipedia.org/wiki/{t}"}


def google_trending(geo="US"):
    """Google's daily trending searches feed -> list of {term, traffic, news:[{title,url,source}]}."""
    ns = {"ht": "https://trends.google.com/trending/rss"}
    root = ET.fromstring(http_text(f"https://trends.google.com/trending/rss?geo={geo}"))
    out = []
    for it in root.iter("item"):
        news = [{"title": n.findtext("ht:news_item_title", "", ns),
                 "url": n.findtext("ht:news_item_url", "", ns),
                 "source": n.findtext("ht:news_item_source", "", ns)}
                for n in it.findall("ht:news_item", ns)]
        out.append({"term": (it.findtext("title") or "").strip(),
                    "traffic": it.findtext("ht:approx_traffic", "", ns), "news": news})
    return out


GDELT_OFF = {"off": False}


def google_news_counts(term, as_of):
    """News article counts from Google News search: last 7 days, and days 8 to 35.
    Google returns at most 100 items per query, so a count of 100 means 'at least 100'."""
    def count(after, before):
        q = urllib.parse.quote(f'"{term}" after:{after:%Y-%m-%d} before:{before:%Y-%m-%d}')
        root = ET.fromstring(http_text(f"https://news.google.com/rss/search?q={q}&hl=en-US&gl=US&ceid=US:en"))
        return sum(1 for _ in root.iter("item"))
    end = as_of + timedelta(days=1)
    recent = count(end - timedelta(days=7), end)
    prior = count(end - timedelta(days=35), end - timedelta(days=7))
    saturated = prior >= 100
    velocity = recent / max(prior / 4, 1.0)
    return {"source": "google news", "recent_count": recent, "prior_28d_count": prior, "saturated": saturated,
            "recent": recent, "baseline": round(prior / 4, 1), "velocity": round(velocity, 2),
            "persistence_weeks": None, "peak_share": 0.0, "seasonal": False,
            "last_year_velocity": None, "onset_days_ago": None}


def gdelt_series(term):
    """Daily worldwide news article counts for a phrase over 3 months -> list of (date, share)."""
    q = urllib.parse.quote(f'"{term}"')
    if GDELT_OFF["off"]:
        raise RuntimeError("gdelt unavailable this run")
    url = f"https://api.gdeltproject.org/api/v2/doc/doc?query={q}&mode=timelinevolraw&format=json&timespan=3m"
    try:
        tl = http_json(url, retries=1).get("timeline", [])
    except Exception:
        GDELT_OFF["off"] = True  # refused once (usually rate limited): stop asking for the rest of the run
        raise
    out = []
    for p in (tl[0]["data"] if tl else []):
        d = datetime.strptime(p["date"][:8], "%Y%m%d").date()
        out.append((d, p["value"], p["value"] / p["norm"] if p.get("norm") else 0.0))
    return out


def hn_count(term, start, end):
    """Number of Hacker News stories mentioning the phrase between two dates."""
    q = urllib.parse.quote(f'"{term}"')
    a = int(datetime(start.year, start.month, start.day, tzinfo=timezone.utc).timestamp())
    b = int(datetime(end.year, end.month, end.day, tzinfo=timezone.utc).timestamp())
    url = (f"https://hn.algolia.com/api/v1/search?query={q}&tags=story&hitsPerPage=0"
           f"&numericFilters=created_at_i%3E{a},created_at_i%3C{b}")
    return http_json(url).get("nbHits", 0)


# ---------- scoring ----------
def mean(xs):
    xs = list(xs)
    return sum(xs) / len(xs) if xs else 0.0


def median(xs):
    xs = sorted(xs)
    n = len(xs)
    return 0.0 if not n else (xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2)


def _window(values, floor):
    """Velocity and persistence for a series ending on its last value.
    Baseline is the median of the 8 weeks before the most recent 5 weeks, so a rise that
    has already lasted several weeks is still measured against how things were before it."""
    n = len(values)
    prior = values[max(0, n - 91): n - 35]
    if len(prior) < 21:
        return None
    base = max(median(prior), floor)
    recent = mean(values[-7:])
    persistence = 0  # consecutive recent weeks in which most days sat above baseline
    for k in range(5):
        week = values[n - 7 * (k + 1): n - 7 * k]
        if sum(1 for v in week if v >= 1.3 * base) >= 4:
            persistence += 1
        else:
            break
    onset_days_ago = None
    for i in range(n - 35, n):
        if values[i] >= 1.5 * base and mean(values[i:i + 3]) >= 1.5 * base:
            onset_days_ago = n - 1 - i
            break
    return base, recent, recent / base, persistence, onset_days_ago


def analyze_series(values, floor=1.0):
    """values: daily numbers, oldest first, ending on the as-of day. Returns trend metrics."""
    w = _window(values, floor)
    if not w:
        return None
    base, recent, velocity, persistence, onset_days_ago = w
    last7 = values[-7:]
    peak_share = max(last7) / sum(last7) if sum(last7) else 0.0
    seasonal, ly_velocity = False, None
    ly = _window(values[: len(values) - 364], floor) if len(values) >= 364 + 56 else None
    if ly:
        ly_velocity = ly[2]
        seasonal = ly_velocity >= 1.4 and velocity < ly_velocity * 1.5
    return {"recent": round(recent, 8 if floor < 1 else 1), "baseline": round(base, 8 if floor < 1 else 1),
            "velocity": round(velocity, 2), "persistence_weeks": persistence, "peak_share": round(peak_share, 2),
            "seasonal": seasonal, "last_year_velocity": None if ly_velocity is None else round(ly_velocity, 2),
            "onset_days_ago": onset_days_ago}


def score_trend(wiki, news, hn, in_google, cfg):
    """Combine per-source metrics into a level and a 0-100 evidence score."""
    t = cfg["thresholds"]
    confirmed_by = []
    if wiki and wiki["velocity"] >= t["min_velocity"] and wiki["recent"] >= t["min_daily_views"]:
        confirmed_by.append("wikipedia")
    if (news and not news.get("saturated") and news["velocity"] >= t["min_velocity"]
            and news["recent_count"] >= t["min_news_articles"]):
        confirmed_by.append("news")
    if hn and hn["recent"] >= t["min_hn_stories"] and hn["velocity"] >= t["min_velocity"]:
        confirmed_by.append("hackernews")
    if in_google:
        confirmed_by.append("google")
    lead = wiki if wiki else (news if news and news["persistence_weeks"] is not None else None)
    if not lead or not confirmed_by:
        return None
    velocity = max((m["velocity"] for m in (wiki, news) if m and not m.get("saturated")), default=1.0)
    backing = [m for m, tag in ((wiki, "wikipedia"), (news, "news")) if m and tag in confirmed_by]
    measured = [m["persistence_weeks"] for m in backing if m["persistence_weeks"] is not None]
    persistence = min(measured, default=0)  # strictest confirming source that measures it
    seasonal = bool(wiki and wiki["seasonal"])
    spike = lead["peak_share"] > t["spike_peak_share"]
    vel_pts = 0 if velocity <= 1 else min(40.0, 40 * math.log2(velocity) / 3)
    breadth_pts = {1: 0, 2: 20, 3: 28}.get(len(confirmed_by), 35)
    persist_pts = {0: 0, 1: 8, 2: 16}.get(persistence, 25)
    score = vel_pts + breadth_pts + persist_pts
    if seasonal:
        score *= 0.5
    if spike:
        score *= 0.6
    new_topic = bool(wiki and wiki["baseline"] < t["min_baseline_views"])
    if new_topic:
        score *= 0.75  # no history to compare against, so the rise itself is weaker evidence
    if (len(confirmed_by) >= t["min_sources"] and persistence >= t["min_weeks"] and not seasonal and not spike
            and not new_topic):
        level = "confirmed"
    elif len(confirmed_by) >= t["min_sources"] and not seasonal and not spike:
        level = "emerging"
    else:
        level = "watch"
    return {"score": round(min(100.0, score), 1), "level": level, "sources": confirmed_by,
            "velocity": round(velocity, 2), "persistence_weeks": persistence,
            "seasonal": seasonal, "spike": spike, "new_topic": new_topic}


def categorize(text, cfg):
    """Keyword match against the watchlist. Returns (category, weight)."""
    low = text.lower()
    best = ("general", 1.0)
    for cat, spec in cfg["watchlist"].items():
        if any(k.lower() in low for k in spec["keywords"]) and spec["weight"] >= best[1]:
            best = (cat, spec["weight"])
    return best

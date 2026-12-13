"""Offline test: replaces every network call with synthetic data of the real shapes,
runs the whole collector and the backtest, and checks the strict rule classifies correctly.
Run: python tests/test_offline.py [output_dir]"""
import json, os, sys, tempfile
from datetime import date, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "collector"))
import trendlib as T
import collect, backtest

TODAY = date(2026, 12, 12)


def shape(title, d):
    """Synthetic daily views by article and date."""
    ago = (TODAY - d).days
    if title == "Sustained_Topic":      # steady climb over five weeks
        return 4000 if ago > 35 else int(4000 * (1 + (35 - ago) * 0.09))
    if title == "One_Day_Spike":        # single huge day, nothing else
        return 90000 if ago == 2 else 3000
    if title == "Seasonal_Thing":       # rises every December
        doy = ago % 364
        return 5000 if doy > 20 else int(5000 * (1 + (20 - doy) * 0.12))
    if title == "Fresh_Riser":          # real rise but only one week old
        return 3000 if ago > 7 else 9000
    if title == "Faded_Later":          # used for the backtest: rose, then collapsed
        return 12000 if 45 <= ago <= 62 else 3000
    return 6000                          # Flat_Page and anything else


TITLES = ["Sustained_Topic", "One_Day_Spike", "Seasonal_Thing", "Fresh_Riser", "Faded_Later", "Flat_Page"]
NEWSY = {"Sustained Topic": 0.09, "Fresh Riser": 0.5, "One Day Spike": 0.0, "Seasonal Thing": 0.12}


def fake_top(d):
    if d > TODAY:
        raise RuntimeError("no data yet")
    out = {t: shape(t, d) for t in TITLES}
    out["Filler_Low"] = 2500
    return out


def fake_series(title, start, end):
    out, d = [], start
    while d <= end:
        out.append((d, shape(title, d) if d <= TODAY else 0))
        d += timedelta(days=1)
    return out


def fake_gdelt(term):
    out = []
    for k in range(90, -1, -1):
        d = TODAY - timedelta(days=k)
        base = 20
        g = NEWSY.get(term)
        if g is None:
            val = base
        elif term == "Fresh Riser":
            val = base if k > 7 else base * 4
        elif term == "One Day Spike":
            val = 400 if k == 2 else base
        else:
            val = base if k > 35 else int(base * (1 + (35 - k) * g))
        out.append((d, val, val / 100000))
    return out


def run(out_dir):
    T.wiki_top, T.wiki_series, T.gdelt_series = fake_top, fake_series, fake_gdelt
    T.wiki_lookup = lambda term: "Fresh_Riser" if term == "fresh riser" else None
    T.wiki_summary = lambda t: {"description": "Synthetic test article about therapy" if t == "Sustained_Topic" else "Synthetic test article",
                                "url": "https://en.wikipedia.org/wiki/" + t}
    T.google_trending = lambda geo="US": [{"term": "fresh riser", "traffic": "5000+", "news": []}]
    T.hn_count = lambda term, a, b: 1
    T.google_news_counts = lambda term, as_of: {"source": "google news", "recent_count": 3, "prior_28d_count": 12, "saturated": False,
        "recent": 3, "baseline": 3, "velocity": 1.0, "persistence_weeks": None, "peak_share": 0.0, "seasonal": False,
        "last_year_velocity": None, "onset_days_ago": None}
    collect.time.sleep = lambda s: None
    collect.DATA = backtest.DATA = out_dir

    class FakeDT(collect.datetime):
        @classmethod
        def now(cls, tz=None):
            return collect.datetime(2026, 12, 13, 11, 23, tzinfo=tz)
    collect.datetime = backtest.datetime = FakeDT

    collect.main()
    with open(os.path.join(out_dir, "trends.json")) as f:
        data = json.load(f)
    got = {i["id"]: i for i in data["items"]}
    assert got["Sustained_Topic"]["level"] == "confirmed", got["Sustained_Topic"]
    assert got["Sustained_Topic"]["category"] == "mental health"
    assert got["One_Day_Spike"]["level"] != "confirmed" and got["One_Day_Spike"]["spike"], got["One_Day_Spike"]
    assert got["Fresh_Riser"]["level"] == "emerging", got["Fresh_Riser"]
    assert "Seasonal_Thing" not in got or got["Seasonal_Thing"]["level"] == "watch", got.get("Seasonal_Thing")
    assert "Flat_Page" not in got
    assert data["items"][0]["id"] == "Sustained_Topic"
    assert os.path.exists(os.path.join(out_dir, "index.json"))
    print("collector checks passed:", {k: (v["level"], v["score"]) for k, v in got.items()})

    sys.argv = ["backtest.py", "2026-10-25"]
    backtest.main()
    with open(os.path.join(out_dir, "backtest.json")) as f:
        bt = json.load(f)
    rows = {r["title"]: r for r in bt["rows"]}
    assert rows["Faded_Later"]["flagged"] and not rows["Faded_Later"]["held"], rows
    print("backtest checks passed")


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp()
    os.makedirs(out, exist_ok=True)
    run(out)

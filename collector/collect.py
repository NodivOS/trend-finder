"""Daily collector: finds candidates, builds a dossier for each, scores them, writes JSON for the page."""
import json, os, re, sys, time
from datetime import date, datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import trendlib as T

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "docs", "data")


def load_cfg():
    with open(os.path.join(ROOT, "collector", "config.json")) as f:
        return json.load(f)


def latest_wiki_day(today):
    for back in range(1, 6):
        d = today - timedelta(days=back)
        try:
            return d, T.wiki_top(d)
        except Exception:
            continue
    raise RuntimeError("Wikipedia top lists unavailable for the last 5 days")


def wiki_candidates(as_of, top_today, cfg, log):
    """Rank articles by 7 day average against the prior 28 days, using the daily top lists."""
    days = {as_of: top_today}
    for back in range(1, 35):
        d = as_of - timedelta(days=back)
        try:
            days[d] = T.wiki_top(d)
        except Exception as e:
            log.append(f"wiki top {d}: {e}")
        time.sleep(0.2)
    recent_days = [d for d in days if (as_of - d).days < 7]
    base_days = [d for d in days if (as_of - d).days >= 21]  # oldest two weeks, so 3 week old rises still rank
    if len(recent_days) < 5 or len(base_days) < 10:
        raise RuntimeError("not enough Wikipedia history to rank candidates")
    floor = {d: min(v.values()) * 0.5 for d, v in days.items() if v}
    titles = set().union(*[days[d].keys() for d in recent_days])
    ranked = []
    for t in titles:
        recent = T.mean(days[d].get(t, floor[d]) for d in recent_days)
        base = T.mean(days[d].get(t, floor[d]) for d in base_days)
        if recent >= cfg["thresholds"]["min_daily_views"]:
            ranked.append((recent / max(base, 1.0), t))
    ranked.sort(reverse=True)
    return [t for _, t in ranked[: cfg["limits"]["wiki_candidates"]]]


def display_name(title):
    return re.sub(r"\s*\(.*?\)\s*$", "", title.replace("_", " ")).strip()


def build_dossier(title, as_of, cfg, google=None):
    name = display_name(title)
    errors, wiki, news, hn = [], None, None, None
    spark, news_spark = [], []
    try:
        series = T.wiki_series(title, as_of - timedelta(days=470), as_of)
        vals = [v for _, v in series]
        wiki = T.analyze_series(vals)
        spark = vals[-90:]
    except Exception as e:
        errors.append(f"wikipedia: {e}")
    if not T.GDELT_OFF["off"]:
        try:
            g = T.gdelt_series(name)
            time.sleep(5.5)  # GDELT asks for one request every 5 seconds
            if len(g) >= 56:
                news = T.analyze_series([s for _, _, s in g], floor=1e-7)
                news["recent_count"] = sum(c for _, c, _ in g[-7:])
                news["source"] = "gdelt"
                news_spark = [c for _, c, _ in g]
        except Exception:
            pass
    if news is None:
        try:
            news = T.google_news_counts(name, as_of)
            time.sleep(1.0)
        except Exception as e:
            errors.append(f"news: {e}")
    try:
        end = as_of + timedelta(days=1)
        r = T.hn_count(name, end - timedelta(days=7), end)
        p = T.hn_count(name, end - timedelta(days=35), end - timedelta(days=7)) / 4
        hn = {"recent": r, "velocity": round(r / max(p, 0.5), 2)}
    except Exception as e:
        errors.append(f"hackernews: {e}")

    result = T.score_trend(wiki, news, hn, google is not None, cfg)
    if not result:
        return None
    summ = T.wiki_summary(title)
    cat, weight = T.categorize(f"{name} {summ['description']}", cfg)
    lead = None
    if wiki and news and wiki["onset_days_ago"] is not None and news["onset_days_ago"] is not None:
        gap = wiki["onset_days_ago"] - news["onset_days_ago"]
        lead = "interest led news" if gap >= 3 else ("news led interest" if gap <= -3 else "moved together")
    q = name.replace(" ", "+")
    return {
        "id": title, "name": name, "description": summ["description"], "category": cat,
        "level": result["level"], "score": round(min(100.0, result["score"] * weight), 1),
        "raw_score": result["score"], "sources": result["sources"],
        "velocity": result["velocity"], "persistence_weeks": result["persistence_weeks"],
        "seasonal": result["seasonal"], "spike": result["spike"], "new_topic": result["new_topic"], "lead": lead,
        "wikipedia": wiki, "news": news, "hackernews": hn,
        "google": {"traffic": google["traffic"], "news": google["news"][:3]} if google else None,
        "spark": spark, "news_spark": news_spark, "source_errors": errors,
        "links": {"wikipedia": summ["url"],
                  "news": f"https://news.google.com/search?q={q}",
                  "hackernews": f"https://hn.algolia.com/?q={q}",
                  "google_trends": f"https://trends.google.com/trends/explore?q={q}&geo=US"},
    }


def main():
    cfg = load_cfg()
    log, status = [], {}
    today = datetime.now(timezone.utc).date()
    as_of, top_today = latest_wiki_day(today)
    candidates, google_by_title = [], {}
    try:
        candidates = wiki_candidates(as_of, top_today, cfg, log)
        status["wikipedia"] = "ok"
    except Exception as e:
        status["wikipedia"] = f"failed: {e}"
    try:
        for g in T.google_trending()[: cfg["limits"]["google_candidates"]]:
            title = T.wiki_lookup(g["term"])
            if title and not T.skip_title(title):
                google_by_title.setdefault(title, g)
        status["google"] = "ok"
    except Exception as e:
        status["google"] = f"failed: {e}"
    ordered = list(dict.fromkeys(candidates + list(google_by_title)))
    print(f"as of {as_of}; candidates: {len(candidates)} wikipedia, {len(google_by_title)} google; status: {status}", flush=True)
    for line in log[:10]:
        print("  note:", line, flush=True)
    if not ordered:
        raise SystemExit("No candidates from any source. Nothing written.")

    items = []
    for i, title in enumerate(ordered, 1):
        try:
            d = build_dossier(title, as_of, cfg, google_by_title.get(title))
            if d:
                items.append(d)
        except Exception as e:
            log.append(f"{title}: {e}")
        print(f"[{i}/{len(ordered)}] {title}", flush=True)
    order = {"confirmed": 0, "emerging": 1, "watch": 2}
    items.sort(key=lambda x: (order[x["level"]], -x["score"]))
    status["news via"] = "gdelt" if not T.GDELT_OFF["off"] else "google news (gdelt refused)"
    for src in ("news", "hackernews"):
        failed = sum(1 for it in items if any(e.startswith(src) for e in it["source_errors"]))
        status[src] = "ok" if failed == 0 else f"{failed} of {len(items)} lookups failed"

    os.makedirs(os.path.join(DATA, "history"), exist_ok=True)
    out = {"generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "as_of": as_of.isoformat(), "source_status": status, "thresholds": cfg["thresholds"],
           "counts": {lv: sum(1 for it in items if it["level"] == lv) for lv in order},
           "items": items, "log": log[:50]}
    with open(os.path.join(DATA, "trends.json"), "w") as f:
        json.dump(out, f, separators=(",", ":"))
    slim = [{k: it[k] for k in ("id", "name", "category", "level", "score", "sources", "velocity")} for it in items]
    with open(os.path.join(DATA, "history", f"{as_of.isoformat()}.json"), "w") as f:
        json.dump({"as_of": as_of.isoformat(), "items": slim}, f, separators=(",", ":"))
    idx_path = os.path.join(DATA, "index.json")
    idx = {}
    if os.path.exists(idx_path):
        with open(idx_path) as f:
            idx = json.load(f)
    for it in items:
        e = idx.setdefault(it["id"], {"name": it["name"], "category": it["category"], "points": []})
        e["points"] = [p for p in e["points"] if p[0] != as_of.isoformat()] + [[as_of.isoformat(), it["score"], it["level"]]]
        e["points"] = e["points"][-400:]
    with open(idx_path, "w") as f:
        json.dump(idx, f, separators=(",", ":"))
    print(f"Wrote {len(items)} trends for {as_of}: {out['counts']}  sources: {status}")


if __name__ == "__main__":
    main()

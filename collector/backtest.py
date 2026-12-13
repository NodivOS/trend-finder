"""Backtest: apply the strict rule to past dates and measure how often flagged trends held.

Uses Wikipedia only, because it has full daily history. A trend "held" when its average views
15 to 42 days after the flag date were at least 1.3x its earlier baseline and at least 30% of the flagged week.

Usage: python collector/backtest.py            (8 weekly dates ending 49 days ago)
       python collector/backtest.py 2026-09-01 2026-10-01
"""
import json, os, sys
from datetime import date, datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import trendlib as T
from collect import load_cfg, wiki_candidates, DATA


def run_date(as_of, cfg):
    t = cfg["thresholds"]
    top = T.wiki_top(as_of)
    rows = []
    for title in wiki_candidates(as_of, top, cfg, []):
        try:
            series = T.wiki_series(title, as_of - timedelta(days=470), as_of + timedelta(days=42))
        except Exception:
            continue
        vals = [v for _, v in series]
        past, future = vals[:-42], vals[-42:]
        m = T.analyze_series(past)
        if not m or m["velocity"] < t["min_velocity"] or m["recent"] < t["min_daily_views"]:
            continue
        strict = (m["persistence_weeks"] >= t["min_weeks"] and not m["seasonal"]
                  and m["peak_share"] <= t["spike_peak_share"] and m["baseline"] >= t["min_baseline_views"])
        after = T.mean(future[14:])
        held = after >= 1.3 * max(m["baseline"], 1.0) and after >= 0.3 * m["recent"]
        rows.append({"title": title, "date": as_of.isoformat(), "flagged": strict,
                     "new_topic": m["baseline"] < t["min_baseline_views"],
                     "velocity": m["velocity"], "held": held,
                     "after_ratio": round(after / max(m["baseline"], 1.0), 2)})
    return rows


def main():
    cfg = load_cfg()
    today = datetime.now(timezone.utc).date()
    if len(sys.argv) > 1:
        dates = [date.fromisoformat(a) for a in sys.argv[1:]]
    else:
        dates = [today - timedelta(days=49 + 7 * k) for k in range(8)]
    rows = []
    for d in dates:
        try:
            r = run_date(d, cfg)
            rows += r
            print(f"{d}: {len(r)} rising, {sum(x['flagged'] for x in r)} passed the strict rule", flush=True)
        except Exception as e:
            print(f"{d}: skipped ({e})", flush=True)

    def rate(sub):
        return {"count": len(sub), "held": sum(x["held"] for x in sub),
                "hit_rate": round(sum(x["held"] for x in sub) / len(sub), 3) if sub else None}

    summary = {"generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
               "dates": [d.isoformat() for d in dates],
               "definition": "held = average views 15 to 42 days later at least 1.3x the earlier baseline and at least 30% of the flagged week",
               "strict_rule": rate([x for x in rows if x["flagged"]]),
               "rejected_by_rule": rate([x for x in rows if not x["flagged"] and not x["new_topic"]]),
               "new_topics": rate([x for x in rows if x["new_topic"]]),
               "rows": rows}
    os.makedirs(DATA, exist_ok=True)
    with open(os.path.join(DATA, "backtest.json"), "w") as f:
        json.dump(summary, f, indent=1)
    print("Passed strict rule:", summary["strict_rule"])
    print("Rejected by rule:  ", summary["rejected_by_rule"])


if __name__ == "__main__":
    main()

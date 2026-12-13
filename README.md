# Atomic Trends

Personal trend dashboard. No AI. A scheduled GitHub Actions job collects public data once a day,
scores it with fixed rules, and publishes a page from the `docs` folder.

## Sources
- Wikipedia pageviews (what people look up, with years of daily history)
- GDELT (worldwide news article counts)
- Hacker News (technology discussion)
- Google daily trending searches (candidate list)

## The strict rule
A trend is **confirmed** only when all of these hold:
1. At least 2 independent sources show a rise of 1.5x or more over the trend's own baseline
2. Most days have been above baseline for at least 2 consecutive weeks
3. It did not rise the same way in the same week last year (seasonal)
4. The rise is not one single day (spike)

**Emerging** means two sources agree but it is under two weeks old. **Watch** is everything else that is rising.
Baseline is the median of the 8 weeks before the most recent 5 weeks.

## Files
- `collector/config.json` thresholds and the category watchlist. Edit this to tune.
- `collector/collect.py` the daily run. `collector/backtest.py` measures the rule against the past.
- `docs/index.html` the page. `docs/data/` results written by the daily run.
- `tests/test_offline.py` checks the rule with synthetic data and no network.

## Run by hand
Actions tab, "Collect trends", Run workflow. Tick the backtest box to refresh the hit rate.

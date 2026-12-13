"""Check a research brief file before it is published. Exit code 1 means do not publish.
Usage: python collector/validate_briefs.py docs/data/briefs/latest.json"""
import json, sys

KINDS = {"investing", "product to sell", "product to make", "content", "watch"}
VERDICTS = {"pursue", "watch", "skip"}
CONF = {"low", "medium", "high"}
TEXT = ["title", "signal", "what_is_happening", "why", "product_angle", "investing_angle", "case_against", "time_horizon"]


def check(path):
    errs = []
    d = json.load(open(path))
    for k in ("generated_at", "week_of", "method", "items"):
        if k not in d:
            errs.append(f"missing top level key {k}")
    items = d.get("items", [])
    if not 3 <= len(items) <= 12:
        errs.append(f"expected 3 to 12 items, got {len(items)}")
    for i, it in enumerate(items):
        tag = f"item {i} ({it.get('title', '?')})"
        for k in TEXT:
            if not isinstance(it.get(k), str) or not it[k].strip():
                errs.append(f"{tag}: missing text field {k}")
        if not set(it.get("kinds", [])) or not set(it.get("kinds", [])) <= KINDS:
            errs.append(f"{tag}: kinds must be a non empty subset of {sorted(KINDS)}")
        if it.get("verdict") not in VERDICTS:
            errs.append(f"{tag}: verdict must be one of {sorted(VERDICTS)}")
        if it.get("confidence") not in CONF:
            errs.append(f"{tag}: confidence must be one of {sorted(CONF)}")
        src = it.get("sources", [])
        if len(src) < 3:
            errs.append(f"{tag}: needs at least 3 sources")
        for s in src:
            if not str(s.get("url", "")).startswith("https://") or not s.get("title"):
                errs.append(f"{tag}: every source needs a title and an https url")
        blob = json.dumps(it, ensure_ascii=False)
        if "—" in blob or "–" in blob:
            errs.append(f"{tag}: contains an em or en dash")
    return errs


if __name__ == "__main__":
    errs = check(sys.argv[1])
    for e in errs:
        print("ERROR:", e)
    print("valid" if not errs else f"{len(errs)} problems")
    sys.exit(1 if errs else 0)

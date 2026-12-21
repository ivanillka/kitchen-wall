#!/usr/bin/env python3
"""Print refill candidates for the HA command_line sensor `kitchen_refill`.

Reads /config/www/kitchen/stats.json (build_match.py rewrites it every 15 min):
  refill = products with habit evidence (n>=2 consumed or p>=2 bought) AND out of stock (s<=0).
Output: {"count": N, "items": ["..."], "ts": "..."}  (value_template: value_json.count,
json_attributes: items — used by automation kitchen_auto_refill at 09:00.)
Stats older than 48 h → empty list, so the auto-refill never acts on stale data.
"""
import json, os, pathlib, sys
from datetime import datetime, timedelta

STATS = pathlib.Path(os.environ.get("KITCHEN_STATS", "/config/www/kitchen/stats.json"))
MAX_AGE_H = float(os.environ.get("KITCHEN_REFILL_MAX_AGE_H", "48"))


def main() -> int:
    ts = None
    items = []
    try:
        d = json.loads(STATS.read_text(encoding="utf-8"))
        ts = d.get("ts")
        fresh = True
        if ts:
            try:
                fresh = (datetime.now() - datetime.fromisoformat(str(ts))) < timedelta(hours=MAX_AGE_H)
            except Exception:
                fresh = True
        if fresh:
            items = [str(x).strip() for x in (d.get("refill") or []) if str(x).strip()]
    except Exception:
        items = []
    print(json.dumps({"count": len(items), "items": items, "ts": ts}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())

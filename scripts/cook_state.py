#!/usr/bin/env python3
"""Kitchen cook overlay step state for Home Assistant sensors.

Writes /config/www/kitchen/cook_state.json atomically (tmp + os.replace):
  {"key", "dish", "variant", "step", "total", "active", "use", "ts"}

Usage: cook_state.py <key> <dish_b64> <step> <total> <active> [use_b64] [variant_b64]
Empty or invalid input: exit 0, write nothing.
"""
from __future__ import annotations

import base64
import json
import os
import pathlib
import sys
import time

OUT = pathlib.Path(os.environ.get("COOK_STATE_OUT", "/config/www/kitchen/cook_state.json"))


def d64(x: str) -> str:
    x = (x or "").strip()
    if not x:
        return ""
    try:
        return base64.b64decode(x).decode("utf-8", errors="replace")
    except Exception:
        return ""


def parse_int(x: str) -> int | None:
    raw = (x or "").strip()
    if not raw:
        return None
    try:
        return int(raw, 10)
    except ValueError:
        return None


def write_state(payload: dict, out: pathlib.Path) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, out)


def main() -> int:
    args = sys.argv[1:]
    if len(args) < 5:
        return 0
    key = (args[0] or "").strip()
    dish = d64(args[1])
    step = parse_int(args[2])
    total = parse_int(args[3])
    active_n = parse_int(args[4])
    if step is None or total is None or active_n is None:
        return 0
    active = bool(active_n)
    if not key and active:
        return 0
    use = d64(args[5]) if len(args) > 5 else ""
    variant = d64(args[6]) if len(args) > 6 else ""
    payload = {
        "key": key,
        "dish": dish,
        "variant": variant,
        "step": step,
        "total": total,
        "active": active,
        "use": use,
        "ts": int(time.time()),
    }
    write_state(payload, OUT)
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Append a recipe key to the cook step image generation queue on the HA host.

Writes /config/www/kitchen/cook_steps_queue.json atomically (dedupe keys, keep last 20).

CLI: cook_queue.py <recipe_key>
"""
from __future__ import annotations

import json
import os
import pathlib
import sys
import time

OUT = pathlib.Path("/config/www/kitchen/cook_steps_queue.json")
MAX_KEYS = 20


def read_queue() -> dict:
    if not OUT.is_file():
        return {"keys": [], "ts": 0}
    try:
        data = json.loads(OUT.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {"keys": [], "ts": 0}
    if not isinstance(data, dict):
        return {"keys": [], "ts": 0}
    keys = data.get("keys")
    if not isinstance(keys, list):
        keys = []
    return {"keys": [str(k) for k in keys if k], "ts": int(data.get("ts") or 0)}


def write_queue(data: dict) -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, OUT)


def main() -> int:
    key = (sys.argv[1] if len(sys.argv) > 1 else "").strip()
    if not key:
        print("usage: cook_queue.py <recipe_key>", file=sys.stderr)
        return 2
    cur = read_queue()
    keys = [k for k in cur.get("keys", []) if k != key]
    keys.append(key)
    if len(keys) > MAX_KEYS:
        keys = keys[-MAX_KEYS:]
    write_queue({"keys": keys, "ts": int(time.time())})
    print(f"queued {key} ({len(keys)} keys)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
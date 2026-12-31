#!/usr/bin/env python3
"""Kitchen cooking mode state for the wall banner and post-cook review sheet.

Writes /config/www/kitchen/cooking.json atomically (tmp + os.replace) under flock.

CLI: cooking.py <op> <key> <dish_b64> [variant_b64]
  ops: start | done | cancel | clear
  dish_b64: base64 UTF-8 dish title (may be empty for cancel/clear)
  variant_b64: optional base64 UTF-8 recipe variation name (e.g. "в эйр фраере")
"""
from __future__ import annotations

import base64
import fcntl
import json
import os
import pathlib
import sys
import time

OUT = pathlib.Path("/config/www/kitchen/cooking.json")
LOCK = pathlib.Path("/config/www/kitchen/cooking.json.lock")


def now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def d64(x: str) -> str:
    x = (x or "").strip()
    if not x:
        return ""
    try:
        return base64.b64decode(x).decode("utf-8", errors="replace").strip()
    except Exception:
        return ""


def read_unlocked() -> dict:
    if not OUT.is_file():
        return {"state": "idle", "updated": now_iso()}
    try:
        data = json.loads(OUT.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {"state": "idle", "updated": now_iso()}
    if not isinstance(data, dict):
        return {"state": "idle", "updated": now_iso()}
    return data


def write_unlocked(data: dict) -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, OUT)


def with_lock(mutator):
    LOCK.parent.mkdir(parents=True, exist_ok=True)
    with LOCK.open("a+") as lf:
        fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
        cur = read_unlocked()
        out = mutator(cur)
        write_unlocked(cur)
        fcntl.flock(lf.fileno(), fcntl.LOCK_UN)
    return out


def main() -> int:
    args = list(sys.argv[1:]) + ["", "", "", ""]
    op = (args[0] or "").strip().lower()
    key = (args[1] or "").strip()
    dish = d64(args[2])
    variant = d64(args[3])

    if op == "start":
        ts = int(time.time())

        def mut(_cur):
            _cur.clear()
            _cur.update(
                {
                    "state": "cooking",
                    "key": key,
                    "dish": dish,
                    "variant": variant,
                    "start": ts,
                    "updated": now_iso(),
                }
            )
            return {"ok": True, "op": op, "state": "cooking"}

        print(json.dumps(with_lock(mut), ensure_ascii=False))
        return 0

    if op == "done":
        ts = int(time.time())

        def mut_done(cur):
            prev_start = cur.get("start")
            if not isinstance(prev_start, (int, float)) or prev_start <= 0:
                prev_start = ts
            prev_key = key or str(cur.get("key") or "")
            prev_dish = dish or str(cur.get("dish") or "")
            prev_variant = variant or str(cur.get("variant") or "")
            cur.clear()
            cur.update(
                {
                    "state": "review",
                    "key": prev_key,
                    "dish": prev_dish,
                    "variant": prev_variant,
                    "start": int(prev_start),
                    "ts": ts,
                    "updated": now_iso(),
                }
            )
            return {"ok": True, "op": op, "state": "review"}

        print(json.dumps(with_lock(mut_done), ensure_ascii=False))
        return 0

    if op == "cancel":

        def mut_cancel(cur):
            if cur.get("state") == "review":
                return {"ok": True, "op": op, "state": "review", "kept": True}
            cur.clear()
            cur.update({"state": "idle", "updated": now_iso()})
            return {"ok": True, "op": op, "state": "idle"}

        print(json.dumps(with_lock(mut_cancel), ensure_ascii=False))
        return 0

    if op == "clear":

        def mut_clear(cur):
            cur.clear()
            cur.update({"state": "idle", "updated": now_iso()})
            return {"ok": True, "op": op, "state": "idle"}

        print(json.dumps(with_lock(mut_clear), ensure_ascii=False))
        return 0

    print(json.dumps({"ok": False, "error": "unknown op"}, ensure_ascii=False))
    return 1


if __name__ == "__main__":
    sys.exit(main())
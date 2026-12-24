#!/usr/bin/env python3
"""Sidecar tags (who / recipe) for HA todo.shopping_list items.

Called by HA shell_command kitchen_shopping_meta:
  shopping_meta.py set <uid> <by> <recipe>
  shopping_meta.py del <uid> <by> <recipe>   # by/recipe ignored
  shopping_meta.py prune <live_uids_csv>
  shopping_meta.py text <item_text> <by> <recipe>
"""
from __future__ import annotations

import fcntl
import json
import os
import pathlib
import sys
import time

META = pathlib.Path("/config/www/kitchen/shopping_meta.json")
LOCK = META.with_suffix(META.suffix + ".lock")


def _now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def _empty() -> dict:
    return {"who": [], "by_uid": {}, "by_text": {}}


def _read_unlocked() -> dict:
    if not META.is_file():
        return _empty()
    try:
        data = json.loads(META.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return _empty()
    if not isinstance(data, dict):
        return _empty()
    data.setdefault("who", [])
    data.setdefault("by_uid", {})
    data.setdefault("by_text", {})
    return data


def _write_unlocked(data: dict) -> None:
    META.parent.mkdir(parents=True, exist_ok=True)
    tmp = META.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, META)


def with_meta(mutator):
    LOCK.parent.mkdir(parents=True, exist_ok=True)
    with LOCK.open("a+") as lf:
        fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
        data = _read_unlocked()
        out = mutator(data)
        _write_unlocked(data)
        fcntl.flock(lf.fileno(), fcntl.LOCK_UN)
    return out


def set_uid(uid: str, by: str, recipe: str) -> dict:
    if not uid:
        return {"ok": False, "error": "uid required"}

    def mut(data):
        data["by_uid"][uid] = {"by": by or "", "recipe": recipe or "", "ts": _now_iso()}
        return {"ok": True, "op": "set", "uid": uid}

    return with_meta(mut)


def del_uid(uid: str) -> dict:
    if not uid:
        return {"ok": False, "error": "uid required"}

    def mut(data):
        data["by_uid"].pop(uid, None)
        return {"ok": True, "op": "del", "uid": uid}

    return with_meta(mut)


def prune_uids(live: set[str]) -> dict:
    def mut(data):
        stale = [k for k in list(data["by_uid"]) if k not in live]
        for k in stale:
            data["by_uid"].pop(k, None)
        return {"ok": True, "op": "prune", "removed": len(stale)}

    return with_meta(mut)


def set_text(item_text: str, by: str, recipe: str) -> dict:
    key = (item_text or "").strip().lower()
    if not key:
        return {"ok": False, "error": "item text required"}

    def mut(data):
        data["by_text"][key] = {"by": by or "", "recipe": recipe or "", "ts": _now_iso()}
        return {"ok": True, "op": "text", "item": key}

    return with_meta(mut)


def main() -> int:
    op = (sys.argv[1] if len(sys.argv) > 1 else "").strip().lower()
    if op == "set":
        res = set_uid(
            sys.argv[2] if len(sys.argv) > 2 else "",
            sys.argv[3] if len(sys.argv) > 3 else "",
            sys.argv[4] if len(sys.argv) > 4 else "",
        )
    elif op == "del":
        res = del_uid(sys.argv[2] if len(sys.argv) > 2 else "")
    elif op == "prune":
        raw = sys.argv[2] if len(sys.argv) > 2 else ""
        live = {a.strip() for a in raw.split(",") if a.strip()}
        res = prune_uids(live)
    elif op == "text":
        res = set_text(
            sys.argv[2] if len(sys.argv) > 2 else "",
            sys.argv[3] if len(sys.argv) > 3 else "",
            sys.argv[4] if len(sys.argv) > 4 else "",
        )
    else:
        res = {"ok": False, "error": "usage: set|del|prune|text ..."}
    print(json.dumps(res, ensure_ascii=False))
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
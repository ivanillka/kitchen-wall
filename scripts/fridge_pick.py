#!/usr/bin/env python3
"""Kitchen Wall: pick one fresh fridge announcement (no repeats, smart rotation).

When the fridge door opens, a Home Assistant automation builds the candidate list from live
state and calls this script. The script keeps a small JSON store of what has already been said
(per item key) and returns ONE item that was not shown yet. When every candidate has been shown
recently it rotates by least-recently-shown, so the same phrase never repeats until the whole
pool has been used. Duplicates across days are prevented by date/state based keys built in the
automation (e.g. "exp:<product>:<best_before>" or "baby_age:2026-12-21").

Usage:  fridge_pick.py <base64(JSON)> [--out PATH]

Payload keys (all optional except items):
  now               epoch milliseconds (the automation passes now().timestamp()*1000)
  min_gap_minutes   do not say anything if the previous pick is younger than this (default 3)
  default_ttl_hours how long a shown key stays "fresh" (default 24)
  items             [{"key": "...", "text": "...", "ttl_hours": 72}, ...] in preferred order

Output: one line of JSON on stdout, always exit code 0:
  {"ok": true, "key": "...", "text": "...", "fresh": true, "left": 3}
  {"ok": false, "reason": "gap", "wait_s": 42}
  {"ok": false, "reason": "empty"}

Store: /config/kitchen_fridge_queue.json (env FRIDGE_PICK_STORE overrides the path) holds
{"seen": {key: ts_ms}, "last_ts": ms, "last_key": "..."} and is written atomically.
"""
from __future__ import annotations

import base64
import json
import os
import pathlib
import sys
import time

STORE = pathlib.Path(os.environ.get("FRIDGE_PICK_STORE", "/config/kitchen_fridge_queue.json"))
MAX_TEXT = 200
MAX_ITEMS = 60


def _load(path: pathlib.Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001 - missing or broken store starts clean
        return {"seen": {}, "last_ts": 0, "last_key": ""}
    if not isinstance(data, dict):
        return {"seen": {}, "last_ts": 0, "last_key": ""}
    seen = data.get("seen")
    return {
        "seen": {str(k): int(v) for k, v in seen.items() if isinstance(v, (int, float))} if isinstance(seen, dict) else {},
        "last_ts": int(data.get("last_ts") or 0),
        "last_key": str(data.get("last_key") or ""),
    }


def _save(path: pathlib.Path, state: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def _clip(value, size: int = MAX_TEXT) -> str:
    return " ".join(str(value or "").split())[:size]


def _clean_items(raw) -> list[dict]:
    items: list[dict] = []
    if not isinstance(raw, (list, tuple)):
        return items
    for it in raw:
        if not isinstance(it, dict):
            continue
        key = _clip(it.get("key"), 160)
        text = _clip(it.get("text"))
        if not key or not text:
            continue
        try:
            ttl = float(it.get("ttl_hours") or 0)
        except (TypeError, ValueError):
            ttl = 0.0
        items.append({"key": key, "text": text, "ttl_hours": ttl})
        if len(items) >= MAX_ITEMS:
            break
    return items


def pick(payload: dict, state: dict, path: pathlib.Path) -> dict:
    now = int(payload.get("now") or time.time() * 1000)
    try:
        gap_s = max(0.0, float(payload.get("min_gap_minutes", 3)) * 60.0)
    except (TypeError, ValueError):
        gap_s = 180.0
    try:
        default_ttl_h = max(0.1, float(payload.get("default_ttl_hours", 24)))
    except (TypeError, ValueError):
        default_ttl_h = 24.0

    last_ts = int(state.get("last_ts") or 0)
    if last_ts and gap_s and (now - last_ts) < gap_s * 1000:
        return {"ok": False, "reason": "gap", "wait_s": int(gap_s - (now - last_ts) / 1000)}

    items = _clean_items(payload.get("items"))
    if not items:
        return {"ok": False, "reason": "empty"}

    seen = dict(state.get("seen") or {})
    # prune keys that are past their own ttl (item specific or the default)
    ttl_ms = {it["key"]: (it["ttl_hours"] or default_ttl_h) * 3600_000 for it in items}
    pruned = {}
    for k, ts in seen.items():
        limit = ttl_ms.get(k, default_ttl_h * 3600_000)
        if now - ts < limit:
            pruned[k] = ts
    seen = pruned

    # first unseen item keeps the automation's preferred order; if all were shown, the
    # least-recently-shown one goes next (a full rotation, never the same twice in a row)
    chosen = None
    fresh = False
    for it in items:
        if it["key"] not in seen:
            chosen = it
            fresh = True
            break
    if chosen is None:
        chosen = min(items, key=lambda it: seen.get(it["key"], 0))

    seen[chosen["key"]] = now
    state["seen"] = seen
    state["last_ts"] = now
    state["last_key"] = chosen["key"]
    _save(path, state)
    left = sum(1 for it in items if it["key"] not in seen)
    return {"ok": True, "key": chosen["key"], "text": chosen["text"], "fresh": fresh, "left": left}


def main(argv: list[str]) -> int:
    args = list(argv)
    out = STORE
    if "--out" in args:
        i = args.index("--out")
        if i + 1 < len(args):
            out = pathlib.Path(args[i + 1])
            del args[i : i + 2]
    if not args:
        print(json.dumps({"ok": False, "reason": "usage"}))
        return 0
    raw = args[0].strip()
    try:
        payload = json.loads(base64.b64decode(raw + "=" * (-len(raw) % 4)).decode("utf-8"))
        if not isinstance(payload, dict):
            raise ValueError("payload is not an object")
    except Exception as exc:  # noqa: BLE001 - any bad payload must not crash the caller
        print(json.dumps({"ok": False, "reason": "bad payload: " + str(exc)[:80]}))
        return 0
    state = _load(out)
    print(json.dumps(pick(payload, state, out), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

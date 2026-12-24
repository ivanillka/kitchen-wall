#!/usr/bin/env python3
"""Persist kitchen step timers for HA announcements and wall chips.

State: /config/www/kitchen/cook_timers.json
  {"timers":[{"id","key","step","label","dur","endsAt"}],"due":null|{...},"ts":<int seconds>}

CLI: cook_timers.py <op> [args...]
  set <id> <key_b64> <step> <label_b64> <dur> <endsAt_ms>
  del <id>
  due
  ack <id>
  clear <key_b64>
  brief
"""
from __future__ import annotations

import base64
import json
import os
import pathlib
import sys
import time

OUT = pathlib.Path(os.environ.get("COOK_TIMERS_OUT", "/config/www/kitchen/cook_timers.json"))


def d64(x: str) -> str:
    x = (x or "").strip()
    if not x:
        return ""
    try:
        return base64.b64decode(x).decode("utf-8", errors="replace").strip()
    except Exception:
        return ""


def empty_state() -> dict:
    return {"timers": [], "due": None, "ts": int(time.time())}


def read_state() -> dict:
    if not OUT.is_file():
        return empty_state()
    try:
        data = json.loads(OUT.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return empty_state()
    if not isinstance(data, dict):
        return empty_state()
    if not isinstance(data.get("timers"), list):
        data["timers"] = []
    if "due" not in data:
        data["due"] = None
    return data


def write_state(data: dict) -> None:
    data["ts"] = int(time.time())
    OUT.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, OUT)


def now_ms() -> int:
    return int(time.time() * 1000)


def prune_stale_timers(data: dict, now: int | None = None) -> None:
    now = now if now is not None else now_ms()
    cutoff = now - 60000
    kept: list[dict] = []
    for t in data.get("timers") or []:
        if not isinstance(t, dict):
            continue
        try:
            ends = int(t.get("endsAt") or 0)
        except (TypeError, ValueError):
            continue
        if ends >= cutoff:
            kept.append(t)
    data["timers"] = kept


def timer_key(t: dict) -> str:
    return str(t.get("key") or "")


def due_json(due: dict | None) -> str:
    if due and isinstance(due, dict) and due.get("id"):
        return json.dumps(
            {
                "id": str(due.get("id") or ""),
                "label": str(due.get("label") or ""),
                "key": str(due.get("key") or ""),
                "step": due.get("step"),
            },
            ensure_ascii=False,
        )
    return json.dumps({"id": ""}, ensure_ascii=False)


def cmd_set(
    tid: str,
    key_b64: str,
    step_s: str,
    label_b64: str,
    dur_s: str,
    ends_s: str,
) -> int:
    tid = (tid or "").strip()
    if not tid:
        print(json.dumps({"id": ""}, ensure_ascii=False))
        return 0
    key = d64(key_b64)
    label = d64(label_b64)
    try:
        step = int(step_s or 0)
    except ValueError:
        step = 0
    try:
        dur = int(dur_s or 0)
    except ValueError:
        dur = 0
    try:
        ends_at = int(ends_s or 0)
    except ValueError:
        ends_at = 0

    data = read_state()
    now = now_ms()
    prune_stale_timers(data, now)
    entry = {
        "id": tid,
        "key": key,
        "step": step,
        "label": label,
        "dur": dur,
        "endsAt": ends_at,
    }
    timers = data.setdefault("timers", [])
    for i, t in enumerate(timers):
        if isinstance(t, dict) and str(t.get("id") or "") == tid:
            timers[i] = entry
            break
    else:
        timers.append(entry)
    write_state(data)
    return 0


def cmd_del(tid: str) -> int:
    tid = (tid or "").strip()
    data = read_state()
    data["timers"] = [
        t
        for t in data.get("timers") or []
        if isinstance(t, dict) and str(t.get("id") or "") != tid
    ]
    due = data.get("due")
    if isinstance(due, dict) and str(due.get("id") or "") == tid:
        data["due"] = None
    write_state(data)
    return 0


def cmd_due() -> int:
    data = read_state()
    now = now_ms()
    prune_stale_timers(data, now)
    due = data.get("due")
    if not (isinstance(due, dict) and due.get("id")):
        data["due"] = None
        best: dict | None = None
        best_ends = 0
        for t in data.get("timers") or []:
            if not isinstance(t, dict) or not t.get("id"):
                continue
            try:
                ends = int(t.get("endsAt") or 0)
            except (TypeError, ValueError):
                continue
            if ends <= now - 500:
                if best is None or ends < best_ends:
                    best = t
                    best_ends = ends
        if best:
            data["due"] = {
                "id": str(best.get("id") or ""),
                "label": str(best.get("label") or ""),
                "key": timer_key(best),
                "step": best.get("step"),
            }
    write_state(data)
    print(due_json(data.get("due")))
    return 0


def cmd_ack(tid: str) -> int:
    tid = (tid or "").strip()
    data = read_state()
    due = data.get("due")
    if isinstance(due, dict) and str(due.get("id") or "") == tid:
        data["due"] = None
    data["timers"] = [
        t
        for t in data.get("timers") or []
        if isinstance(t, dict) and str(t.get("id") or "") != tid
    ]
    write_state(data)
    return 0


def fmt_left(sec: int) -> str:
    sec = max(0, int(sec))
    return f"{sec // 60}:{sec % 60:02d}"


def cmd_brief() -> int:
    data = read_state()
    now = now_ms()
    due = data.get("due")
    due_id = ""
    if isinstance(due, dict) and due.get("id"):
        due_id = str(due.get("id") or "")
    by_id: dict[str, dict] = {}
    for t in data.get("timers") or []:
        if isinstance(t, dict) and t.get("id"):
            by_id[str(t.get("id") or "")] = t
    parts: list[str] = []
    shown: set[str] = set()
    for t in data.get("timers") or []:
        if not isinstance(t, dict) or not t.get("id"):
            continue
        tid = str(t.get("id") or "")
        label = str(t.get("label") or "таймер")
        if t.get("paused"):
            parts.append(f"{label} (пауза)")
            shown.add(tid)
            continue
        try:
            ends = int(t.get("endsAt") or 0)
        except (TypeError, ValueError):
            ends = 0
        if due_id and tid == due_id:
            parts.append(f"{label} {fmt_left(0)}")
            shown.add(tid)
        elif ends > now:
            left_sec = max(0, (ends - now + 999) // 1000)
            parts.append(f"{label} {fmt_left(left_sec)}")
            shown.add(tid)
    if due_id and due_id not in shown:
        t = by_id.get(due_id)
        label = str((due or {}).get("label") or "таймер")
        if t:
            label = str(t.get("label") or label)
        parts.append(f"{label} {fmt_left(0)}")
    print("таймеров нет" if not parts else ", ".join(parts))
    return 0


def cmd_clear(key_b64: str) -> int:
    key = d64(key_b64)
    data = read_state()
    data["timers"] = [
        t
        for t in data.get("timers") or []
        if isinstance(t, dict) and timer_key(t) != key
    ]
    due = data.get("due")
    if isinstance(due, dict) and str(due.get("key") or "") == key:
        data["due"] = None
    write_state(data)
    return 0


def main() -> int:
    args = list(sys.argv[1:]) + ["", "", "", "", "", ""]
    op = (args[0] or "").strip().lower()
    try:
        if op == "set":
            return cmd_set(args[1], args[2], args[3], args[4], args[5], args[6])
        if op == "del":
            return cmd_del(args[1])
        if op == "due":
            return cmd_due()
        if op == "ack":
            return cmd_ack(args[1])
        if op == "clear":
            return cmd_clear(args[1])
        if op == "brief":
            return cmd_brief()
    except Exception:
        if op == "due":
            print(json.dumps({"id": ""}, ensure_ascii=False))
        return 0
    if op == "due":
        print(json.dumps({"id": ""}, ensure_ascii=False))
    if op == "brief":
        print("таймеров нет")
    return 0


if __name__ == "__main__":
    sys.exit(main())
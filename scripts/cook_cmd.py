#!/usr/bin/env python3
"""Kitchen cook overlay: voice-command mailbox for cook.html.

Writes /config/www/kitchen/cook_cmd.json atomically (tmp + os.replace):
  {"cmd": "<cmd>", "ts": <int ms>}

Usage: cook_cmd.py <cmd>

Commands: next, prev, repeat, cancel_timer, check_ready, timer <N> (N may be a Russian word),
find_step <query>, amount <query> (free-text, max 80 chars).
Empty or invalid input: exit 0, write nothing.
"""
from __future__ import annotations

import json
import os
import pathlib
import re
import sys
import time

OUT = pathlib.Path("/config/www/kitchen/cook_cmd.json")

SIMPLE = frozenset({"next", "prev", "repeat", "cancel_timer", "check_ready"})

RU_NUM = {
    "один": 1,
    "одна": 1,
    "одно": 1,
    "два": 2,
    "две": 2,
    "три": 3,
    "четыре": 4,
    "пять": 5,
    "шесть": 6,
    "семь": 7,
    "восемь": 8,
    "девять": 9,
    "десять": 10,
    "пятнадцать": 15,
    "двадцать": 20,
}


def parse_minutes(token: str) -> float | None:
    raw = " ".join(str(token or "").strip().lower().split())
    if not raw:
        return None
    if "полчаса" in raw:
        return 30.0
    if "полминуты" in raw:
        return 0.5
    if raw in RU_NUM:
        return float(RU_NUM[raw])
    raw = raw.replace(",", ".")
    if re.fullmatch(r"\d+(?:\.\d+)?", raw):
        return float(raw)
    return None


def normalize_cmd(raw: str) -> str | None:
    cmd = " ".join(str(raw or "").strip().split())
    if not cmd:
        return None
    low = cmd.lower()
    if low in SIMPLE:
        return low
    m = re.match(r"^(find_step|amount)\s+(.+)$", low, re.I)
    if m:
        prefix = m.group(1).lower()
        arg = " ".join(m.group(2).split())
        arg = arg.strip("\"'")
        arg = arg[:80]
        if arg:
            return f"{prefix} {arg}"
        return None
    m = re.match(r"^timer\s+(.+)$", low, re.I)
    if not m:
        return None
    minutes = parse_minutes(m.group(1))
    if minutes is None or minutes <= 0:
        return None
    if minutes == int(minutes):
        return f"timer {int(minutes)}"
    return f"timer {minutes}"


def write_cmd(cmd: str, out: pathlib.Path) -> None:
    payload = {"cmd": cmd, "ts": int(time.time() * 1000)}
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, out)


def main() -> int:
    args = sys.argv[1:]
    raw = " ".join(args).strip()
    cmd = normalize_cmd(raw)
    if not cmd:
        return 0
    write_cmd(cmd, OUT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
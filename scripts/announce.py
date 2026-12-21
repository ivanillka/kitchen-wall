#!/usr/bin/env python3
"""Kitchen Wall: write the announce payload that wall.html shows in Franky's bubble.

The announce is plain JSON (text + chime + category) written to the web root:
  /local/kitchen/announce.json

Usage:  announce.py <base64(JSON)> [--out PATH]

Payload:
  {"ts": <ms>, "chime": "up|down|auto|none", "category": "normal", "text": "…"}

Normalisation is done here (not in Jinja) so sloppy automation calls cannot write junk.

Env: ANNOUNCE_OUT overrides the output path (default /config/www/kitchen/announce.json).
"""
from __future__ import annotations

import base64
import json
import os
import pathlib
import sys
import time

MAX_TEXT = 400
MAX_CATEGORY = 24
VALID_CHIMES = frozenset({"up", "down", "auto", "none"})

OUT = pathlib.PurePosixPath(os.environ.get("ANNOUNCE_OUT", "/config/www/kitchen/announce.json"))


def _clip(value, size: int) -> str:
    return " ".join(str(value or "").split())[:size]


def normalize(payload) -> dict:
    data = payload if isinstance(payload, dict) else {}
    try:
        ts = int(data.get("ts") or 0) or int(time.time() * 1000)
    except (TypeError, ValueError):
        ts = int(time.time() * 1000)
    chime = str(data.get("chime") or "up").strip().lower()
    if chime not in VALID_CHIMES:
        chime = "up"
    return {
        "ts": ts,
        "chime": chime,
        "category": _clip(data.get("category"), MAX_CATEGORY) or "normal",
        "text": str(data.get("text") or "").strip()[:MAX_TEXT],
    }


def write_announce(announce: dict, out: pathlib.PurePosixPath) -> None:
    target = pathlib.Path(str(out))
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".tmp")
    tmp.write_text(json.dumps(announce, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, target)


def main(argv: list[str]) -> int:
    args = list(argv)
    out = OUT
    if "--out" in args:
        i = args.index("--out")
        out = pathlib.PurePosixPath(args[i + 1])
        del args[i : i + 2]
    if not args:
        print("usage: announce.py <base64(JSON)> [--out PATH]", file=sys.stderr)
        return 2

    raw = args[0].strip()
    try:
        payload = json.loads(base64.b64decode(raw + "=" * (-len(raw) % 4)).decode("utf-8"))
    except Exception as exc:  # noqa: BLE001 - any bad payload must not crash the caller
        print(f"announce: bad payload: {exc}", file=sys.stderr)
        return 1

    announce = normalize(payload)
    if not announce["text"]:
        print("announce: empty text, announce not written", file=sys.stderr)
        return 1
    write_announce(announce, out)
    print(json.dumps({"ok": True, "ts": announce["ts"], "category": announce["category"]}))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
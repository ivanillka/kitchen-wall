#!/usr/bin/env python3
"""Kitchen Wall — write the answer card that wall.html shows after a voice turn.

The card is plain JSON (text + clickable next-action chips) written to the web root, so the
wall page can fetch it without any extra API:   /local/kitchen/wall_card.json

Usage:  wall_card.py <base64(JSON)> [--out PATH]

Payload (all keys optional except text):
  {"ts": <ms>, "ttl": <seconds>, "icon": "🍳", "title": "Поварёнок",
   "text": "Нашла 3 рецепта…",
   "choices": [{"label": "Открыть рецепт", "prompt": "Открой рецепт гратен"}]}

Normalisation is done here (not in Jinja) so a sloppy LLM tool call can never write a
malformed card: everything is stringified, clipped and capped.

Env: WALL_CARD_OUT overrides the output path (default /config/www/kitchen/wall_card.json).
"""
from __future__ import annotations

import base64
import json
import os
import pathlib
import sys
import time

MAX_TEXT = 600
MAX_TITLE = 60
MAX_CHOICES = 6
MAX_LABEL = 48
MAX_PROMPT = 200
MIN_TTL, MAX_TTL, DEF_TTL = 20, 1800, 240

OUT = pathlib.PurePosixPath(os.environ.get("WALL_CARD_OUT", "/config/www/kitchen/wall_card.json"))


def _clip(value, size: int) -> str:
    return " ".join(str(value or "").split())[:size]


def _choice(item) -> dict | None:
    """One choice from a dict, from 'Label => phrase' or from a bare label."""
    if isinstance(item, dict):
        label = item.get("label") or item.get("title") or item.get("text") or ""
        prompt = item.get("prompt") or item.get("say") or item.get("text") or label
    else:
        text = str(item or "")
        if "=>" in text:
            label, prompt = text.split("=>", 1)
        else:
            label = prompt = text
    label = _clip(label, MAX_LABEL)
    if not label or label.lower() in ("none", "null", "undefined"):
        return None
    return {"label": label, "prompt": _clip(prompt, MAX_PROMPT) or label}


def _choices(raw) -> list[dict]:
    if isinstance(raw, str):
        raw = raw.replace(";", "\n").replace("|", "\n").split("\n")
    elif isinstance(raw, dict):
        raw = [{"label": k, "prompt": v or k} for k, v in raw.items()]
    if not isinstance(raw, (list, tuple)):
        return []
    out: list[dict] = []
    for item in raw:
        choice = _choice(item)
        if choice:
            out.append(choice)
        if len(out) >= MAX_CHOICES:
            break
    return out


def normalize(payload) -> dict:
    data = payload if isinstance(payload, dict) else {}
    try:
        ttl = int(float(data.get("ttl") or DEF_TTL))
    except (TypeError, ValueError):
        ttl = DEF_TTL
    try:
        ts = int(data.get("ts") or 0) or int(time.time() * 1000)
    except (TypeError, ValueError):
        ts = int(time.time() * 1000)
    return {
        "ts": ts,
        "ttl": max(MIN_TTL, min(MAX_TTL, ttl)),
        "icon": str(data.get("icon") or "")[:8],
        "title": _clip(data.get("title"), MAX_TITLE),
        "text": str(data.get("text") or "").strip()[:MAX_TEXT],
        "choices": _choices(data.get("choices")),
    }


def write_card(card: dict, out: pathlib.PurePosixPath) -> None:
    target = pathlib.Path(str(out))
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".tmp")
    tmp.write_text(json.dumps(card, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, target)


def main(argv: list[str]) -> int:
    args = list(argv)
    out = OUT
    if "--out" in args:
        i = args.index("--out")
        out = pathlib.PurePosixPath(args[i + 1])
        del args[i : i + 2]
    if not args:
        print("usage: wall_card.py <base64(JSON)> [--out PATH]", file=sys.stderr)
        return 2

    raw = args[0].strip()
    try:
        payload = json.loads(base64.b64decode(raw + "=" * (-len(raw) % 4)).decode("utf-8"))
    except Exception as exc:  # noqa: BLE001 - any bad payload must not crash the caller
        print(f"wall_card: bad payload: {exc}", file=sys.stderr)
        return 1

    card = normalize(payload)
    if not card["text"]:
        print("wall_card: empty text, card not written", file=sys.stderr)
        return 1
    write_card(card, out)
    print(json.dumps({"ok": True, "ts": card["ts"], "choices": len(card["choices"])}))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

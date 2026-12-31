#!/usr/bin/env python3
"""Cooking session journal: upsert one entry in /config/www/kitchen/cook_log.jsonl.

Called by HA shell_command from the webhook fired by www/cook.html at the end of a cooking session
(packages/kitchen_cook_log.yaml). Text arguments arrive base64-encoded so quotes/newlines never break
the shell command line; the photo (base64 JPEG from the page canvas) is stored as
/config/www/kitchen/cook_photos/<ts>_<slug>.jpg.

argv: id k title_b64 ts mins steps timers rating tags_b64 note_b64 pending photo_b64 cover [variant_b64]

A later "add photo" from the recipe page comes back with the same id, so the entry is replaced in
place (never duplicated). Run with no arguments to print the current journal.
"""
import base64
import json
import os
import re
import sys

OUT = os.environ.get("COOK_LOG_OUT", "/config/www/kitchen/cook_log.jsonl")
PHOTO_DIR = os.environ.get("COOK_LOG_PHOTOS", "/config/www/kitchen/cook_photos")
IMG_DIR = os.environ.get("COOK_LOG_IMG", "/config/www/kitchen/img")


def d64(x: str) -> str:
    x = (x or "").strip()
    if not x:
        return ""
    try:
        return base64.b64decode(x).decode("utf-8", "replace")
    except Exception:
        return ""


def to_int(x: str, dflt: int = 0) -> int:
    try:
        return int(float(str(x).strip() or dflt))
    except ValueError:
        return dflt


def slugify(s: str, fallback: str = "dish") -> str:
    s = (s or "").lower()
    s = re.sub(r"[^0-9a-zа-яё]+", "-", s)
    s = s.strip("-")
    return s[:48] or fallback


def read_entries(path: str) -> list:
    if not os.path.isfile(path):
        return []
    out = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                out.append(json.loads(line))
            except ValueError:
                continue
    return out


def write_entries(path: str, entries: list) -> None:
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        for e in entries:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")
    os.replace(tmp, path)


def main() -> int:
    args = list(sys.argv[1:]) + [""] * (14 - len(sys.argv[1:]))
    eid = to_int(args[0])
    if not eid:
        print("cook_log: empty id")
        return 1
    ts = to_int(args[3])
    if not ts:
        ts = 0
    entry = {
        "id": eid,
        "k": args[1].strip(),
        "t": d64(args[2]).strip(),
        "ts": ts,
        "mins": to_int(args[4]),
        "steps": to_int(args[5]),
        "timers": to_int(args[6]),
        "rating": to_int(args[7]),
        "tags": [t.strip() for t in d64(args[8]).split(",") if t.strip()],
        "note": d64(args[9]).strip(),
        "pending": to_int(args[10]) != 0,
        "photo": None,
        "cover": to_int(args[12]) != 0,
        "variant": d64(args[13]).strip(),
    }

    entries = read_entries(OUT)
    old = next((e for e in entries if e.get("id") == eid), None)
    if old:
        # keep what the page did not send again (older photo, original timestamp)
        entry["ts"] = entry["ts"] or old.get("ts") or 0
        entry["photo"] = old.get("photo")
        if not entry.get("cover") and old.get("cover"):
            entry["cover"] = True
        if not entry["t"]:
            entry["t"] = old.get("t", "")

    photo_b64 = (args[11] or "").strip()
    if photo_b64:
        if "," in photo_b64[:64] and photo_b64.startswith("data:"):
            photo_b64 = photo_b64.split(",", 1)[1]
        pad = "=" * (-len(photo_b64) % 4)
        try:
            raw = base64.b64decode(photo_b64 + pad)
        except Exception:
            raw = b""
        if raw:
            os.makedirs(PHOTO_DIR, exist_ok=True)
            name = f"{entry['ts']}_{slugify(entry['k'])}.jpg"
            with open(os.path.join(PHOTO_DIR, name), "wb") as f:
                f.write(raw)
            entry["photo"] = name
            entry["pending"] = False
            if entry.get("cover") and entry["k"]:
                os.makedirs(IMG_DIR, exist_ok=True)
                with open(os.path.join(IMG_DIR, slugify(entry["k"]) + ".jpg"), "wb") as f:
                    f.write(raw)

    if old is not None:
        entries = [entry if e.get("id") == eid else e for e in entries]
    else:
        entries.append(entry)
    entries.sort(key=lambda e: e.get("ts") or 0)
    write_entries(OUT, entries)
    print(f"cook_log: id={eid} {entry['k']} mins={entry['mins']} rating={entry['rating']} photo={entry['photo']} n={len(entries)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

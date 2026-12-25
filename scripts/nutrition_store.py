#!/usr/bin/env python3
"""Per-product nutrition (kcal + B/J/U per 100 g) in nutrition.json — shared by scanner, vision, audit."""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import sys
import time

OUT = pathlib.Path(os.environ.get("NUTRITION_OUT", "/config/www/kitchen/nutrition.json"))


def _sane_kcal(v) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    if not (0 <= f <= 900):
        return None
    return round(f, 1)


def _sane_macro(v) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    if not (0 <= f <= 100):
        return None
    return round(f, 1)


def _read() -> dict:
    try:
        raw = json.loads(OUT.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            raw.setdefault("items", {})
            return raw
    except Exception:
        pass
    return {"updated": "", "items": {}}


def _write(doc: dict) -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    doc["updated"] = time.strftime("%Y-%m-%d %H:%M")
    tmp = OUT.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(OUT)


def get(pid) -> dict | None:
    item = (_read().get("items") or {}).get(str(pid))
    return dict(item) if isinstance(item, dict) else None


def upsert(
    pid,
    name,
    kcal=None,
    protein=None,
    fat=None,
    carbs=None,
    sugar=None,
    salt=None,
    src: str = "manual",
) -> dict | None:
    pid_s = str(pid)
    doc = _read()
    items = doc.setdefault("items", {})
    cur: dict = dict(items.get(pid_s) or {})

    if name and str(name).strip():
        cur["name"] = str(name).strip()[:200]

    for key, val, norm in (
        ("kcal", kcal, _sane_kcal),
        ("p", protein, _sane_macro),
        ("f", fat, _sane_macro),
        ("c", carbs, _sane_macro),
        ("sugar", sugar, _sane_macro),
        ("salt", salt, _sane_macro),
    ):
        if val is None or val == "":
            continue
        n = norm(val)
        if n is not None:
            cur[key] = n

    if not any(k in cur for k in ("kcal", "p", "f", "c", "sugar", "salt")):
        if not cur.get("name"):
            return None

    prev_src = items.get(pid_s, {}).get("src") if pid_s in items else None
    new_src = (src or "manual").strip() or "manual"
    if prev_src and prev_src != new_src:
        cur["src"] = "mixed"
    else:
        cur["src"] = new_src

    cur["ts"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    items[pid_s] = cur
    _write(doc)
    return cur


def _cli() -> int:
    ap = argparse.ArgumentParser(description="Upsert nutrition for a Grocy product id")
    ap.add_argument("--pid", type=int, required=True)
    ap.add_argument("--name", default="")
    ap.add_argument("--kcal", type=float, default=None)
    ap.add_argument("--p", dest="protein", type=float, default=None)
    ap.add_argument("--f", dest="fat", type=float, default=None)
    ap.add_argument("--c", dest="carbs", type=float, default=None)
    ap.add_argument("--src", default="manual")
    args = ap.parse_args()
    out = upsert(
        args.pid,
        args.name,
        kcal=args.kcal,
        protein=args.protein,
        fat=args.fat,
        carbs=args.carbs,
        src=args.src,
    )
    print(json.dumps(out or {}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(_cli())
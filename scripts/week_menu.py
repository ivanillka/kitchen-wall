#!/usr/bin/env python3
"""Build a weekly dinner menu from kitchen recipes.json.

Picks ``--days`` dinners starting today, avoids repeats within the last 14 days
(history in a local state file), writes an Obsidian note and uploads week_menu.json
to Home Assistant for the wall UI.

Usage
  python3 week_menu.py [--vault DIR] [--recipes PATH] [--ha URL] [--ssh HOST]
      [--days N] [--seed N] [--state PATH] [--dry-run]

Defaults match sync_recipes.py (vault ~/Documents/IvanOS, ha homeassistant.local:8123,
ssh alias \"ha\"). Recipes load from --recipes or from HA /local/kitchen/recipes.json
(urllib with ssh cat fallback).
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import random
import subprocess
import sys
import urllib.request
from datetime import date, datetime, timedelta

REMOTE_PATH = "/config/www/kitchen/week_menu.json"
RECIPES_REMOTE = "/config/www/kitchen/recipes.json"
WD_NAMES = ("Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс")
NOTE_REL = "03-Knowledge/Food/Меню на неделю.md"
HISTORY_KEEP_DAYS = 21
AVOID_REPEAT_DAYS = 14


def fetch_recipes(ha_url: str, ssh_host: str) -> list[dict]:
    try:
        url = f"{ha_url.rstrip('/')}/local/kitchen/recipes.json"
        with urllib.request.urlopen(url, timeout=20) as r:
            return json.loads(r.read().decode("utf-8"))
    except Exception as exc:  # noqa: BLE001
        if not ssh_host:
            raise RuntimeError(f"cannot fetch recipes from {ha_url}: {exc}") from exc
    out = subprocess.run(
        ["ssh", ssh_host, f"cat {RECIPES_REMOTE}"],
        capture_output=True,
        text=True,
        timeout=60,
    )
    if out.returncode != 0 or not out.stdout.strip():
        raise RuntimeError(
            f"cannot read {RECIPES_REMOTE}: {out.stderr.strip()[:200] or 'empty response'}"
        )
    return json.loads(out.stdout)


def load_recipes(path: pathlib.Path | None, ha_url: str, ssh_host: str) -> list[dict]:
    if path is not None:
        if not path.is_file():
            raise RuntimeError(f"recipes file not found: {path}")
        return json.loads(path.read_text(encoding="utf-8"))
    return fetch_recipes(ha_url, ssh_host)


def candidates(recipes: list[dict]) -> list[dict]:
    out: list[dict] = []
    for r in recipes:
        if not isinstance(r, dict):
            continue
        t = str(r.get("t") or "").strip()
        st = r.get("st") or []
        k = str(r.get("k") or "").strip()
        if not t or not k or not isinstance(st, list) or len(st) < 4:
            continue
        out.append(r)
    return out


def load_state(path: pathlib.Path) -> dict:
    if not path.is_file():
        return {"history": []}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {"history": []}
    if not isinstance(data, dict):
        return {"history": []}
    hist = data.get("history")
    if not isinstance(hist, list):
        hist = []
    return {"history": hist}


def prune_history(history: list, today: date) -> list[list[str]]:
    cutoff = today - timedelta(days=HISTORY_KEEP_DAYS)
    out: list[list[str]] = []
    for row in history:
        if not isinstance(row, (list, tuple)) or len(row) < 2:
            continue
        d_str, key = str(row[0]), str(row[1])
        try:
            d = date.fromisoformat(d_str)
        except ValueError:
            continue
        if d >= cutoff:
            out.append([d_str, key])
    return out


def recent_keys(history: list[list[str]], today: date) -> set[str]:
    """Recipe keys used on past days within the repeat window (not today or future)."""
    cutoff = today - timedelta(days=AVOID_REPEAT_DAYS)
    keys: set[str] = set()
    for d_str, key in history:
        try:
            d = date.fromisoformat(d_str)
        except ValueError:
            continue
        if cutoff <= d < today:
            keys.add(key)
    return keys


def history_past_only(history: list[list[str]], today: date) -> list[list[str]]:
    """Drop today and future entries so a same-day re-run replaces the current week."""
    out: list[list[str]] = []
    for d_str, key in history:
        try:
            d = date.fromisoformat(d_str)
        except ValueError:
            continue
        if d < today:
            out.append([d_str, key])
    return out


def pick_menu(
    pool: list[dict],
    history: list[list[str]],
    start: date,
    days: int,
    rng: random.Random,
) -> tuple[list[dict], list[list[str]]]:
    recent = recent_keys(history, start)
    used_menu: set[str] = set()
    new_hist: list[list[str]] = []
    menu_days: list[dict] = []
    for i in range(days):
        d = start + timedelta(days=i)
        d_str = d.isoformat()
        wd = WD_NAMES[d.weekday()]
        forbidden = recent | used_menu
        choices = [r for r in pool if r["k"] not in forbidden]
        if not choices:
            choices = [r for r in pool if r["k"] not in used_menu]
        if not choices:
            choices = list(pool)
        if not choices:
            raise RuntimeError("no recipe candidates with title and at least 4 steps")
        pick = rng.choice(choices)
        used_menu.add(pick["k"])
        new_hist.append([d_str, pick["k"]])
        menu_days.append({"date": d_str, "wd": wd, "k": pick["k"], "t": pick["t"]})
    return menu_days, new_hist


def format_obsidian(days: list[dict], updated: date) -> str:
    lines = [
        "# Меню на неделю",
        "",
        f"*обновлено {updated.strftime('%d.%m.%Y')}*",
        "",
        "| День | Блюдо |",
        "| --- | --- |",
    ]
    for row in days:
        d = date.fromisoformat(row["date"])
        day_col = f"{row['wd']} {d.strftime('%d.%m')}"
        title = str(row["t"]).replace("|", "\\|")
        lines.append(f"| {day_col} | {title} |")
    lines.extend(["", "Рецепты: 03-Knowledge/Food/Recipes", ""])
    return "\n".join(lines)


def upload_b64(data: dict, ssh_host: str) -> int:
    import base64

    raw = json.dumps(data, ensure_ascii=False, indent=1).encode("utf-8")
    payload = base64.b64encode(raw)
    cmd = (
        f"base64 -d > {REMOTE_PATH}.tmp && mv {REMOTE_PATH}.tmp {REMOTE_PATH} "
        f"&& wc -c < {REMOTE_PATH}"
    )
    out = subprocess.run(["ssh", ssh_host, cmd], input=payload, capture_output=True, timeout=180)
    if out.returncode != 0:
        raise RuntimeError(f"upload failed: {out.stderr.decode(errors='ignore')[:300]}")
    nbytes = int(out.stdout.decode().strip() or len(raw))
    return nbytes


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--vault", default=os.environ.get("KITCHEN_VAULT_ROOT", "~/Documents/IvanOS"))
    ap.add_argument("--recipes", default="", help="local recipes.json (default: fetch from HA)")
    ap.add_argument("--ha", default=os.environ.get("HA_URL", "http://homeassistant.local:8123"))
    ap.add_argument("--ssh", dest="ssh_host", default=os.environ.get("KITCHEN_SSH", "ha"))
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument(
        "--state",
        default=os.path.expanduser("~/.local/share/kitchen-wall/week_menu_state.json"),
    )
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    today = date.today()
    seed = args.seed if args.seed is not None else int(today.strftime("%Y%m%d"))
    rng = random.Random(seed)

    recipes_path = pathlib.Path(args.recipes).expanduser() if args.recipes else None
    try:
        recipes = load_recipes(recipes_path, args.ha, args.ssh_host)
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except Exception as exc:  # noqa: BLE001
        print(f"cannot load recipes: {exc}", file=sys.stderr)
        return 2

    pool = candidates(recipes)
    if not pool:
        print("no candidates: need recipes with title and at least 4 steps", file=sys.stderr)
        return 2

    state_path = pathlib.Path(args.state).expanduser()
    state = load_state(state_path)
    history = prune_history(state.get("history") or [], today)

    try:
        menu_days, new_entries = pick_menu(pool, history, today, args.days, rng)
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 2

    first = date.fromisoformat(menu_days[0]["date"])
    iso = first.isocalendar()
    week_label = f"{iso[0]}-W{iso[1]:02d}"
    payload = {
        "generated": datetime.now().astimezone().replace(microsecond=0).isoformat(),
        "week": week_label,
        "days": menu_days,
    }

    vault = pathlib.Path(args.vault).expanduser()
    note_path = vault / NOTE_REL
    note_text = format_obsidian(menu_days, today)

    for row in menu_days:
        d = date.fromisoformat(row["date"])
        print(f"{row['wd']} {d.strftime('%d.%m.%Y')}: {row['t']}")

    if args.dry_run:
        print("dry run: nothing written or uploaded")
        return 0

    note_path.parent.mkdir(parents=True, exist_ok=True)
    note_path.write_text(note_text, encoding="utf-8")
    print(f"wrote {note_path} ({len(note_text.encode('utf-8'))} bytes)")

    if not args.ssh_host:
        print("--ssh is empty: cannot upload week_menu.json", file=sys.stderr)
        return 2
    nbytes = upload_b64(payload, args.ssh_host)
    print(f"uploaded {nbytes} bytes to {args.ssh_host}:{REMOTE_PATH}")

    merged_hist = history_past_only(history, today) + new_entries
    merged_hist = prune_history(merged_hist, today)
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(
        json.dumps({"history": merged_hist}, ensure_ascii=False, indent=1),
        encoding="utf-8",
    )
    print(f"state {state_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

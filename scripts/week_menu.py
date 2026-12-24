#!/usr/bin/env python3
"""Build a weekly dinner menu from kitchen recipes.json.

Picks ``--days`` dinners starting today, avoids repeats within the last 14 days
(history in a local state file), writes an Obsidian note and uploads week_menu.json
to Home Assistant for the wall UI.

Usage
  python3 week_menu.py [--vault DIR] [--recipes PATH] [--ha URL] [--ssh HOST]
      [--days N] [--seed N] [--state PATH] [--baby-calendar PATH] [--dry-run]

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
import re
import subprocess
import sys
import urllib.request
from datetime import date, datetime, timedelta

REMOTE_PATH = "/config/www/kitchen/week_menu.json"
RECIPES_REMOTE = "/config/www/kitchen/recipes.json"
WD_NAMES = ("Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс")
NOTE_REL = "03-Knowledge/Food/Меню на неделю.md"
BABY_CAL_REL = "03-Knowledge/Food/Baby/Baby Meal Calendar.md"
HISTORY_KEEP_DAYS = 21
AVOID_REPEAT_DAYS = 14
MARK_SYMBOLS = (("✅", "done"), ("✈️", "trip"), ("🎄", "holiday"))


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


NON_DINNER_RE = re.compile(
    r"(?iu)\b(база|базу|заморозк\w*|заготовк\w*|бульон\w*|маринад\w*|заправк\w*|намазк\w*|соус\s+для|крем\s+для)\b"
)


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
        if NON_DINNER_RE.search(t):
            # bases, stocks, marinades and freezer preps are not dinners
            continue
        out.append(r)
    return out


def title_tokens(title: str) -> set[str]:
    """Stem-like tokens for similar-dish detection (Russian case endings)."""
    out: set[str] = set()
    for w in re.findall(r"\w+", title.lower()):
        if len(w) >= 4:
            out.add(w[:-3])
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


def _history_row_parts(row: list | tuple) -> tuple[str, str, str | None]:
    d_str = str(row[0])
    key = str(row[1])
    title = str(row[2]).strip() if len(row) >= 3 else None
    return d_str, key, title or None


def prune_history(history: list, today: date) -> list[list[str]]:
    cutoff = today - timedelta(days=HISTORY_KEEP_DAYS)
    out: list[list[str]] = []
    for row in history:
        if not isinstance(row, (list, tuple)) or len(row) < 2:
            continue
        d_str, key, title = _history_row_parts(row)
        try:
            d = date.fromisoformat(d_str)
        except ValueError:
            continue
        if d >= cutoff:
            entry: list[str] = [d_str, key]
            if title:
                entry.append(title)
            out.append(entry)
    return out


def recent_keys(history: list[list[str]], today: date) -> set[str]:
    """Recipe keys used on past days within the repeat window (not today or future)."""
    cutoff = today - timedelta(days=AVOID_REPEAT_DAYS)
    keys: set[str] = set()
    for row in history:
        d_str, key, _ = _history_row_parts(row)
        try:
            d = date.fromisoformat(d_str)
        except ValueError:
            continue
        if cutoff <= d < today:
            keys.add(key)
    return keys


def recent_similar_tokens(history: list[list[str]], today: date) -> set[str]:
    cutoff = today - timedelta(days=AVOID_REPEAT_DAYS)
    tokens: set[str] = set()
    for row in history:
        d_str, _, title = _history_row_parts(row)
        if not title:
            continue
        try:
            d = date.fromisoformat(d_str)
        except ValueError:
            continue
        if cutoff <= d < today:
            tokens |= title_tokens(title)
    return tokens


def history_past_only(history: list[list[str]], today: date) -> list[list[str]]:
    """Drop today and future entries so a same-day re-run replaces the current week."""
    out: list[list[str]] = []
    for row in history:
        d_str, key, title = _history_row_parts(row)
        try:
            d = date.fromisoformat(d_str)
        except ValueError:
            continue
        if d < today:
            entry: list[str] = [d_str, key]
            if title:
                entry.append(title)
            out.append(entry)
    return out


def _not_similar(r: dict, blocked: set[str]) -> bool:
    if not blocked:
        return True
    return not (title_tokens(str(r.get("t") or "")) & blocked)


def pick_menu(
    pool: list[dict],
    history: list[list[str]],
    start: date,
    days: int,
    rng: random.Random,
) -> tuple[list[dict], list[list[str]]]:
    recent = recent_keys(history, start)
    hist_similar = recent_similar_tokens(history, start)
    used_menu: set[str] = set()
    menu_similar: set[str] = set()
    new_hist: list[list[str]] = []
    menu_days: list[dict] = []
    for i in range(days):
        d = start + timedelta(days=i)
        d_str = d.isoformat()
        wd = WD_NAMES[d.weekday()]
        forbidden = recent | used_menu
        blocked_similar = hist_similar | menu_similar
        choices = [
            r for r in pool if r["k"] not in forbidden and _not_similar(r, blocked_similar)
        ]
        if not choices:
            choices = [r for r in pool if r["k"] not in forbidden]
        if not choices:
            choices = [r for r in pool if r["k"] not in used_menu and _not_similar(r, blocked_similar)]
        if not choices:
            choices = [r for r in pool if r["k"] not in used_menu]
        if not choices:
            choices = list(pool)
        if not choices:
            raise RuntimeError("no recipe candidates with title and at least 4 steps")
        pick = rng.choice(choices)
        used_menu.add(pick["k"])
        title = str(pick["t"])
        menu_similar |= title_tokens(title)
        new_hist.append([d_str, pick["k"], title])
        menu_days.append({"date": d_str, "wd": wd, "k": pick["k"], "t": title})
    return menu_days, new_hist


def parse_baby_calendar(text: str) -> dict[str, dict]:
    """Parse calendar table rows; key = DD.MM from the day column."""
    by_dm: dict[str, dict] = {}
    for line in text.splitlines():
        if not line.startswith("|"):
            continue
        line2 = line.replace("\\|", "\u00a6")
        parts = [p.strip().replace("\u00a6", "|") for p in line2.strip().strip("|").split("|")]
        if len(parts) < 6:
            continue
        m = re.match(r"([А-Яа-яA-Za-z]{2})\s+(\d{2})\.(\d{2})", parts[0])
        if not m:
            continue
        wd, dd, mm = m.group(1), m.group(2), m.group(3)
        dish_raw = parts[2]
        marks: list[str] = []
        for sym, tag in MARK_SYMBOLS:
            if sym in dish_raw:
                marks.append(tag)
        dish = dish_raw
        for sym, _tag in MARK_SYMBOLS:
            dish = dish.replace(sym, "")
        dish = dish.strip()
        portion = parts[3].strip()
        flag = parts[5].replace("**", "").strip()
        by_dm[f"{dd}.{mm}"] = {
            "wd": wd.strip("."),
            "dish": dish,
            "amt": portion,
            "flag": flag,
            "marks": marks,
        }
    return by_dm


def baby_menu_for_days(
    cal_by_dm: dict[str, dict],
    start: date,
    days: int,
) -> list[dict]:
    out: list[dict] = []
    for i in range(days):
        d = start + timedelta(days=i)
        d_str = d.isoformat()
        wd = WD_NAMES[d.weekday()]
        dm = d.strftime("%d.%m")
        row = cal_by_dm.get(dm)
        if row:
            out.append(
                {
                    "date": d_str,
                    "wd": wd,
                    "dish": row["dish"],
                    "amt": row["amt"],
                    "flag": row["flag"],
                    "marks": list(row["marks"]),
                }
            )
        else:
            out.append(
                {
                    "date": d_str,
                    "wd": wd,
                    "dish": "-",
                    "amt": "",
                    "flag": "",
                    "marks": [],
                }
            )
    return out


def _md_cell(s: str) -> str:
    return str(s).replace("|", "\\|")


def format_obsidian(
    days: list[dict],
    baby_days: list[dict],
    updated: date,
    *,
    baby_calendar_missing: bool = False,
) -> str:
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
        title = _md_cell(row["t"])
        lines.append(f"| {day_col} | {title} |")
    lines.extend(["", "## Детское меню", ""])
    if baby_calendar_missing:
        lines.append("Календарь прикорма не найден (`03-Knowledge/Food/Baby/Baby Meal Calendar.md`).")
        lines.append("")
    else:
        lines.extend(
            [
                "| День | Блюдо | Порция | Флаг |",
                "| --- | --- | --- | --- |",
            ]
        )
        for row in baby_days:
            d = date.fromisoformat(row["date"])
            day_col = f"{row['wd']} {d.strftime('%d.%m')}"
            dish = _md_cell(row["dish"] or "-")
            amt = _md_cell(row["amt"])
            flag = _md_cell(row["flag"])
            lines.append(f"| {day_col} | {dish} | {amt} | {flag} |")
        lines.append("")
    lines.extend(["Рецепты: 03-Knowledge/Food/Recipes", ""])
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
    ap.add_argument(
        "--baby-calendar",
        default="",
        help=f"baby meal calendar note (default: <vault>/{BABY_CAL_REL})",
    )
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    today = date.today()
    seed = args.seed if args.seed is not None else int(today.strftime("%Y%m%d"))
    rng = random.Random(seed)

    vault = pathlib.Path(args.vault).expanduser()
    baby_cal_path = (
        pathlib.Path(args.baby_calendar).expanduser()
        if args.baby_calendar
        else vault / BABY_CAL_REL
    )
    baby_calendar_missing = not baby_cal_path.is_file()
    cal_by_dm: dict[str, dict] = {}
    if not baby_calendar_missing:
        cal_by_dm = parse_baby_calendar(baby_cal_path.read_text(encoding="utf-8"))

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
    baby_days = baby_menu_for_days(cal_by_dm, today, args.days)
    payload = {
        "generated": datetime.now().astimezone().replace(microsecond=0).isoformat(),
        "week": week_label,
        "days": menu_days,
        "baby": baby_days,
    }

    note_path = vault / NOTE_REL
    note_text = format_obsidian(
        menu_days,
        baby_days,
        today,
        baby_calendar_missing=baby_calendar_missing,
    )

    for row, baby in zip(menu_days, baby_days, strict=True):
        d = date.fromisoformat(row["date"])
        b_dish = baby["dish"] if baby["dish"] and baby["dish"] != "-" else "-"
        print(f"{row['wd']} {d.strftime('%d.%m.%Y')}: {row['t']} | baby: {b_dish}")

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
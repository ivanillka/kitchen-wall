#!/usr/bin/env python3
"""recipe_commit.py - turns an APPROVED recipe idea into an Obsidian note and syncs it to the wall.

Run on the machine that has the Obsidian vault (laptop timer or by hand):

    recipe_commit.py                    # one pass: read recipe_idea.json, commit if status=approved
    recipe_commit.py --dry-run          # show what would be written, touch nothing
    recipe_commit.py --www URL --vault DIR --ha URL --token FILE --ssh HOST

Flow for a generated idea:
  1. build the vault note (front matter + ## Ingredients + ## Instructions) in the library format;
  2. refuse to overwrite an existing note with the same title;
  3. write the note, run sync_recipes.py (updates /config/www/kitchen/recipes.json + match rebuild);
  4. confirm the title is in the synced recipes.json and tell HA the idea is done.

A library idea (origin=library) already lives in the vault: it is just marked done.
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import pathlib
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

DEFAULT_WWW = "http://homeassistant.local:8123"
DONE_WEBHOOK = "kitchen_recipe_idea_done_61f4a8c2e7b3"

COURSE_EMOJI = {
    "завтрак": "🍳", "breakfast": "🍳", "суп": "🍲", "soup": "🍲", "салат": "🥗", "salad": "🥗",
    "гарнир": "🥔", "side": "🥔", "десерт": "🍰", "dessert": "🍰", "выпечка": "🥐", "baking": "🥐",
    "закуска": "🥟", "appetizer": "🥟", "напиток": "🥤", "drink": "🥤",
}


def fetch_json(www: str, name: str):
    url = www.rstrip("/") + "/local/kitchen/" + name + "?ts=" + str(int(datetime.datetime.now().timestamp() * 1000))
    try:
        with urllib.request.urlopen(url, timeout=15) as r:
            return json.loads(r.read().decode("utf-8"))
    except Exception:  # noqa: BLE001
        return None


def fetch_queue(www: str) -> list[dict]:
    """Approved ideas from the outbox; falls back to the single idea file (older HA side)."""
    inbox = fetch_json(www, "recipe_inbox.json")
    if isinstance(inbox, list):
        return [x for x in inbox if isinstance(x, dict) and x.get("id")]
    idea = fetch_json(www, "recipe_idea.json")
    if isinstance(idea, dict) and idea.get("status") == "approved" and idea.get("id"):
        return [idea]
    return []


def post_webhook(www: str, webhook_id: str, payload: dict) -> None:
    url = www.rstrip("/") + "/api/webhook/" + webhook_id
    req = urllib.request.Request(url, data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                                 headers={"Content-Type": "application/json"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                r.read()
            return
        except Exception:  # noqa: BLE001 - the commit already happened; a missed ping is not fatal
            time.sleep(1.5 * (attempt + 1))


def safe_filename(title: str) -> str:
    name = re.sub(r'[\\/:*?"<>|]+', " ", str(title)).strip().strip(".")
    return re.sub(r"\s+", " ", name)[:90] or "Recipe"


UNIT_DISPLAY = {"г": "г", "кг": "кг", "мл": "мл", "л": "л", "шт": "шт", "ч. л.": "ч. л.", "ст. л.": "ст. л.",
                "щепотка": "щепотка", "пучок": "пучок", "зубчик": "зубч.", "ломтик": "ломтик",
                "стакан": "стакан", "банка": "банка", "упаковка": "упаковка", "горсть": "горсть",
                "по вкусу": "по вкусу"}


def ingredient_line(row) -> str:
    if isinstance(row, dict):
        name, amt, unit = row.get("name"), row.get("amount"), row.get("unit")
    else:
        name, amt, unit = (list(row) + ["", "", ""])[:3]
    name = str(name or "").strip()
    amt = str(amt or "").strip()
    unit = str(unit or "").strip()
    disp = UNIT_DISPLAY.get(unit, unit)
    if disp == "по вкусу" or not amt:
        head = "по вкусу " if disp == "по вкусу" else ""
        return f"- {head}[[{name}|{name.lower()}]]"
    unit_txt = "" if disp in ("", "шт") else " " + disp
    return f"- {amt}{unit_txt} [[{name}|{name.lower()}]]"


def build_note(candidate: dict) -> str:
    title = str(candidate.get("title") or "").strip()
    course = str(candidate.get("course") or "Main dishes").strip()
    tags = [str(t).strip() for t in (candidate.get("tags") or []) if str(t).strip()]
    if "recipe" not in tags:
        tags.append("recipe")
    if "ai" not in tags:
        tags.append("ai")
    today = datetime.date.today().isoformat()
    lines = ["---", "type: recipe", f"course: {course}", "status: 🟡 idea", "tags:"]
    lines += [f"- {t}" for t in tags]
    lines += [
        f"difficulty: {candidate.get('difficulty') or '⭐'}",
        f"prep_time: {candidate.get('prep_time') or '10 min'}",
        f"cook_time: {candidate.get('cook_time') or '20 min'}",
        f"total_time: {candidate.get('total_time') or '30 min'}",
        f"servings: {candidate.get('servings') or 2}",
        f"source: {candidate.get('source') or 'generated'}",
        f"generated: {today}",
        "ingredients:",
    ]
    for row in candidate.get("ingredients") or []:
        nm = row.get("name") if isinstance(row, dict) else (row[0] if row else "")
        if nm:
            lines.append(f'  - "[[{nm}]]"')
    lines += ["---", ""]
    emoji = "🍽️"
    cl = course.lower()
    for key, e in COURSE_EMOJI.items():
        if key in cl:
            emoji = e
            break
    lines += [f"# {emoji} {title}", "", "## Ingredients:"]
    lines += [ingredient_line(r) for r in (candidate.get("ingredients") or []) if r]
    lines += ["", "## Instructions:"]
    for i, step in enumerate(candidate.get("steps") or [], 1):
        lines.append(f"{i}. {str(step).strip()}")
    notes = str(candidate.get("notes") or "").strip()
    if notes:
        lines += ["", "## Notes:", f"- {notes}"]
    lines.append("")
    return "\n".join(lines)


def run_sync(args: argparse.Namespace) -> tuple[bool, str]:
    cmd = [sys.executable, str(HERE / "sync_recipes.py"), "--vault", str(args.vault), "--ha", args.ha,
           "--token", str(args.token), "--ssh", args.ssh_host or ""]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=240)
    out = (r.stdout or "") + (r.stderr or "")
    return r.returncode == 0, out.strip()[-400:]


def recipe_in_www(www: str, title: str) -> bool:
    try:
        url = www.rstrip("/") + "/local/kitchen/recipes.json?ts=" + str(int(datetime.datetime.now().timestamp() * 1000))
        with urllib.request.urlopen(url, timeout=20) as r:
            data = json.loads(r.read().decode("utf-8"))
        return any(str(x.get("t", "")).strip().lower() == title.strip().lower() for x in data if isinstance(x, dict))
    except Exception:  # noqa: BLE001
        return False


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--www", default=os.environ.get("HA_URL", DEFAULT_WWW))
    ap.add_argument("--ha", dest="ha", default=os.environ.get("HA_URL", DEFAULT_WWW))
    ap.add_argument("--vault", default=os.environ.get("KITCHEN_VAULT", "~/Documents/IvanOS/03-Knowledge/Food/Recipes"))
    ap.add_argument("--token", default=os.environ.get("HA_TOKEN_FILE", "~/.config/ha-desktop/token"))
    ap.add_argument("--ssh", dest="ssh_host", default=os.environ.get("KITCHEN_SSH", "ha"))
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    queue = fetch_queue(args.www)
    if not queue:
        return 0
    rc = 0
    for idea in queue:
        rc = max(rc, commit_one(idea, args))
    return rc


def commit_one(idea: dict, args: argparse.Namespace) -> int:
    title = str(idea.get("title") or "").strip()
    origin = idea.get("origin")
    if origin == "library":
        if not args.dry_run:
            post_webhook(args.www, DONE_WEBHOOK, {"id": idea.get("id")})
        print(f"library recipe already in the vault: {title}")
        return 0
    cand = idea.get("candidate") or {}
    if not cand.get("title"):
        print("approved idea has no candidate payload")
        return 1
    note = build_note(cand)
    vault = pathlib.Path(os.path.expanduser(str(args.vault)))
    dest = vault / (safe_filename(title) + ".md")
    if dest.exists():
        print(f"note already exists, not overwriting: {dest}")
        if not args.dry_run:
            post_webhook(args.www, DONE_WEBHOOK, {"id": idea.get("id")})
        return 0
    if args.dry_run:
        print(f"would write {dest}\n" + note[:800])
        return 0
    vault.mkdir(parents=True, exist_ok=True)
    dest.write_text(note, encoding="utf-8")
    print(f"wrote {dest}")
    ok, out = run_sync(args)
    if not ok:
        print("sync failed: " + out)
        return 1
    if not recipe_in_www(args.www, title):
        print("sync finished but the title is not in recipes.json yet: " + out)
        return 1
    post_webhook(args.www, DONE_WEBHOOK, {"id": idea.get("id")})
    print(f"synced to the wall: {title}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

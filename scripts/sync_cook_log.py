#!/usr/bin/env python3
"""Pull the cooking journal from Home Assistant into the Obsidian vault.

cook.html (Kitchen Wall) posts a journal entry at the end of a cooking session; HA stores it in
/config/www/kitchen/cook_log.jsonl (+ /config/www/kitchen/cook_photos/*.jpg) via packages/kitchen_cook_log.yaml.
This script copies the photos into the vault and regenerates 03-Knowledge/Food/Cooking log.md.
It is idempotent: the note is rewritten from the jsonl, so a photo added later shows up on the next run.

    sync_cook_log.py --ssh ha --vault ~/Documents/IvanOS [--dry-run]
"""
import argparse
import subprocess
import sys
from pathlib import Path

REL_LOG = "03-Knowledge/Food/Cooking log.md"
REL_PHOTOS = "03-Knowledge/Food/Cooking photos"
REL_RECIPES = "03-Knowledge/Food/Recipes"

RATING = {5: "🔥 Отлично", 4: "👍 Хорошо", 3: "🙂 Нормально", 2: "🤔 Не очень", 1: "🤔 Не очень"}


def ssh_cat(host: str, path: str) -> bytes:
    r = subprocess.run(["ssh", host, f"cat '{path}' 2>/dev/null || true"], capture_output=True, timeout=120)
    return r.stdout


def fmt_when(ts: int) -> str:
    from datetime import datetime
    ts = ts or 0
    if ts > 10 ** 11:  # the page sends Date.now() milliseconds
        ts = ts / 1000.0
    return datetime.fromtimestamp(ts).strftime("%d.%m %H:%M")


def cell(s: str) -> str:
    return str(s or "").replace("|", "\\|").replace("\n", " ").strip()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ssh", default="ha", help="ssh host that can read /config/www/kitchen")
    ap.add_argument("--vault", default=str(Path.home() / "Documents/IvanOS"))
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    vault = Path(a.vault).expanduser()
    if not vault.is_dir():
        print(f"vault not found: {vault}", file=sys.stderr)
        return 1

    import json
    raw = ssh_cat(a.ssh, "/config/www/kitchen/cook_log.jsonl").decode("utf-8", "replace")
    entries = []
    for line in raw.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            entries.append(json.loads(line))
        except ValueError:
            continue
    if not entries:
        print("cook_log: no entries yet")
        return 0
    entries.sort(key=lambda e: e.get("ts") or 0, reverse=True)

    photos_dir = vault / REL_PHOTOS
    copied = 0
    for e in entries:
        name = e.get("photo")
        if not name:
            continue
        dst = photos_dir / name
        if dst.is_file():
            continue
        data = ssh_cat(a.ssh, f"/config/www/kitchen/cook_photos/{name}")
        if data:
            if not a.dry_run:
                photos_dir.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(data)
            copied += 1

    lines = [
        "# Журнал готовки",
        "",
        "_Обновляется автоматически: Kitchen Wall (cook.html) → Home Assistant → этот файл._",
        "",
        "| Когда | Блюдо | Сессия | Оценка | Заметки | Фото |",
        "|---|---|---|---|---|---|",
    ]
    for e in entries:
        title = e.get("t") or e.get("k") or "?"
        rec = vault / REL_RECIPES / f"{title}.md"
        dish = f"[[{title}]]" if rec.is_file() else title
        sess = f"{e.get('mins', 0)} мин"
        if e.get("variant"):
            sess += f" · вариант: {e.get('variant')}"
        if e.get("steps"):
            sess += f" · {e.get('steps')} шагов"
        if e.get("timers"):
            sess += f" · таймер {e.get('timers')}×"
        notes = []
        if e.get("tags"):
            notes.append(", ".join(e["tags"]))
        if e.get("note"):
            notes.append("«" + e["note"] + "»")
        photo = f"![[{e['photo']}]]" if e.get("photo") else ("фото позже" if e.get("pending") else "")
        lines.append(
            f"| {fmt_when(e.get('ts') or 0)} | {cell(dish)} | {cell(sess)} | {RATING.get(e.get('rating'), '')} | "
            f"{cell('; '.join(notes))} | {cell(photo)} |"
        )
    text = "\n".join(lines) + "\n"
    note = vault / REL_LOG
    old = note.read_text(encoding="utf-8") if note.is_file() else ""
    changed = text != old
    if changed and not a.dry_run:
        note.parent.mkdir(parents=True, exist_ok=True)
        note.write_text(text, encoding="utf-8")
    print(f"cook_log: {len(entries)} entries, photos copied {copied}, note {'updated' if changed else 'up to date'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

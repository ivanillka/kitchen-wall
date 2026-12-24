#!/usr/bin/env python3
"""Kitchen week menu snippets for Home Assistant command_line sensors.

Reads /config/www/kitchen/week_menu.json and prints today's planned dinner or baby dish.

Usage: menu_state.py today|baby
"""
from __future__ import annotations

import datetime
import json
import pathlib
import sys

PATH = pathlib.Path("/config/www/kitchen/week_menu.json")


def main() -> int:
    try:
        if len(sys.argv) != 2 or sys.argv[1] not in ("today", "baby"):
            return 0
        mode = sys.argv[1]
        if not PATH.is_file():
            return 0
        raw = PATH.read_text(encoding="utf-8")
        data = json.loads(raw)
        if not isinstance(data, dict):
            return 0
        today = datetime.date.today().isoformat()
        if mode == "today":
            entries = data.get("days")
            field = "t"
        else:
            entries = data.get("baby")
            field = "dish"
        if not isinstance(entries, list):
            return 0
        for ent in entries:
            if not isinstance(ent, dict):
                continue
            if ent.get("date") != today:
                continue
            val = ent.get(field)
            if val is not None:
                sys.stdout.write(str(val))
            break
    except Exception:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())

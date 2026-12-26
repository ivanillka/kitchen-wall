#!/usr/bin/env python3
"""One-line summary of expiring stock for voice intents (runs inside HA core).

Reads /config/www/kitchen/stock.json (written by the Kitchen Wall audit and
scanner) and prints a short Russian sentence: what expires today/tomorrow or
is already overdue. Output is capped at 250 chars because it is stored in a
command_line sensor state and then spoken by a conversation trigger.
"""
import json
import sys

STOCK = "/config/www/kitchen/stock.json"


def when(d):
    if d < 0:
        return "просрочен"
    if d == 0:
        return "сегодня"
    if d == 1:
        return "завтра"
    return "через " + str(d) + " дн"


def main():
    try:
        with open(STOCK, encoding="utf-8") as f:
            stock = json.load(f)
    except Exception:
        print("Данных о запасах нет.")
        return
    if not isinstance(stock, list):
        print("Данных о запасах нет.")
        return
    items = [
        x for x in stock
        if isinstance(x, dict)
        and (x.get("a") or 0) > 0
        and x.get("d") is not None
        and x.get("d") <= 1
    ]
    items.sort(key=lambda x: x.get("d", 99))
    if not items:
        print("Срочного ничего нет, всё в порядке.")
        return
    parts = [str(x.get("name") or "?") + " (" + when(int(x["d"])) + ")" for x in items[:4]]
    tail = " и ещё " + str(len(items) - 4) if len(items) > 4 else ""
    word = "Истекает" if len(items) != 1 else "Истекает"
    text = word + " " + str(len(items)) + ": " + ", ".join(parts) + tail + "."
    print(text[:250])


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # keep the sensor alive no matter what
        print("Ошибка чтения запасов: " + str(e)[:80])
        sys.exit(0)

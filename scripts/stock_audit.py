#!/usr/bin/env python3
"""Daily Grocy product audit: flag missing data, safe auto-fixes, write audit.json.

Usage:
  python3 stock_audit.py [--dry-run] [--json] [--limit N]
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import re
import sys
import time
import urllib.request
from datetime import date, timedelta
from typing import Any

BASE = os.environ.get("GROCY_URL", "http://homeassistant.local:9192")
OUT = pathlib.Path(os.environ.get("AUDIT_OUT", "/config/www/kitchen/audit.json"))
LOG = pathlib.Path("/config/scripts/stock_audit.log")
_SCRIPTS = pathlib.Path(__file__).resolve().parent
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))
import nutrition_store  # noqa: E402

GROUP_DAYS = {1: 7, 2: 3, 3: 14, 4: 14, 5: 180, 6: 730, 7: 365, 8: 365, 9: 365, 10: 730, 11: 30}

# Order matters: dairy before oils, etc.
GROUP_RULES: list[tuple[int, list[str]]] = [
    (1, [
        r"молок", r"milk", r"млек", r"сыр", r"sýr", r"syr", r"творог", r"йогурт", r"jogurt", r"кефир",
        r"сметан", r"яйц", r"egg", r"масло\s*слив", r"сливочн", r"\bmaslo\b", r"mléko", r"mleko",
        r"tvaroh", r"skyr", r"quark", r"cottage", r"cheese", r"cream",
    ]),
    (2, [
        r"куриц", r"говяд", r"свин", r"фарш", r"рыб", r"лосос", r"тунец", r"сардин", r"колбас",
        r"салями", r"бекон", r"ветчин", r"шпрот", r"chicken", r"beef", r"pork", r"salmon", r"fish",
        r"meat", r"kuřec", r"ryba", r"losos", r"тунец",
    ]),
    (3, [
        r"помидор", r"огурец", r"картоф", r"лук", r"морков", r"капуст", r"перец", r"зелень", r"салат",
        r"чеснок", r"баклажан", r"кабачок", r"тыкв", r"броккол", r"rajčat", r"okurk", r"brambor",
        r"mrkev", r"cibul", r"zelenin",
    ]),
    (4, [
        r"яблок", r"банан", r"лимон", r"апельсин", r"груш", r"виноград", r"мандарин", r"ягод",
        r"клубник", r"apple", r"banana", r"lemon", r"orange", r"berry",
    ]),
    (5, [
        r"соус", r"кетчуп", r"майонез", r"горчиц", r"паста\s*томат", r"томатн", r"уксус", r"аджик",
        r"хрен", r"sauce", r"ketchup", r"mayo", r"mustard", r"vinegar",
    ]),
    (6, [
        r"соль", r"перец\s*черн", r"паприк", r"специ", r"приправ", r"кориц", r"куркум", r"орегано",
        r"базилик", r"salt", r"pepper", r"paprika", r"spice", r"thyme",
    ]),
    (7, [
        r"макарон", r"спагет", r"рис", r"греч", r"мука", r"сахар", r"круп", r"овсян", r"чечевиц",
        r"фасол", r"горох\s*сух", r"хлопья", r"pasta", r"rice", r"flour", r"cereal", r"mouka",
    ]),
    (8, [
        r"oliv", r"оливк", r"подсолн", r"кукуруз", r"раст\.?\s*масл", r"масло\s*раст",
        r"vegetable\s*oil", r"sunflower",
    ]),
    (9, [
        r"шоколад", r"печень", r"конфет", r"вафл", r"чай", r"кофе", r"сок", r"напит", r"вода",
        r"мёд", r"мед", r"варень", r"джем", r"сироп", r"chocolate", r"coffee", r"tea", r"juice",
        r"honey", r"sugar",
    ]),
    (10, [
        r"консерв", r"тушенк", r"кукуруза\s*конс", r"горошек\s*конс", r"оливки\s*конс", r"маслины",
        r"canned",
    ]),
]

DIGIT_NAME = re.compile(r"^\d{8,14}$")
SENTINEL_EXPIRY = "2999-12-31"


def api_key() -> str:
    if os.environ.get("GROCY_API_KEY"):
        return os.environ["GROCY_API_KEY"]
    import re as _re

    for p in (pathlib.Path("/config/secrets.yaml"), pathlib.Path.home() / "grocy-api-key.txt"):
        if p.exists():
            t = p.read_text(errors="ignore")
            m = _re.search(r"^\s*grocy_api_key:\s*(\S+)\s*$", t, _re.M)
            if m:
                return m.group(1).strip().strip("'\"")
            if p.name.endswith(".txt"):
                return t.strip()
    raise SystemExit("no grocy api key")


KEY = None


def api(path: str, method: str = "GET", payload: dict | None = None) -> Any:
    global KEY
    if KEY is None:
        KEY = api_key()
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(
        f"{BASE}/api/{path}",
        data=data,
        method=method,
        headers={"GROCY-API-KEY": KEY, "Content-Type": "application/json", "Accept": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=60) as r:
        body = r.read().decode()
        return json.loads(body) if body.strip() else None


def guess_group_id(name: str) -> int | None:
    n = (name or "").lower()
    if not n.strip():
        return None
    for gid, patterns in GROUP_RULES:
        for pat in patterns:
            if re.search(pat, n, re.I):
                return gid
    return None


def weak_group(gid: Any) -> bool:
    if gid is None:
        return True
    try:
        return int(gid) in (0, 11)
    except (TypeError, ValueError):
        return True


def weak_days(v: Any) -> bool:
    if v is None:
        return True
    try:
        return int(v) <= 0
    except (TypeError, ValueError):
        return True


def weak_kcal(v: Any) -> bool:
    if v is None:
        return True
    try:
        return float(v) <= 0
    except (TypeError, ValueError):
        return True


def flag_name(name: str) -> bool:
    n = (name or "").strip()
    return not n or bool(DIGIT_NAME.match(n))


def parse_expiry(raw: str | None) -> date | None:
    if not raw:
        return None
    s = str(raw).strip()[:10]
    try:
        return date.fromisoformat(s)
    except ValueError:
        return None


def absurd_expiry(d: date | None, today: date) -> bool:
    if d is None:
        return True
    if d.isoformat() == SENTINEL_EXPIRY:
        return True
    return d >= today + timedelta(days=730)


def issue_count(what: list[str]) -> int:
    return len(what)


def priority_score(item: dict, in_stock: bool) -> int:
    hard = sum(1 for w in item.get("what", []) if w in ("name", "group", "expiry"))
    if in_stock:
        return 100 + hard
    return hard


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--limit", type=int, default=50)
    args = ap.parse_args()

    today = date.today()
    products = api("objects/products") or []
    groups = {int(g["id"]): g["name"] for g in (api("objects/product_groups") or []) if g.get("id") is not None}
    barcodes = api("objects/product_barcodes") or []
    barcode_by_product: dict[int, list[str]] = {}
    for row in barcodes:
        pid = row.get("product_id")
        bc = str(row.get("barcode") or "").strip()
        if pid is not None and bc:
            barcode_by_product.setdefault(int(pid), []).append(bc)

    stock_rows = api("stock") or []
    stock_amt: dict[int, float] = {}
    stock_due: dict[int, str] = {}
    for row in stock_rows:
        pid = row.get("product_id")
        if pid is None:
            continue
        pid = int(pid)
        amt = float(row.get("amount") or 0)
        if amt <= 0:
            continue
        stock_amt[pid] = stock_amt.get(pid, 0) + amt
        due = row.get("best_before_date")
        if due:
            due_s = str(due)[:10]
            prev = stock_due.get(pid)
            if not prev or due_s < prev:
                stock_due[pid] = due_s

    active = [p for p in products if p.get("active", 1) in (1, True, "1")]
    in_stock_ids = {pid for pid, a in stock_amt.items() if a > 0}

    counts = {"name": 0, "group": 0, "days": 0, "expiry": 0, "kcal": 0, "barcode": 0}
    fixed: list[dict] = []
    missing_candidates: list[dict] = []

    def review_flags(p: dict, in_stock: bool) -> list[str]:
        w: list[str] = []
        nm = str(p.get("name") or "")
        if flag_name(nm):
            w.append("name")
        if weak_group(p.get("product_group_id")):
            w.append("group")
        if weak_days(p.get("default_best_before_days")):
            w.append("days")
        if in_stock:
            due_d = parse_expiry(stock_due.get(int(p["id"])))
            if absurd_expiry(due_d, today):
                w.append("expiry")
        if weak_kcal(p.get("calories")):
            w.append("kcal")
        return w

    for prod in active:
        pid = int(prod["id"])
        name = str(prod.get("name") or "")
        in_stock = pid in in_stock_ids

        for flag, check in (
            ("name", lambda: flag_name(name)),
            ("group", lambda: weak_group(prod.get("product_group_id"))),
            ("days", lambda: weak_days(prod.get("default_best_before_days"))),
            ("kcal", lambda: weak_kcal(prod.get("calories"))),
        ):
            if check():
                counts[flag] += 1
        if in_stock and absurd_expiry(parse_expiry(stock_due.get(pid)), today):
            counts["expiry"] += 1
        if pid not in barcode_by_product:
            counts["barcode"] += 1

        working = dict(prod)
        if not args.dry_run:
            body = dict(working)
            changed = False
            if weak_group(body.get("product_group_id")):
                guess = guess_group_id(name)
                if guess is not None:
                    body["product_group_id"] = guess
                    changed = True
            if weak_days(body.get("default_best_before_days")):
                try:
                    use_gid = int(body.get("product_group_id") or 11)
                except (TypeError, ValueError):
                    use_gid = 11
                body["default_best_before_days"] = GROUP_DAYS.get(use_gid, 30)
                changed = True
            if changed:
                rec_field = "days"
                rec_val: Any = body.get("default_best_before_days")
                if weak_group(working.get("product_group_id")) and not weak_group(body.get("product_group_id")):
                    rec_field = "group"
                    rec_val = groups.get(int(body["product_group_id"]), str(body["product_group_id"]))
                try:
                    api(f"objects/products/{pid}", "PUT", body)
                    working = body
                    fixed.append({"id": pid, "name": name, "field": rec_field, "value": rec_val})
                except Exception as exc:
                    sys.stderr.write(f"fix failed {pid}: {exc}\n")

        what = review_flags(working, in_stock)
        if not what:
            continue
        bc_list = barcode_by_product.get(pid, [])
        bc = bc_list[0] if bc_list else (name if DIGIT_NAME.match(name.strip()) else "")
        row = {
            "id": pid,
            "name": working.get("name") or name,
            "barcode": bc,
            "stock": round(stock_amt.get(pid, 0), 3) if in_stock else 0,
            "due": stock_due.get(pid) or "",
            "what": what,
            "priority": 0,
            "_in_stock": in_stock,
        }
        try:
            nrec = nutrition_store.get(pid)
            if nrec:
                nutri = {k: nrec[k] for k in ("kcal", "p", "f", "c") if nrec.get(k) is not None}
                if nutri:
                    row["nutri"] = nutri
        except Exception:
            pass
        missing_candidates.append(row)

    for m in missing_candidates:
        m["priority"] = priority_score(m, m.pop("_in_stock", False))

    missing_candidates.sort(key=lambda x: (-x["priority"], -issue_count(x["what"]), x["id"]))
    limit = max(1, min(args.limit, 50))
    missing = []
    for m in missing_candidates[:limit]:
        keys = ("id", "name", "barcode", "stock", "due", "what", "priority")
        missing.append({k: m[k] for k in keys if k in m})
        if "nutri" in m:
            missing[-1]["nutri"] = m["nutri"]

    result = {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime()),
        "ok": True,
        "checked": len(active),
        "in_stock": len(in_stock_ids),
        "fixed": fixed,
        "counts": counts,
        "missing": missing,
    }

    if not args.dry_run:
        try:
            OUT.parent.mkdir(parents=True, exist_ok=True)
            OUT.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
        except Exception as exc:
            result["ok"] = False
            result["error"] = str(exc)
        try:
            with LOG.open("a", encoding="utf-8") as f:
                f.write(json.dumps(result, ensure_ascii=False) + "\n")
        except Exception:
            pass

    out_line = json.dumps(result, ensure_ascii=False)
    if args.json:
        print(out_line)
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
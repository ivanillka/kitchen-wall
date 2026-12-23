#!/usr/bin/env python3
"""Aggregate Grocy stock_log into median shelf/life/open days per product for the scanner UI.

Run from a laptop cron; optional SSH upload to Home Assistant www/kitchen (same pattern as sync_recipes).
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import pathlib
import statistics
import subprocess
import sys
import urllib.error
import urllib.request
from datetime import date, datetime, timezone


REMOTE_PATH = "/config/www/kitchen/scan_history.json"


def read_key(key_file: str | None) -> str:
    if os.environ.get("GROCY_API_KEY"):
        return os.environ["GROCY_API_KEY"].strip()
    if key_file:
        return pathlib.Path(key_file).expanduser().read_text(encoding="utf-8").strip()
    raise SystemExit("no Grocy API key: set GROCY_API_KEY or pass --key-file")


def api_get(base: str, key: str, path: str):
    url = f"{base.rstrip('/')}/api/{path}"
    req = urllib.request.Request(url, headers={"GROCY-API-KEY": key, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.loads(r.read().decode("utf-8"))


def parse_day(s: str | None) -> date | None:
    if not s or not isinstance(s, str):
        return None
    s = s.strip()[:10]
    try:
        return date.fromisoformat(s)
    except ValueError:
        return None


def median1(values: list[float]) -> float | None:
    if not values:
        return None
    return round(statistics.median(values), 1)


def aggregate(rows: list[dict]) -> dict[str, dict]:
    by_pid: dict[str, dict] = {}
    for row in rows:
        if row.get("undone"):
            continue
        pid = row.get("product_id")
        if pid is None:
            continue
        key = str(pid)
        slot = by_pid.setdefault(key, {"shelf": [], "life": [], "open": [], "n": 0})
        contributed = False
        tt = row.get("transaction_type")
        amount = row.get("amount")
        if tt == "purchase" and (amount or 0) > 0:
            bbd = parse_day(row.get("best_before_date"))
            pd = parse_day(row.get("purchased_date"))
            if bbd and pd:
                slot["shelf"].append((bbd - pd).days)
                contributed = True
        pd = parse_day(row.get("purchased_date"))
        ud = parse_day(row.get("used_date"))
        if ud and pd:
            slot["life"].append((ud - pd).days)
            contributed = True
        od = parse_day(row.get("opened_date"))
        if ud and od:
            slot["open"].append((ud - od).days)
            contributed = True
        if contributed:
            slot["n"] += 1

    out: dict[str, dict] = {}
    for pid, slot in by_pid.items():
        shelf = median1(slot["shelf"])
        life = median1(slot["life"])
        open_d = median1(slot["open"])
        if shelf is None and life is None and open_d is None:
            continue
        out[pid] = {"n": slot["n"], "shelf": shelf, "life": life, "open": open_d}
    return out


def upload_b64(payload: dict, ssh_host: str) -> None:
    data = base64.b64encode(json.dumps(payload, ensure_ascii=False, indent=1).encode("utf-8"))
    cmd = f"base64 -d > {REMOTE_PATH}.tmp && mv {REMOTE_PATH}.tmp {REMOTE_PATH} && wc -c < {REMOTE_PATH}"
    out = subprocess.run(["ssh", ssh_host, cmd], input=data, capture_output=True, timeout=180)
    if out.returncode != 0:
        raise RuntimeError(f"upload failed: {out.stderr.decode(errors='ignore')[:300]}")
    print(f"uploaded {out.stdout.decode().strip()} bytes to {ssh_host}:{REMOTE_PATH}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--grocy", required=True, help="Grocy base URL")
    ap.add_argument("--key-file", default="", help="file with GROCY API key (else env GROCY_API_KEY)")
    ap.add_argument("--out", default="", help="optional local JSON output path")
    ap.add_argument("--ssh", dest="ssh_host", default="", help="upload via ssh to HA www/kitchen")
    ap.add_argument("--limit", type=int, default=1000, help="stock_log rows (newest first)")
    args = ap.parse_args(argv)

    key = read_key(args.key_file or None)
    limit = max(1, args.limit)
    api_get(args.grocy, key, "objects/products")
    rows = api_get(args.grocy, key, f"objects/stock_log?order=id:desc&limit={limit}")
    products = aggregate(rows if isinstance(rows, list) else [])
    doc = {"generated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "products": products}
    text = json.dumps(doc, ensure_ascii=False, indent=1)

    if args.out:
        pathlib.Path(args.out).expanduser().write_text(text + "\n", encoding="utf-8")
    if args.ssh_host:
        upload_b64(doc, args.ssh_host)
    elif not args.out:
        print(text)
        return 0

    with_shelf = sum(1 for p in products.values() if p.get("shelf") is not None)
    with_life = sum(1 for p in products.values() if p.get("life") is not None)
    with_open = sum(1 for p in products.values() if p.get("open") is not None)
    print(
        f"scan history: {len(products)} products with medians "
        f"(shelf {with_shelf}, life {with_life}, open {with_open})"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
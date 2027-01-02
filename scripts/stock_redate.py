#!/usr/bin/env python3
"""Change best-before date on an in-stock Grocy entry from the kitchen scanner.

Called by HA shell_command kitchen_stock_redate:
  stock_redate.py '<barcode>' '<name>' '<new_date YYYY-MM-DD>' ['<add_amount>']
Finds the product by barcode else by exact name, picks a stock entry (open first,
else earliest best_before_date), GET+PUT stock/entry/{id} with full body.
Writes /config/www/kitchen/last_add.json with action=redate.
"""
import json, os, re, sys, time, urllib.parse, urllib.request, urllib.error, pathlib

BASE = os.environ.get("GROCY_URL", "http://homeassistant.local:9192")
OUT = pathlib.Path(os.environ.get("LAST_ADD_OUT", "/config/www/kitchen/last_add.json"))
LOG = pathlib.Path("/config/scripts/stock_add.log")


def api_key():
    if os.environ.get("GROCY_API_KEY"):
        return os.environ["GROCY_API_KEY"]
    for p in (pathlib.Path("/config/secrets.yaml"), pathlib.Path.home() / "grocy-api-key.txt"):
        if p.exists():
            t = p.read_text(errors="ignore")
            m = re.search(r"^\s*grocy_api_key:\s*(\S+)\s*$", t, re.M)
            if m:
                return m.group(1).strip().strip("'\"")
            if p.name.endswith(".txt"):
                return t.strip()
    raise SystemExit("no grocy api key")


KEY = api_key()


def api(path, method="GET", payload=None):
    url = f"{BASE}/api/{path}"
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={
        "GROCY-API-KEY": KEY, "Content-Type": "application/json", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        body = r.read().decode()
        return json.loads(body) if body.strip() else None


STOCK = pathlib.Path(os.environ.get("STOCK_JSON_OUT", "/config/www/kitchen/stock.json"))


def patch_stock_due(pid):
    """Rebuild the product's stock.json snapshot row from Grocy (wall shows it immediately)."""
    try:
        import datetime
        if pid is None or not STOCK.exists():
            return
        data = json.loads(STOCK.read_text(encoding="utf-8"))
        if not isinstance(data, list):
            return
        ents = api(f"stock/products/{pid}/entries") or []
        agg = {}
        for e in ents:
            due = str(e.get("best_before_date") or "")[:10]
            agg[due] = agg.get(due, 0.0) + float(e.get("amount") or 0)
        today = datetime.date.today()
        batches = []
        for due, a in sorted(agg.items()):
            batches.append({
                "a": round(a, 3),
                "due": due or None,
                "d": (datetime.date.fromisoformat(due) - today).days if due else None,
            })
        for x in data:
            if isinstance(x, dict) and str(x.get("id")) == str(pid):
                if batches:
                    x["batches"] = batches
                    x["due"] = batches[0]["due"]
                    x["d"] = batches[0]["d"]
                    x["a"] = round(sum(b["a"] for b in batches), 3)
                break
        tmp = STOCK.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, STOCK)
    except Exception:
        pass


def write_result(ok, **kw):
    if ok and kw.get("product_id") is not None:
        patch_stock_due(kw.get("product_id"))
    res = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "action": "redate", "ok": ok, **kw}
    try:
        OUT.write_text(json.dumps(res, ensure_ascii=False))
    except Exception:
        pass
    try:
        with LOG.open("a") as f:
            f.write(json.dumps(res, ensure_ascii=False) + "\n")
    except Exception:
        pass
    print(json.dumps(res, ensure_ascii=False))
    return 0 if ok else 1


def pick_entry(entries):
    if not entries:
        return None
    open_rows = [e for e in entries if e.get("open") == 1 or e.get("open") is True]
    pool = open_rows if open_rows else list(entries)
    pool.sort(key=lambda e: (e.get("best_before_date") or "9999-99-99"))
    return pool[0] if pool else None


def main():
    barcode = sys.argv[1] if len(sys.argv) > 1 else ""
    name = sys.argv[2] if len(sys.argv) > 2 else ""
    new_date = (sys.argv[3] if len(sys.argv) > 3 else "").strip()
    add_amount = sys.argv[4] if len(sys.argv) > 4 else ""
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", new_date):
        return write_result(False, error="date must be YYYY-MM-DD")
    try:
        prod = None
        if barcode:
            rows = api("objects/product_barcodes?query[]=" + urllib.parse.quote(f"barcode={barcode}"))
            if rows:
                pid0 = rows[0]["product_id"]
                for p in api("objects/products"):
                    if p["id"] == pid0:
                        prod = p
                        break
        if prod is None and name:
            for p in api("objects/products"):
                if p["name"].strip().lower() == name.strip().lower():
                    prod = p
                    break
        if prod is None:
            return write_result(False, error="product not found")
        pid = prod["id"]
        entries = api(f"stock/products/{pid}/entries") or []
        ent = pick_entry(entries)
        if ent is None:
            return write_result(False, error="no stock entry to redate")
        entry_id = ent.get("id")
        if not entry_id:
            return write_result(False, error="stock entry has no id")
        full = api(f"stock/entry/{entry_id}")
        amount = float(full["amount"])
        add_amt = 0.0
        if add_amount:
            try:
                add_f = float(str(add_amount).replace(",", "."))
                if add_f > 0:
                    amount = round(amount + add_f, 3)
                    add_amt = add_f
            except ValueError:
                pass
        payload = {
            "amount": amount,
            "best_before_date": new_date,
            "location_id": full["location_id"],
            "open": bool(full.get("open")),
            "price": full.get("price"),
            "purchased_date": full.get("purchased_date"),
        }
        api(f"stock/entry/{entry_id}", "PUT", payload)
        return write_result(True, product_id=pid, name=prod["name"], due=new_date, add=add_amt)
    except urllib.error.HTTPError as e:
        return write_result(False, error=f"HTTP {e.code}: {e.read().decode()[:200]}")
    except Exception as e:
        return write_result(False, error=f"{type(e).__name__}: {e}")


if __name__ == "__main__":
    sys.exit(main())
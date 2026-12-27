#!/usr/bin/env python3
"""Consume (eat) a product in Grocy — feeds real usage statistics.

Called by HA shell_command kitchen_stock_consume with 3–4 positional args:
  barcode  name  amount  [spoiled]

Finds the product by barcode (product_barcodes) or exact name, POSTs
/api/stock/products/{id}/consume, then reads back what is left in stock.

Writes the same /config/www/kitchen/last_add.json as stock_add.py, with
action="consume" and a "left" field.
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
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(f"{BASE}/api/{path}", data=data, method=method, headers={
        "GROCY-API-KEY": KEY, "Content-Type": "application/json", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        body = r.read().decode()
        return json.loads(body) if body.strip() else None



STOCK = pathlib.Path(os.environ.get("STOCK_JSON_OUT", "/config/www/kitchen/stock.json"))


def patch_stock(pid, left):
    """Update the wall snapshot immediately (build_match only runs every 15 min)."""
    try:
        if pid is None or left is None or not STOCK.exists():
            return
        data = json.loads(STOCK.read_text(encoding="utf-8"))
        if not isinstance(data, list):
            return
        out, hit = [], False
        for x in data:
            if isinstance(x, dict) and str(x.get("id")) == str(pid):
                hit = True
                if float(left) > 0:
                    y = dict(x)
                    y["a"] = left
                    out.append(y)
            else:
                out.append(x)
        if hit:
            tmp = STOCK.with_suffix(".tmp")
            tmp.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, STOCK)
    except Exception:
        pass

def write_result(ok, **kw):
    if ok and kw.get("left") is not None and kw.get("product_id") is not None:
        patch_stock(kw.get("product_id"), kw.get("left"))
    res = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "action": "consume", "ok": ok, **kw}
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


def main():
    barcode = sys.argv[1] if len(sys.argv) > 1 else ""
    name = sys.argv[2] if len(sys.argv) > 2 else ""
    try:
        amount = float(str(sys.argv[3] if len(sys.argv) > 3 else "1").replace(",", "."))
    except Exception:
        amount = 1.0
    if amount <= 0:
        return write_result(False, error="amount must be > 0")
    spoiled = False
    if len(sys.argv) > 4:
        spoiled = str(sys.argv[4]).strip().lower() in ("1", "true", "yes")

    try:
        prod = None
        if barcode:
            rows = api("objects/product_barcodes?query[]=" + urllib.parse.quote(f"barcode={barcode}"))
            if rows:
                pid = rows[0]["product_id"]
                for p in api("objects/products"):
                    if p["id"] == pid:
                        prod = p
                        break
        if prod is None and name:
            for p in api("objects/products"):
                if p["name"].strip().lower() == name.strip().lower():
                    prod = p
                    break
        if prod is None:
            return write_result(False, error="продукт не найден в Grocy — сначала «В запас»")
        pid = prod["id"]
        # stock can never go below zero: cap the write-off at what is actually on hand
        cur = api("objects/stock?query[]=" + urllib.parse.quote(f"product_id={pid}"))
        avail = round(sum(float(r_.get("amount") or 0) for r_ in (cur or [])), 3)
        if avail <= 0:
            return write_result(False, product_id=pid, name=prod["name"], error="в запасе 0: списывать нечего",
                                amount=0, left=0, spoiled=spoiled)
        capped = False
        if amount > avail:
            amount = avail
            capped = True
        api(f"stock/products/{pid}/consume", "POST", {"amount": amount, "spoiled": spoiled})
        # read back what is left of this product
        left = None
        try:
            rows = api("objects/stock?query[]=" + urllib.parse.quote(f"product_id={pid}"))
            left = round(sum(float(r_.get("amount") or 0) for r_ in (rows or [])), 3)
        except Exception:
            pass
        return write_result(True, product_id=pid, name=prod["name"], amount=amount, left=left, spoiled=spoiled, capped=capped)
    except urllib.error.HTTPError as e:
        return write_result(False, error=f"HTTP {e.code}: {e.read().decode()[:200]}")
    except Exception as e:
        return write_result(False, error=f"{type(e).__name__}: {e}")


if __name__ == "__main__":
    sys.exit(main())

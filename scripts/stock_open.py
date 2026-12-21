#!/usr/bin/env python3
"""Mark a product as opened in Grocy (starts the after-open countdown).

Called by HA shell_command kitchen_stock_open with 3 positional args:
  barcode  name  amount

Finds the product by barcode (product_barcodes) or exact name, POSTs
/api/stock/products/{id}/open, then reads back the opened entry's
best_before_date so the page can show "годен до DD.MM".

Writes the same /config/www/kitchen/last_add.json as stock_add.py, with
action="open" and a "due" field.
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


def write_result(ok, **kw):
    res = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "action": "open", "ok": ok, **kw}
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
        api(f"stock/products/{pid}/open", "POST", {"amount": amount})
        # read back the opened entry's due date (objects/stock, open=1 rows)
        due = None
        try:
            rows = api("objects/stock?query[]=" + urllib.parse.quote(f"product_id={pid}")
                       + "&query[]=open=1")
            dates = sorted(r_["best_before_date"] for r_ in (rows or []) if r_.get("best_before_date"))
            if dates:
                due = dates[0]
        except Exception:
            pass
        return write_result(True, product_id=pid, name=prod["name"], amount=amount, due=due)
    except urllib.error.HTTPError as e:
        return write_result(False, error=f"HTTP {e.code}: {e.read().decode()[:200]}")
    except Exception as e:
        return write_result(False, error=f"{type(e).__name__}: {e}")


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Set the actual stock amount (inventory recount) from the kitchen scanner.

Called by HA shell_command kitchen_stock_inventory:
  stock_inventory.py '<barcode>' '<name>' '<amount>'
Finds the product by barcode (product_barcodes) else by exact name, then
POSTs /stock/products/{id}/inventory {"new_amount": amount}.
Writes /config/www/kitchen/last_add.json with action=inventory.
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


def patch_stock(pid, left):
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
    res = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "ok": ok, **kw}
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
    args = sys.argv[1:]
    if len(args) >= 3:
        data = {"barcode": args[0], "name": args[1], "amount": args[2]}
    else:
        import base64
        raw = args[0] if args else ""
        try:
            data = json.loads(base64.b64decode(raw).decode())
        except Exception as e:
            return write_result(False, error=f"bad payload: {e}")
    barcode = str(data.get("barcode") or "").strip()
    name = str(data.get("name") or "").strip()
    try:
        amount = float(str(data.get("amount") or "").replace(",", "."))
    except Exception:
        return write_result(False, error="amount is not a number")
    if amount < 0:
        return write_result(False, error="amount must be >= 0")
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
                if p["name"].strip().lower() == name.lower():
                    prod = p
                    break
        if prod is None:
            return write_result(False, action="inventory", error="product not found")
        pid = prod["id"]
        try:
            before = api(f"stock/products/{pid}").get("stock_amount")
        except Exception:
            before = None
        api(f"stock/products/{pid}/inventory", "POST", {"new_amount": amount})
        return write_result(True, action="inventory", product_id=pid, name=prod["name"],
                            amount=amount, before=before, left=amount)
    except urllib.error.HTTPError as e:
        return write_result(False, action="inventory", error=f"HTTP {e.code}: {e.read().decode()[:200]}")
    except Exception as e:
        return write_result(False, action="inventory", error=f"{type(e).__name__}: {e}")


if __name__ == "__main__":
    sys.exit(main())

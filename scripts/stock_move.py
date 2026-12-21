#!/usr/bin/env python3
"""Move a product to another Grocy location (storage place).

Called by HA shell_command kitchen_stock_move:
  stock_move.py '<id>' '<name>' '<location_id>' '<location_name>'
Finds the product by id (or exact name), PATCHes /objects/products/{id}
{"location_id": N}. Writes /config/www/kitchen/last_add.json action=move.
"""
import json, os, re, sys, time, urllib.request, urllib.error, pathlib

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


def write_result(ok, **kw):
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
    pid_s = args[0].strip() if len(args) > 0 else ""
    name = args[1].strip() if len(args) > 1 else ""
    loc_s = args[2].strip() if len(args) > 2 else ""
    loc_name = args[3].strip() if len(args) > 3 else ""
    try:
        loc_id = int(float(loc_s))
    except Exception:
        return write_result(False, action="move", error="bad location_id")
    try:
        # validate location exists
        locs = api("objects/locations")
        loc = next((l for l in locs if l.get("id") == loc_id), None)
        if not loc:
            return write_result(False, action="move", error="location not found")
        prod = None
        try:
            pid = int(float(pid_s))
            prods = api("objects/products")
            prod = next((p for p in prods if p.get("id") == pid), None)
        except Exception:
            pid = None
        if prod is None and name:
            prods = api("objects/products")
            prod = next((p for p in prods if str(p.get("name", "")).strip().lower() == name.lower()), None)
        if prod is None:
            return write_result(False, action="move", error="product not found")
        pid = prod["id"]
        before = prod.get("location_id")
        api(f"objects/products/{pid}", "PUT", {"location_id": loc_id})
        return write_result(True, action="move", product_id=pid, name=prod["name"],
                            location_id=loc_id, location=loc.get("name") or loc_name,
                            before_location_id=before)
    except urllib.error.HTTPError as e:
        return write_result(False, action="move", error=f"HTTP {e.code}: {e.read().decode()[:200]}")
    except Exception as e:
        return write_result(False, action="move", error=f"{type(e).__name__}: {e}")


if __name__ == "__main__":
    sys.exit(main())

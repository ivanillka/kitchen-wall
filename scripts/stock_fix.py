#!/usr/bin/env python3
"""Merge product fields from audit review (webhook JSON argv[1]) and PUT to Grocy.

Writes /config/www/kitchen/product_fix.json; appends to stock_add.log.
"""
import json
import os
import pathlib
import re
import sys
import time
import urllib.request

_SCRIPTS = pathlib.Path(__file__).resolve().parent
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))
import nutrition_store  # noqa: E402

BASE = os.environ.get("GROCY_URL", "http://homeassistant.local:9192")
OUT = pathlib.Path(os.environ.get("PRODUCT_FIX_OUT", "/config/www/kitchen/product_fix.json"))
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
    req = urllib.request.Request(
        f"{BASE}/api/{path}",
        data=data,
        method=method,
        headers={"GROCY-API-KEY": KEY, "Content-Type": "application/json", "Accept": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        body = r.read().decode()
        return json.loads(body) if body.strip() else None


def write_result(ok, **kw):
    res = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime()), "ok": ok, **kw}
    try:
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass
    try:
        with LOG.open("a", encoding="utf-8") as f:
            f.write(json.dumps(res, ensure_ascii=False) + "\n")
    except Exception:
        pass
    print(json.dumps(res, ensure_ascii=False))
    return 0 if ok else 1


def main():
    raw = sys.argv[1] if len(sys.argv) > 1 else ""
    if not raw.strip():
        return write_result(False, error="empty payload")
    try:
        req = json.loads(raw)
    except json.JSONDecodeError as exc:
        return write_result(False, error=f"bad json: {exc}")

    try:
        pid = int(req.get("id"))
    except (TypeError, ValueError):
        return write_result(False, error="id required")

    try:
        prod = None
        for p in api("objects/products") or []:
            if int(p["id"]) == pid:
                prod = p
                break
        if not prod:
            return write_result(False, id=pid, error="product not found")

        body = dict(prod)
        if "name" in req and str(req["name"]).strip():
            body["name"] = str(req["name"]).strip()
        if "group_id" in req:
            try:
                body["product_group_id"] = int(req["group_id"])
            except (TypeError, ValueError):
                pass
        if "days" in req:
            try:
                body["default_best_before_days"] = int(req["days"])
            except (TypeError, ValueError):
                pass
        if "calories" in req:
            try:
                body["calories"] = float(req["calories"])
            except (TypeError, ValueError):
                pass

        api(f"objects/products/{pid}", "PUT", body)
        if any(k in req for k in ("calories", "protein", "fat", "carbs")):
            try:
                nutrition_store.upsert(
                    pid,
                    body.get("name") or prod.get("name") or "",
                    kcal=req.get("calories"),
                    protein=req.get("protein"),
                    fat=req.get("fat"),
                    carbs=req.get("carbs"),
                    src="manual",
                )
            except Exception:
                pass
        return write_result(True, id=pid, name=body.get("name") or prod.get("name"))
    except Exception as exc:
        return write_result(False, id=pid, error=str(exc))


if __name__ == "__main__":
    sys.exit(main())
#!/usr/bin/env python3
"""Backfill missing Grocy product info from Open Food Facts.

For every product that has a barcode it fetches the OFF record and fills what
is empty, never overwriting existing data:

  name      when the product is named by its barcode (all digits) or empty
  calories  kcal per 100 g, when the OFF record carries energy-kcal_100g
  group     when the product sits in "Прочее" / has no group
  picture   uploads the OFF front photo into Grocy and sets picture_file_name

Usage: stock_backfill.py [--dry]
Env: GROCY_API_KEY (or /config/secrets.yaml), GROCY_URL (default homeassistant.local:9192).
"""
import base64
import json
import pathlib
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

_SCRIPTS = pathlib.Path(__file__).resolve().parent
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))
import stock_add as sa  # noqa: E402

OFF = "https://world.openfoodfacts.org/api/v2/product/{}.json?fields=" + ",".join([
    "product_name", "product_name_ru", "product_name_fr", "product_name_en",
    "brands", "quantity", "categories_tags", "nutriments",
    "image_front_url", "image_url",
])
UA = {"User-Agent": "ha-green-kitchen-backfill/1.0"}


def off_lookup(barcode):
    """OFF answers 429 when asked too fast: pace requests and honour Retry-After."""
    url = OFF.format(urllib.parse.quote(barcode))
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=20) as r:
                d = json.loads(r.read().decode())
            return d if d.get("status") == 1 else None
        except urllib.error.HTTPError as e:
            if e.code == 429:
                try:
                    wait = int(e.headers.get("Retry-After") or 30)
                except Exception:
                    wait = 30
                time.sleep(min(wait, 65))
                continue
            return None
        except Exception:
            return None
    return None


def off_name(p):
    for k in ("product_name_ru", "product_name", "product_name_fr", "product_name_en"):
        v = (p.get(k) or "").strip()
        if v:
            return v
    brand = (p.get("brands") or "").split(",")[0].strip()
    qty = (p.get("quantity") or "").strip()
    return (brand + (" " + qty if qty else "")).strip()


def upload_picture(pid, url):
    try:
        req = urllib.request.Request(url, headers=UA)
        with urllib.request.urlopen(req, timeout=25) as r:
            data = r.read()
        if not data or len(data) > 6_000_000:
            return False
        fname = f"{pid}.jpg"
        b64 = base64.b64encode(fname.encode("ascii")).decode("ascii")
        req2 = urllib.request.Request(f"{sa.BASE}/api/files/productpictures/{b64}", data=data, method="PUT",
                                      headers={"GROCY-API-KEY": sa.KEY, "Content-Type": "image/jpeg"})
        with urllib.request.urlopen(req2, timeout=30) as r:
            r.read()
        return True
    except Exception:
        return False


def main():
    dry = "--dry" in sys.argv
    products = sa.api("objects/products") or []
    by_bc = {}
    for row in sa.api("objects/product_barcodes") or []:
        bc = str(row.get("barcode") or "").strip()
        if bc and row.get("product_id") is not None:
            by_bc[str(row["product_id"])] = bc
    groups = {g["name"]: g["id"] for g in sa.api("objects/product_groups") or []}
    report = []
    for prod in products:
        pid = prod.get("id")
        bc = by_bc.get(str(pid))
        if not bc:
            continue
        time.sleep(1.2)
        d = off_lookup(bc)
        if not d:
            continue
        p = d.get("product") or {}
        changes = {}
        cur = (prod.get("name") or "").strip()
        nm = off_name(p)
        if (not cur or cur.isdigit()) and nm:
            changes["name"] = nm[:60]
        kcal = (p.get("nutriments") or {}).get("energy-kcal_100g")
        if not prod.get("calories") and isinstance(kcal, (int, float)):
            changes["calories"] = round(float(kcal), 1)
        gid = prod.get("product_group_id")
        gname = next((n for n, i in groups.items() if i == gid), "")
        if (not gid or gname == "Прочее") and p.get("categories_tags"):
            g = sa.group_from_categories(p.get("categories_tags"))
            if g and g in groups and g != gname:
                changes["product_group_id"] = groups[g]
        img = p.get("image_front_url") or p.get("image_url")
        if not prod.get("picture_file_name") and img:
            if dry:
                changes["picture"] = "would-upload"
            elif upload_picture(pid, img):
                changes["picture_file_name"] = f"{pid}.jpg"
        if changes:
            if not dry:
                sa.api(f"objects/products/{pid}", "PUT", changes)
            report.append({"id": pid, "barcode": bc, "changes": changes})
    print(json.dumps({"checked": len(products), "barcoded": len(by_bc), "updated": report}, ensure_ascii=False))


if __name__ == "__main__":
    main()

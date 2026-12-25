#!/usr/bin/env python3
"""Add stock to Grocy from the kitchen scanner.

Called by HA shell_command (kitchen_stock_add) with a base64 JSON argument:
  {"barcode": "5901234123457", "name": "Sauce", "amount": 1,
   "location_id": 3, "expires": "2026-12-31"}

Flow: find the product by barcode (else by exact name) -> create it if new ->
POST /api/stock/products/{id}/add.

Writes /config/www/kitchen/last_add.json so the page can show the result.
"""
import base64, json, os, re, sys, time, urllib.parse, urllib.request, urllib.error, pathlib

_SCRIPTS = pathlib.Path(__file__).resolve().parent
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))
import nutrition_store  # noqa: E402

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




GROUP_RULES = [
    ("Молочное и яйца", ["молок", "млек", "сливк", "сметан", "сливочн", "пармезан", "яйц", "milk", "cream", "egg", "butter", "cheese", "творог", "кефир", "йогурт", "tvaroh", "jogurt", "smetan", "sýr", "syr", "mléko", "mleko", "máslo", "maslo", "vejce", "skyr", "quark", "cottage"]),
    ("Мясо и рыба", ["лосос", "пангасиус", "рыб", "филе", "тунец", "фарш", "мяс", "куриц", "говяд", "свин", "птиц", "salmon", "fish", "chicken", "meat", "kuřec", "kurec", "ryba", "maso", "losos"]),
    ("Овощи и зелень", ["помидор", "огурец", "картоф", "морков", "лук", "чеснок", "зелень", "петрушк", "кинза", "сельдер", "имбир", "гриб", "капуст", "шалот", "салат", "кабач", "баклаж", "свекл", "укроп", "rajčat", "rajce", "okurk", "brambor", "mrkev", "cibul", "česnek", "zelenin"]),
    ("Фрукты и цитрус", ["лимон", "лайм", "цедра", "яблок", "банан", "апельсин", "фрукт", "ягод", "вишн", "lemon", "apple"]),
    ("Соусы и приправы", ["кетчуп", "kečup", "ketchup", "майонез", "mayo", "горчиц", "mustard", "соев", "соус", "sauce", "томатн", "бульон", "bouillon", "hořčic", "majonéz", "ocet", "vinegar"]),
    ("Специи и соль", ["соль", "перец", "паприка", "куркум", "лавр", "тимьян", "сумах", "чили", "мускат", "специ", "приправ", "кориандр", "зира", "розмарин", "salt", "pepper", "paprika", "thyme", "spice"]),
    ("Бакалея и макароны", ["мука", "паста", "макарон", "сушар", "рис", "гречк", "круп", "хлеб", "flour", "pasta", "bread", "rice", "cereal", "mouka", "chléb", "chleb", "rýže", "ryze", "těstovin"]),
    ("Масла", ["масло", "oil"]),
    ("Сладкое и напитки", ["сахар", "мёд", "мед", "honey", "сироп", "шокол", "ваниль", "вино", "wine", "вода", "water", "сок", "напит", "sugar", "cukr", "med", "džus", "dzus", "víno", "pivo"]),
    ("Консервы и заготовки", ["каперс", "консерв", "в собственном соку", "солень"]),
]
GROUP_DEFAULTS = {
    "Молочное и яйца": (7, 3), "Мясо и рыба": (3, 2), "Овощи и зелень": (14, 5), "Фрукты и цитрус": (30, 14),
    "Соусы и приправы": (365, 30), "Специи и соль": (730, 180), "Бакалея и макароны": (365, 180),
    "Масла": (540, 180), "Сладкое и напитки": (730, 365), "Консервы и заготовки": (365, 3), "Прочее": (365, 7),
}



CAT_GROUP = [
    ("Молочное и яйца", ["dair", "milk", "cheese", "quark", "yogurt", "yoghurt", "cream", "egg", "butter"]),
    ("Мясо и рыба", ["meat", "fish", "seafood", "poultry", "chicken", "sausage", "ham"]),
    ("Овощи и зелень", ["vegetable", "greens", "herb", "salad"]),
    ("Фрукты и цитрус", ["fruit", "citrus", "berry"]),
    ("Соусы и приправы", ["sauce", "condiment", "mustard", "mayonnaise", "ketchup", "vinegar", "soup", "broth"]),
    ("Специи и соль", ["spice", "salt", "pepper", "seasoning"]),
    ("Бакалея и макароны", ["flour", "pasta", "bread", "cereal", "rice", "grain", "bakery"]),
    ("Масла", ["oil", "fat"]),
    ("Сладкое и напитки", ["sugar", "honey", "sweetener", "beverage", "water", "juice", "wine", "drink", "coffee", "tea"]),
    ("Консервы и заготовки", ["canned", "preserve", "pickle", "jam"]),
]


def resolve_product_group(name):
    """Resolve Grocy product_group_id by name (case-insensitive); create if missing."""
    name = (name or "").strip()
    if not name:
        return None, None
    groups = api("objects/product_groups")
    for g in groups:
        if g["name"].strip().lower() == name.lower():
            return g["name"], g["id"]
    res = api("objects/product_groups", "POST", {"name": name})
    gid = (res or {}).get("created_object_id")
    if gid:
        return name, int(gid)
    return None, None


def group_from_categories(cats):
    """guess a Grocy group from OFF categories_tags like 'en:dairies'"""
    t = " ".join(cats or []).lower()
    for grp, kws in CAT_GROUP:
        if any(k in t for k in kws):
            return grp
    return None

def autofill_product(pid, name, prod, cats=None):
    """Give a new/linked product a group and default shelf-life when it has none."""
    changes = {}
    try:
        if not prod.get("product_group_id"):
            groups = {g["name"]: g["id"] for g in api("objects/product_groups")}
            n = (name or "").lower()
            grp = next((g for g, kws in GROUP_RULES if any(k in n for k in kws)), None)
            if not grp:
                grp = group_from_categories(cats) or "Прочее"
            if grp in groups:
                changes["product_group_id"] = groups[grp]
            shelf, after = GROUP_DEFAULTS.get(grp, (365, 7))
            if not (prod.get("default_best_before_days") or 0):
                changes["default_best_before_days"] = shelf
            if not (prod.get("default_best_before_days_after_open") or 0):
                changes["default_best_before_days_after_open"] = after
        if changes:
            api(f"objects/products/{pid}", "PUT", changes)
        return changes
    except Exception:
        return {}


def fetch_nutriments(barcode):
    """Read per-100g nutrition from Open Food Facts (if the barcode has it)."""
    if not barcode:
        return {}
    url = f"https://world.openfoodfacts.org/api/v2/product/{barcode}.json?fields=nutriments,categories_tags"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "ha-green-kitchen/1.0"})
        with urllib.request.urlopen(req, timeout=15) as r:
            d = json.loads(r.read().decode())
        if d.get("status") != 1:
            return {}
        n = (d.get("product") or {}).get("nutriments") or {}
        m = {"kcal_100g": n.get("energy-kcal_100g"), "protein_100g": n.get("proteins_100g"),
             "fat_100g": n.get("fat_100g"), "carbs_100g": n.get("carbohydrates_100g"),
             "sugar_100g": n.get("sugars_100g"), "salt_100g": n.get("salt_100g")}
        nut = {k: str(v) for k, v in m.items() if isinstance(v, (int, float))}
        nut["__cats__"] = (d.get("product") or {}).get("categories_tags") or []
        return nut
    except Exception:
        return {}


PLAN = OUT.parent / "kitchen.json"


def allocate_in_plan(pid, location_id):
    """Put the product into the matching place on the kitchen storage plan (kitchen.json).

    The plan (www/kitchen/kitchen.json, shared with kitchen.html) keeps the items of every shelf and
    zone by hand; without this a freshly scanned product sat in Grocy but on no zone of the plan.
    A shelf level whose Grocy location matches wins over a whole zone; a location with no place on the
    plan (Прочее 12) stays unallocated. Returns the id of the touched zone or None.
    """
    try:
        k = json.loads(PLAN.read_text(encoding="utf-8"))
    except Exception:
        return None
    sections = k.get("sections") or []
    target = None
    for sec in sections:
        for lv in sec.get("levels") or []:
            if lv.get("loc") == location_id:
                target = lv
                break
        if target:
            break
    if target is None:
        for sec in sections:
            if sec.get("loc") == location_id:
                target = sec
                break
    if target is None:
        return None
    items = target.setdefault("items", [])
    pid_int = int(pid)
    if any(str(x) == str(pid_int) for x in items):
        return None
    items.append(pid_int)
    k["updated"] = time.strftime("%Y-%m-%d")
    try:
        PLAN.write_text(json.dumps(k, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception:
        return None
    return target.get("id") or target.get("name") or "plan"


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
    if len(args) >= 5:
        # positional: barcode name amount location_id expires
        data = {"barcode": args[0], "name": args[1], "amount": args[2],
                "location_id": args[3], "expires": args[4],
                "link_to": args[5] if len(args) > 5 else "",
                "unit": args[6] if len(args) > 6 else ""}
    else:
        raw = args[0] if args else ""
        try:
            data = json.loads(base64.b64decode(raw).decode())
        except Exception as e:
            return write_result(False, error=f"bad payload: {e}")
    barcode = str(data.get("barcode") or "").strip()
    name = str(data.get("name") or "").strip()
    try:
        amount = float(str(data.get("amount") or 1).replace(",", "."))
    except Exception:
        amount = 1.0
    try:
        location_id = int(data.get("location_id") or 12)
    except Exception:
        location_id = 12
    expires = str(data.get("expires") or "").strip()
    payload_group_name = str(data.get("group") or "").strip()
    vision_group_name, vision_group_id = resolve_product_group(payload_group_name)
    unit_raw = str(data.get("unit") or "").strip().lower()
    UNIT_IDS = {"2": 2, "4": 4, "6": 6, "шт": 2, "piece": 2, "pcs": 2, "г": 4, "g": 4, "мл": 6, "ml": 6}
    unit_id = UNIT_IDS.get(unit_raw, 2)

    undo = amount < 0
    if amount == 0:
        return write_result(False, error="amount must not be 0")

    try:
        prod = None
        known_barcode = False
        link_to = str(data.get("link_to") or "").strip()
        if link_to:
            for p_ in api("objects/products"):
                if str(p_["id"]) == link_to:
                    prod = p_
                    break
        if prod is None and barcode:
            rows = api("objects/product_barcodes?query[]=" + urllib.parse.quote(f"barcode={barcode}"))
            if rows:
                known_barcode = True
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
        created = False
        if undo and prod is None:
            return write_result(False, error="nothing to undo: product not found")
        if prod is None:
            if not name and not barcode:
                return write_result(False, error="need name or barcode")
            payload = {"name": name or barcode, "location_id": location_id,
                       "qu_id_stock": unit_id, "qu_id_purchase": unit_id,
                       "qu_id_consume": unit_id, "qu_id_price": unit_id}
            if vision_group_id:
                payload["product_group_id"] = vision_group_id
            res = api("objects/products", "POST", payload)
            pid = (res or {}).get("created_object_id")
            if not pid:
                return write_result(False, error=f"create failed: {res}")
            prod = {"id": pid, "name": name or barcode}
            if vision_group_id:
                prod["product_group_id"] = vision_group_id
            created = True
        pid = prod["id"]
        if undo:
            # negative amount = undo: consume the amount that was just added back
            amt = abs(amount)
            try:
                api(f"stock/products/{pid}/consume", "POST", {"amount": amt, "spoiled": False})
            except Exception as e:
                return write_result(False, error=f"undo failed: {e}")
            return write_result(True, action="undo", product_id=pid, name=prod["name"], amount=amount)
        # record the barcode in product_barcodes when it is new
        if barcode and not known_barcode:
            try:
                api("objects/product_barcodes", "POST",
                    {"product_id": pid, "barcode": barcode, "qu_id": unit_id})
            except Exception as e:
                with LOG.open("a") as f:
                    f.write(f"barcode link failed: {e}\n")
        try:
            off = fetch_nutriments(barcode) if barcode else {}
        except Exception:
            off = {}
        cats = off.pop("__cats__", []) if isinstance(off, dict) else []
        ch = {}
        try:
            ch = autofill_product(pid, prod.get("name") or name, prod, cats) or {}
        except Exception:
            ch = {}
        if not expires:
            try:
                d = int(ch.get("default_best_before_days") or (prod or {}).get("default_best_before_days") or 0)
            except Exception:
                d = 0
            if d <= 0:
                d = 7
            expires = (__import__("datetime").date.today() + __import__("datetime").timedelta(days=d)).isoformat()
        add = {"amount": amount, "best_before_date": expires, "location_id": location_id}
        api(f"stock/products/{pid}/add", "POST", add)
        try:
            plan_zone = allocate_in_plan(pid, location_id)
        except Exception:
            plan_zone = None
        if off:
            try:
                api(f"userfields/products/{pid}", "PUT", off)
            except Exception:
                pass
        nut_src = "none"
        try:
            vnut = data.get("nutrition")
            if not isinstance(vnut, dict):
                vnut = {}
            if vnut:
                nutrition_store.upsert(
                    pid,
                    prod.get("name") or name,
                    kcal=vnut.get("kcal"),
                    protein=vnut.get("p"),
                    fat=vnut.get("f"),
                    carbs=vnut.get("c"),
                    src="vision",
                )
                nut_src = "vision"
            else:
                existing = nutrition_store.get(pid)
                if existing and any(existing.get(k) for k in ("kcal", "p", "f", "c")):
                    nut_src = existing.get("src") or "mixed"
                elif off:
                    ok_off = nutrition_store.upsert(
                        pid,
                        prod.get("name") or name,
                        kcal=off.get("kcal_100g"),
                        protein=off.get("protein_100g"),
                        fat=off.get("fat_100g"),
                        carbs=off.get("carbs_100g"),
                        sugar=off.get("sugar_100g"),
                        salt=off.get("salt_100g"),
                        src="off",
                    )
                    if ok_off:
                        nut_src = "off"
            merged = nutrition_store.get(pid) or {}
            kcal_out = merged.get("kcal")
            if kcal_out is not None:
                try:
                    api(f"objects/products/{pid}", "PUT", {"calories": float(kcal_out)})
                except Exception:
                    pass
        except Exception:
            pass
        out_group = vision_group_name
        gid_out = vision_group_id or ch.get("product_group_id") or (prod or {}).get("product_group_id")
        if not out_group and gid_out:
            try:
                for g in api("objects/product_groups"):
                    if g["id"] == gid_out:
                        out_group = g["name"]
                        break
            except Exception:
                pass
        return write_result(True, product_id=pid, name=prod["name"], amount=amount,
                            created=created, expires=expires or None, nut=len(off), nutrition=nut_src,
                            group=out_group or None,
                            unit_id=unit_id if created else None, plan=plan_zone)
    except urllib.error.HTTPError as e:
        return write_result(False, error=f"HTTP {e.code}: {e.read().decode()[:200]}")
    except Exception as e:
        return write_result(False, error=f"{type(e).__name__}: {e}")


if __name__ == "__main__":
    sys.exit(main())

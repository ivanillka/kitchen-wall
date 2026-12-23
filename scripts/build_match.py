#!/usr/bin/env python3
"""Build /config/www/kitchen/match.json — how much of each recipe is in stock.

Reads Grocy stock (GET /api/stock) and products, scores every recipe in
recipes.json (slug, ingredients), writes a compact snapshot the kitchen app
can fetch without ever holding the API key.

Usage: python3 build_match.py [recipes.json] [out.json]
Key:   GROCY-API-KEY env var, or grocy_api_key in /config/secrets.yaml,
       or ~/grocy-api-key.txt
"""
import json, os, re, sys, pathlib, urllib.request

BASE = os.environ.get("GROCY_URL", "http://homeassistant.local:9192")
RECIPES = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "/config/www/kitchen/recipes.json")
OUT = pathlib.Path(sys.argv[2] if len(sys.argv) > 2 else "/config/www/kitchen/match.json")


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
    raise SystemExit("no grocy api key found")


KEY = api_key()

ALIASES_FILE = pathlib.Path(os.environ.get("GROCERY_ALIASES", "/config/scripts/aliases.json"))


def load_aliases():
    try:
        return {k: int(v) for k, v in json.loads(ALIASES_FILE.read_text()).items()}
    except Exception:
        return {}


def get(path):
    url = f"{BASE}/api/{path}" + ("&" if "?" in path else "?") + "GROCY-API-KEY=" + KEY
    with urllib.request.urlopen(url, timeout=30) as r:
        return json.loads(r.read().decode())


SYNONYMS = {
    "оливковое масло extra virgin": "оливковое масло",
    "оливковое масло extra-virgin": "оливковое масло",
    "olive oil": "оливковое масло",
    "масло растительное": "растительное масло",
    "нейтральное масло": "растительное масло",
    "масло сливочное": "сливочное масло",
    "крупная соль": "соль",
    "соль морская": "соль",
    "salt": "соль",
    "salt and pepper": "соль",
    "свежемолотый черный перец": "черный перец",
    "черный перец свежемолотый": "черный перец",
    "black pepper": "черный перец",
    "перец": "черный перец",
    "яйцо": "яйца",
    "петрушка свежая": "петрушка",
    "свежая петрушка": "петрушка",
    "петрушка или укроп": "петрушка",
    "укроп или петрушка": "петрушка",
    "лук": "лук репчатый",
    "вино белое сухое": "белое сухое вино",
    "паприка сладкая": "паприка",
    "тимьян или розмарин": "тимьян",
    "мука пшеничная": "мука",
    "сливки 20–33%": "сливки 33%",
    "дижонская горчица": "горчица",
    "garlic": "чеснок",
    "зеленый лук": "лук зеленый",
    "сливки": "сливки 33%",
    "масло оливковое": "оливковое масло",
    "перец черный": "черный перец",
    "соль и перец": "соль",
    "вино белое": "белое сухое вино",
    "яйцо куриное": "яйца"
}

def norm(s):
    return re.sub(r"\s+", " ", s.strip().lower()).replace("ё", "е")


def canon(name):
    n = norm(name)
    return SYNONYMS.get(n, n)


def main():
    stock = get("stock") or []
    products = get("objects/products") or []
    by_id = {p["id"]: p for p in products}

    # product name -> id (all products, stocked or not)
    prod_id = {}
    for p in products:
        nm = canon(p["name"])
        if nm not in prod_id:
            prod_id[nm] = p["id"]

    # vault grocery-note aliases: normalised alias -> grocy product id
    ALIAS = load_aliases()

    def pid_for(text):
        n = norm(text)
        a = ALIAS.get(n)
        if a in by_id:
            return a
        return prod_id.get(canon(text)) or prod_id.get(n)

    # product id -> amount in stock (only positive amounts)
    in_stock = {}
    for row in stock:
        pid = row.get("product_id")
        amt = float(row.get("amount") or 0)
        if amt > 0 and pid in by_id:
            in_stock[pid] = round(in_stock.get(pid, 0) + amt, 3)

    recipes = json.loads(RECIPES.read_text())
    out = {}
    for r in recipes:
        slug = r.get("k")
        if not slug:
            continue
        core = [i for i in r["i"] if not i[3]] or r["i"]
        have, missing, missing_ids, seen_mi = [], [], [], set()
        for i in core:
            pid = pid_for(i[0])
            label = by_id[pid]["name"] if pid in by_id else canon(i[0])
            if pid in in_stock:
                have.append(label)
            else:
                if label not in missing:
                    missing.append(label)
                if pid in by_id and pid not in seen_mi:
                    seen_mi.add(pid)
                    missing_ids.append([pid, by_id[pid]["name"]])
        total = len(core) or 1
        out[slug] = {
            "h": len(have),
            "t": len(core),
            "p": round(100 * len(have) / total),
            "m": missing[:12],
            "mi": missing_ids[:12],
        }

    snap = {
        "ts": __import__("time").strftime("%Y-%m-%dT%H:%M:%S"),
        "stock_entries": len(stock),
        "in_stock_products": len(in_stock),
        "recipes": out,
    }
    OUT.write_text(json.dumps(snap, ensure_ascii=False, separators=(",", ":")))
    try:
        pj = OUT.parent / "products.json"
        UNIT_SHORT = {"Piece": "шт", "Pack": "уп", "g": "г", "kg": "кг", "ml": "мл", "l": "л",
                      "tbsp": "ст.л.", "tsp": "ч.л.", "clove": "зуб", "pinch": "щеп",
                      "bunch": "пучок", "cup": "стакан", "slice": "ломтик", "can": "банка"}
        units = {u["id"]: UNIT_SHORT.get(u["name"], u["name"]) for u in (get("objects/quantity_units") or [])}
        grp = {x["id"]: x["name"] for x in (get("objects/product_groups") or [])}
        locn = {x["id"]: x["name"] for x in (get("objects/locations") or [])}
        bcs = {}
        for b in (get("objects/product_barcodes") or []):
            bcs.setdefault(b["product_id"], []).append(b["barcode"])
        rich = []
        for p in products:
            k = None
            try:
                uf = get(f"userfields/products/{p['id']}")
                if isinstance(uf, dict) and uf.get("kcal_100g"):
                    k = round(float(uf["kcal_100g"]))
            except Exception:
                pass
            rich.append({
                "id": p["id"], "name": p["name"], "g": grp.get(p.get("product_group_id")) or "",
                "d": p.get("default_best_before_days") or 0,
                "ao": p.get("default_best_before_days_after_open") or 0,
                "k": k, "b": bcs.get(p["id"], []),
                "u": units.get(p.get("qu_id_stock"), ""),
                "loc": p.get("location_id") or 0,
                "locn": locn.get(p.get("location_id"), ""),
            })
        pj.write_text(json.dumps(sorted(rich, key=lambda x: x["name"].lower()), ensure_ascii=False))
        # stock snapshot for the "expiring soon" list on the scanner page
        import datetime
        today = datetime.date.today()
        agg = {}
        for srow in stock:
            pid = srow.get("product_id")
            pr = by_id.get(pid)
            if not pr:
                continue
            amt = float(srow.get("amount") or 0)
            if amt <= 0:
                continue
            bbd = (srow.get("best_before_date") or "")[:10]
            days = None
            if bbd:
                try:
                    days = (datetime.date.fromisoformat(bbd) - today).days
                except Exception:
                    days = None
            is_open = srow.get("open") == 1 or srow.get("open") is True
            rec = agg.get(pid)
            if not rec:
                rec = {
                    "id": pid, "name": pr["name"],
                    "u": units.get(pr.get("qu_id_stock"), ""),
                    "batches": [],
                }
                agg[pid] = rec
            rec["batches"].append(
                {"a": round(amt, 3), "due": bbd, "d": days, "open": is_open})

        def _batch_sort_key(b):
            return (not b.get("due"), b.get("due") or "9999-99-99")

        rows = []
        for pid, rec in agg.items():
            batches = sorted(rec["batches"], key=_batch_sort_key)
            out_batches = [{"a": b["a"], "due": b["due"], "d": b["d"]} for b in batches]
            total_a = round(sum(b["a"] for b in batches), 3)
            open_rows = [b for b in batches if b.get("open")]
            pool = open_rows if open_rows else []
            if pool:
                best = min(pool, key=lambda b: b.get("due") or "9999-99-99")
                due, d = best["due"], best["d"]
            else:
                due, d = "", None
            rows.append({
                "id": pid, "name": rec["name"], "u": rec["u"],
                "a": total_a, "due": due, "d": d, "batches": out_batches,
            })
        rows.sort(key=lambda r: (r["d"] is None, r["d"] if r["d"] is not None else 0))
        (OUT.parent / "stock.json").write_text(json.dumps(rows, ensure_ascii=False))
    except Exception:
        pass

    # ---- stats.json: usage statistics (recipe mentions + consumption history) ----
    try:
        UNIT_SHORT2 = {"Piece": "шт", "Pack": "уп", "g": "г", "kg": "кг", "ml": "мл", "l": "л",
                       "tbsp": "ст.л.", "tsp": "ч.л.", "clove": "зуб", "pinch": "щеп",
                       "bunch": "пучок", "cup": "стакан", "slice": "ломтик", "can": "банка"}
        units2 = {u["id"]: UNIT_SHORT2.get(u["name"], u["name"]) for u in (get("objects/quantity_units") or [])}
        grp2 = {x["id"]: x["name"] for x in (get("objects/product_groups") or [])}
        mentions = {}
        for r in recipes:
            for i_ in r["i"]:
                if i_[3]:
                    continue
                pid = pid_for(i_[0])
                if pid in by_id:
                    mentions[pid] = mentions.get(pid, 0) + 1
        STATS_START = "2026-12-14 22:30:00"   # real usage starts here (earlier rows are setup/QA bookings)
        try:
            log = get("objects/stock_log") or []
        except Exception:
            log = []
        n_all, c_all, p_all, last_used, last_buy = {}, {}, {}, {}, {}
        for row in log:
            if row.get("undone"):
                continue
            ts = row.get("row_created_timestamp") or ""
            if ts < STATS_START:
                continue
            pid = row.get("product_id")
            if not pid or pid not in by_id:
                continue
            tt = row.get("transaction_type")
            amt = abs(float(row.get("amount") or 0))
            if tt == "consume":
                n_all[pid] = n_all.get(pid, 0) + 1
                c_all[pid] = round(c_all.get(pid, 0) + amt, 3)
                if ts > last_used.get(pid, ""):
                    last_used[pid] = ts
            elif tt == "purchase":
                p_all[pid] = p_all.get(pid, 0) + 1
                if ts > last_buy.get(pid, ""):
                    last_buy[pid] = ts
        ps = []
        for p_ in products:
            pid = p_["id"]
            nm = p_["name"]
            ps.append({
                "id": pid, "name": nm, "u": units2.get(p_.get("qu_id_stock"), ""),
                "g": grp2.get(p_.get("product_group_id")) or "",
                "m": mentions.get(pid, 0), "n": n_all.get(pid, 0), "c": c_all.get(pid, 0),
                "p": p_all.get(pid, 0), "lu": last_used.get(pid, "")[:10],
                "lb": last_buy.get(pid, "")[:10], "s": in_stock.get(pid, 0),
            })
        # usage evidence = real bookings (consumes + purchases) since stats_start; grows with time
        for x in ps:
            x["score"] = x["n"] + x["p"]
        ps.sort(key=lambda x: (-x["score"], -x["m"], x["name"].lower()))
        # refill = habit evidence (consumed twice OR bought twice) AND currently out of stock
        refill = [x["name"] for x in ps if x["s"] <= 0 and (x["n"] >= 2 or x["p"] >= 2)]
        popular = [x["name"] for x in ps if x["score"] > 0][:20]
        (OUT.parent / "stats.json").write_text(json.dumps({
            "ts": __import__("time").strftime("%Y-%m-%dT%H:%M:%S"),
            "stats_start": STATS_START,
            "popular": popular,
            "refill": refill,
            "products": ps,
        }, ensure_ascii=False))
    except Exception:
        pass

    print(f"match.json written: {OUT} | stock entries {len(stock)} | products in stock {len(in_stock)} | recipes {len(out)}")


if __name__ == "__main__":
    main()

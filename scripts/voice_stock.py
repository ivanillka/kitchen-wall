#!/usr/bin/env python3
"""Voice stock add / remove with smart product matching and a clarifying question.

Called by HA shell_command:
    python3 /config/scripts/voice_stock.py <act> <what> [loc] [spoiled]

act:
  add     - add a product to stock from what the user said
  remove  - consume a product (spoiled=1 for «выброси/выкинь»)
  pick    - resolve the pending clarifying question (what = «первое», «второе», …)

The script prints ONE Russian sentence for the voice assistant (stdout) and does
the Grocy write through stock_add.py / stock_consume.py so the zero floor and the
default shelf life stay in one place.

Matching is fuzzy: Czech / English product words are mapped to Russian, light
stemming, partial words, and in-stock products win. If the best candidate is
not clearly better than the runner-up, the options are stored in
/config/www/kitchen/voice_stock_pending.json and the user is asked «первое или
второе?» instead of guessing.
"""
import json, os, re, subprocess, sys, pathlib, time, urllib.request, urllib.error

_SCRIPTS = pathlib.Path(__file__).resolve().parent
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

BASE = os.environ.get("GROCY_URL", "http://homeassistant.local:9192")
STATE = pathlib.Path(os.environ.get("VOICE_STOCK_STATE", "/config/www/kitchen/voice_stock_pending.json"))
LOG = pathlib.Path("/config/scripts/voice_stock.log")
PENDING_TTL = 240


def log(msg):
    try:
        with LOG.open("a") as f:
            f.write(time.strftime("%Y-%m-%dT%H:%M:%S ") + msg + "\n")
    except Exception:
        pass


def api_key():
    if os.environ.get("GROCY_API_KEY"):
        return os.environ["GROCY_API_KEY"]
    for p in (pathlib.Path("/config/secrets.yaml"), pathlib.Path.home() / "grocy-api-key.txt"):
        if p.exists():
            t = p.read_text(errors="ignore")
            m = re.search(r"^\s*grocy_api_key:\s*(\S+)\s*$", t, re.M)
            if m:
                return m.group(1).strip().strip("'\"")
    raise SystemExit("no grocy api key")


def api(path):
    req = urllib.request.Request(f"{BASE}/api/{path}", headers={
        "GROCY-API-KEY": api_key(), "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        body = r.read().decode()
        return json.loads(body) if body.strip() else None


# ---------------------------------------------------------------- text helpers
DIACRITICS = str.maketrans({
    "ě": "e", "š": "s", "č": "c", "ř": "r", "ž": "z", "ý": "y", "á": "a", "í": "i",
    "é": "e", "ú": "u", "ů": "u", "ď": "d", "ť": "t", "ň": "n", "ó": "o", "ä": "a",
    "ö": "o", "ü": "u", "ё": "е",
})

# Czech / English grocery words -> Russian (same idea as recipe_idea.SYNONYMS)
SYN = {
    "mleko": "молоко", "maslo": "масло", "jogurt": "йогурт", "syr": "сыр", "tvaroh": "творог",
    "vejce": "яйцо", "vajec": "яйцо", "vejc": "яйцо", "chleb": "хлеб", "cibule": "лук",
    "cesnek": "чеснок", "mrkev": "морковь", "brambory": "картофель", "brambor": "картофель",
    "rajcata": "помидор", "rajcat": "помидор", "okurka": "огурец", "okurek": "огурец",
    "kure": "курица", "kurеci": "курица", "kureci": "курица", "maso": "мясо", "ryba": "рыба",
    "ryze": "рис", "ryze": "рис", "mouka": "мука", "cukr": "сахар", "sul": "соль",
    "ocet": "уксус", "med": "мед", "susene": "сушеный", "rajcatovy": "томатный",
    "kecup": "кетчуп", "horcice": "горчица", "majoneza": "майонез", "smetana": "сметана",
    "polevka": "суп", "pecivo": "выпечка", "paprika": "паприка", "bazalka": "базилик",
    "petrzel": "петрушка", "kopr": "укроп", "houba": "гриб", "houby": "грибы",
    "cuketa": "кабачок", "lilek": "баклажан", "zeli": "капуста", "salat": "салат",
    "spenat": "шпинат", "dyne": "тыква", "repa": "свёкла", "redkev": "редис",
    "zazvor": "имбирь", "olivy": "оливки", "oliva": "олива", "avokado": "авокадо",
    "jablko": "яблоко", "jablka": "яблоко", "banan": "банан", "banany": "банан",
    "hruska": "груша", "pomeranc": "апельсин", "mandarinka": "мандарин", "citron": "лимон",
    "hrozno": "виноград", "jahoda": "клубника", "jahody": "клубника", "boruvka": "голубика",
    "boruvky": "голубика", "cherry": "вишня", "visen": "вишня", "broskеv": "персик",
    "broskеv": "персик", "merunka": "абрикос", "ananas": "ананас", "kiwi": "киви",
    "mango": "манго", "meloun": "арбуз", "milk": "молоко", "butter": "масло", "egg": "яйцо",
    "eggs": "яйцо", "bread": "хлеб", "yogurt": "йогурт", "cheese": "сыр", "sugar": "сахар",
    "flour": "мука", "salt": "соль", "rice": "рис", "chicken": "курица", "beef": "говядина",
    "pork": "свинина", "fish": "рыба", "cream": "сливки", "oil": "масло", "pasta": "паста",
    "tomato": "помидор", "tomatoes": "помидор", "cucumber": "огурец", "potato": "картофель",
    "onion": "лук", "garlic": "чеснок", "carrot": "морковь", "lemon": "лимон", "apple": "яблоко",
    "banana": "банан", "orange": "апельсин", "honey": "мед", "coffee": "кофе", "tea": "чай",
    "sardines": "сардинки", "tuna": "тунец", "ham": "ветчина", "bacon": "бекон",
}

RU_ENDINGS = ("ами", "ями", "ого", "его", "ому", "ему", "ыми", "ими", "ую", "юю", "ой", "ей",
              "ий", "ый", "ая", "яя", "ое", "ее", "ов", "ев", "ах", "ях", "ам", "ям", "ом", "ем",
              "ы", "и", "а", "я", "о", "е", "у", "ю", "ь", "й")

STOP_WORDS = {"в", "во", "на", "из", "с", "со", "и", "к", "у", "по", "за", "для", "под", "над", "о", "об", "от",
               "до", "не", "а", "же", "ли", "это", "мне", "нам", "пожалуйста", "еще", "ещё", "еще", "чуть", "чуть-чуть"}
NUM_WORDS = {
    "один": 1, "одна": 1, "одно": 1, "два": 2, "две": 2, "три": 3, "четыре": 4, "пять": 5,
    "шесть": 6, "семь": 7, "восемь": 8, "девять": 9, "десять": 10, "одиннадцать": 11,
    "двенадцать": 12, "пятнадцать": 15, "двадцать": 20, "полтора": 1.5, "полкило": 0.5,
    "поллитра": 0.5, "пару": 2, "немного": None,
}
UNIT_WORDS = {
    "шт": ("count", 1), "штук": ("count", 1), "штуки": ("count", 1), "штука": ("count", 1),
    "штучек": ("count", 1), "штучка": ("count", 1), "пачка": ("count", 1), "пачки": ("count", 1),
    "пачек": ("count", 1), "упаковка": ("count", 1), "упаковки": ("count", 1), "банка": ("count", 1),
    "банки": ("count", 1), "банок": ("count", 1), "бутылка": ("count", 1), "бутылки": ("count", 1),
    "г": ("mass", 1), "грамм": ("mass", 1), "грамма": ("mass", 1), "граммов": ("mass", 1),
    "кг": ("mass", 1000), "килограмм": ("mass", 1000), "килограмма": ("mass", 1000),
    "кило": ("mass", 1000),
    "мл": ("vol", 1), "миллилитр": ("vol", 1), "миллилитра": ("vol", 1), "миллилитров": ("vol", 1),
    "л": ("vol", 1000), "литр": ("vol", 1000), "литра": ("vol", 1000), "литров": ("vol", 1000),
}
# product stock unit name (Grocy quantity_units.name) -> (base, mult in that base per 1 unit)
PRODUCT_UNIT = {
    "Piece": ("count", 1), "Pack": ("count", 1), "g": ("mass", 1), "kg": ("mass", 1000),
    "ml": ("vol", 1), "l": ("vol", 1000),
}
UNIT_RU = {"count": "шт", "mass": "г", "vol": "мл", "other": ""}


def normalize(s):
    s = str(s or "").lower().translate(DIACRITICS)
    return s


def raw_tokens(s):
    return re.findall(r"[a-zа-я0-9]+", normalize(s))


def stem(w):
    if len(w) > 4:
        for e in RU_ENDINGS:
            if w.endswith(e) and len(w) - len(e) >= 3:
                return w[:-len(e)]
    return w


def canon(tok):
    if tok in SYN:
        return SYN[tok]
    if len(tok) >= 4:
        for k, v in SYN.items():
            if len(k) >= 4 and (tok.startswith(k[:4]) or k.startswith(tok[:4])):
                return v
    return tok


def stem_tokens(tokens):
    return [stem(canon(t)) for t in tokens]


LOC_WORDS = {"холодильник": 3, "холодильнике": 3, "холодильника": 3, "холод": 3,
             "морозилка": 4, "морозилку": 4, "морозилке": 4, "морозилки": 4,
             "кладовка": 11, "кладовку": 11, "кладовке": 11, "кладовки": 11}


def parse_what(text):
    """Split «два литра молока в холодильник» into amount, unit, location hint and product words."""
    amount, unit, loc_hint = None, None, None
    keep = []
    for tok in raw_tokens(text):
        if tok in LOC_WORDS:
            loc_hint = LOC_WORDS[tok]
            continue
        if tok.replace(".", "").replace(",", "").isdigit():
            try:
                amount = float(tok.replace(",", "."))
                continue
            except Exception:
                pass
        if tok in NUM_WORDS:
            if NUM_WORDS[tok] is not None:
                amount = float(NUM_WORDS[tok])
            continue
        if tok in UNIT_WORDS:
            unit = UNIT_WORDS[tok]
            continue
        if tok in STOP_WORDS or len(tok) <= 1:
            continue
        keep.append(tok)
    return amount, unit, " ".join(keep), loc_hint


def parse_number(text):
    m = re.search(r"(\d+([.,]\d+)?)", str(text or ""))
    if m:
        try:
            return float(m.group(1).replace(",", "."))
        except Exception:
            return None
    for tok in raw_tokens(text):
        if tok in NUM_WORDS and NUM_WORDS[tok] is not None:
            return float(NUM_WORDS[tok])
    return None


def fmt_amount(x):
    try:
        x = float(x)
    except Exception:
        return str(x)
    if abs(x - round(x)) < 1e-6:
        return str(int(round(x)))
    return ("%.2f" % x).rstrip("0").rstrip(".")


# ---------------------------------------------------------------- matching
def score_name(what, name):
    qt = raw_tokens(what)
    if not qt:
        return 0.0
    nt = raw_tokens(name)
    if not nt:
        return 0.0
    q = stem_tokens(qt)
    n = stem_tokens(nt)
    if q == n:
        return 1.0
    # every query word appears in the product name (prefix >= 4 chars counts as a match)
    def hit(a, b):
        return a == b or (len(a) >= 4 and len(b) >= 4 and (a.startswith(b) or b.startswith(a)))
    if all(any(hit(qw, nw) for nw in n) for qw in q):
        return 0.93 if len(q) == len(n) else 0.9
    # the product name's words all appear in the query (typo-tolerant "умный" direction)
    if all(any(hit(nw, qw) for qw in q) for nw in n) and len(n) <= len(q):
        return 0.86
    matched = sum(1 for qw in q if any(hit(qw, nw) for nw in n))
    best = 0.0
    if matched:
        best = 0.45 + 0.4 * (matched / max(1, len(q)))
    if normalize(what).strip() and normalize(what).strip() in normalize(name):
        best = max(best, 0.82)
    # letter overlap fallback (a misheard word): share of common prefix characters
    if best == 0.0 and len(qt) == 1 and len(qt[0]) >= 4:
        w = qt[0]
        for nw in n:
            pre = 0
            for a, b in zip(w, nw):
                if a != b:
                    break
                pre += 1
            frac = pre / max(len(w), len(nw))
            if frac >= 0.55:
                best = max(best, 0.5 + 0.3 * frac)
            best = max(best, frac * 0.6)
    return best


def rank_products(what, products, stock, prefer_in_stock=False):
    out = []
    for p in products:
        s = score_name(what, p.get("name", ""))
        if s <= 0:
            continue
        on_hand = stock.get(p["id"], 0)
        base = round(min(s, 1.0), 3)
        rank = base + (0.02 if (prefer_in_stock and on_hand > 0) else 0.0)
        out.append({"id": p["id"], "name": p.get("name", ""), "score": base, "rank": rank,
                    "stock": on_hand, "loc": p.get("location_id") or 3,
                    "unit": PRODUCT_UNIT.get(UNIT_NAMES.get(p.get("qu_id_stock")), ("count", 1))})
    out.sort(key=lambda x: (-x["rank"], -x["stock"], x["name"]))
    return out


UNIT_NAMES = {}


def load_world():
    global UNIT_NAMES
    products = api("objects/products") or []
    units = api("objects/quantity_units") or []
    UNIT_NAMES = {u["id"]: u.get("name", "") for u in units}
    stock_rows = api("objects/stock") or []
    stock = {}
    for r in stock_rows:
        try:
            stock[r["product_id"]] = round(stock.get(r["product_id"], 0) + float(r.get("amount") or 0), 3)
        except Exception:
            pass
    return products, stock


# ---------------------------------------------------------------- pending state
def load_pending():
    try:
        if not STATE.exists():
            return None
        d = json.loads(STATE.read_text())
        if time.time() - float(d.get("ts") or 0) > PENDING_TTL:
            clear_pending()
            return None
        return d
    except Exception:
        return None


def save_pending(pending):
    pending["ts"] = time.time()
    try:
        STATE.write_text(json.dumps(pending, ensure_ascii=False))
    except Exception as e:
        log(f"pending save failed: {e}")


def clear_pending():
    try:
        STATE.unlink()
    except Exception:
        pass


# ---------------------------------------------------------------- actions
def run_script(name, args):
    path = _SCRIPTS / name
    try:
        r = subprocess.run([sys.executable, str(path)] + [str(a) for a in args],
                           capture_output=True, text=True, timeout=60)
        lines = [ln for ln in (r.stdout or "").strip().splitlines() if ln.strip()]
        if lines:
            try:
                return json.loads(lines[-1])
            except Exception:
                pass
        return {"ok": False, "error": (r.stderr or r.stdout or "no output").strip()[:200]}
    except Exception as e:
        return {"ok": False, "error": str(e)[:200]}


def ask_amount(opt):
    base_prod = opt.get("unit", ("count", 1))[0]
    if base_prod == "mass":
        return f"Сколько добавить: {opt['name']}? Скажи с количеством, например: добавь 500 грамм."
    if base_prod == "vol":
        return f"Сколько добавить: {opt['name']}? Скажи с количеством, например: добавь 500 миллилитров."
    return ""


def do_add(opt, amount, unit_user, loc):
    base_prod, mult_prod = opt.get("unit", ("count", 1))
    amt = amount if amount is not None else 1.0
    if unit_user:
        ub, um = unit_user
        if ub == base_prod:
            amt = amt * um / mult_prod
    loc_id = int(loc) if str(loc or "").strip().isdigit() else int(opt.get("loc") or 3)
    res = run_script("stock_add.py", ["", opt["name"], fmt_amount(amt), loc_id, "", "", ""])
    if not res.get("ok"):
        err = str(res.get("error") or "не получилось")
        return f"Не получилось добавить {opt['name']}: {err}"
    unit_ru = UNIT_RU.get(base_prod, "")
    line = f"Добавила: {res.get('name') or opt['name']}, {fmt_amount(res.get('amount', amt))} {unit_ru}".rstrip()
    exp = str(res.get("expires") or res.get("best_before_date") or "")
    if exp and len(exp) >= 10:
        try:
            y, m, d = exp[:10].split("-")
            line += f", до {d}.{m}"
        except Exception:
            pass
    return line


def do_remove(opt, amount, spoiled):
    amt = amount if amount is not None else 1.0
    res = run_script("stock_consume.py", ["", opt["name"], fmt_amount(amt), "1" if spoiled else "0"])
    if not res.get("ok"):
        err = str(res.get("error") or "не получилось")
        if "в запасе 0" in err or "нечего" in err:
            return f"{opt['name']}: в запасе нет, списывать нечего."
        if "не найден" in err.lower():
            return f"{opt['name']} не найден в справочнике."
        return f"Не получилось списать {opt['name']}: {err}"
    base_prod = opt.get("unit", ("count", 1))[0]
    unit_ru = UNIT_RU.get(base_prod, "")
    left = res.get("left")
    line = f"Списала: {opt['name']}, {fmt_amount(res.get('amount', amt))} {unit_ru}".rstrip()
    if left is not None:
        line += f". Осталось {fmt_amount(left)} {unit_ru}".rstrip()
    if res.get("capped"):
        line += " (в запасе было меньше)"
    if spoiled:
        line += ". Отмечено как выброшенное"
    return line


def describe_options(options):
    parts = []
    for i, o in enumerate(options[:3], 1):
        tail = ""
        if o.get("stock"):
            ub = UNIT_RU.get(o.get("unit", ("count", 1))[0], "")
            tail = f" (в запасе {fmt_amount(o['stock'])} {ub})".rstrip()
        parts.append(f"{i}) {o['name']}{tail}")
    return ", ".join(parts)


def execute(action, opt, amount, unit_user, loc, spoiled):
    if action == "add":
        return do_add(opt, amount, unit_user, loc)
    return do_remove(opt, amount, spoiled)


def main():
    act = (sys.argv[1] if len(sys.argv) > 1 else "").strip().lower()
    what = (sys.argv[2] if len(sys.argv) > 2 else "").strip()
    loc = (sys.argv[3] if len(sys.argv) > 3 else "").strip()
    spoiled_flag = (sys.argv[4] if len(sys.argv) > 4 else "").strip().lower() in ("1", "true", "yes")
    log(f"act={act} what={what!r} loc={loc} spoiled={spoiled_flag}")

    if act == "pick":
        pending = load_pending()
        if not pending:
            print("")
            return 0
        low = normalize(what)
        idx = None
        if re.search(r"\b(перв|1)\b", low) or low.startswith("перв") or low.strip() == "1":
            idx = 0
        elif re.search(r"\b(втор|2)\b", low) or low.startswith("втор") or low.strip() == "2":
            idx = 1
        elif re.search(r"\b(трет|3)\b", low) or low.startswith("трет") or low.strip() == "3":
            idx = 2
        elif any(w in low for w in ("отмена", "отмени", "не надо", "нет")):
            clear_pending()
            print("Хорошо, отменила.")
            return 0
        options = pending.get("options") or []
        if idx is not None:
            if idx >= len(options):
                print("Такого варианта нет: назови точнее.")
                return 0
            opt = options[idx]
        else:
            # the follow-up may repeat the product name more precisely
            ranked = sorted(options, key=lambda o: -score_name(what, o["name"]))
            if not ranked or score_name(what, ranked[0]["name"]) < 0.55:
                print("Не поняла, какой вариант. Скажи «первое» или «второе».")
                return 0
            opt = ranked[0]
        clear_pending()
        print(execute(pending.get("act", "add"), opt, pending.get("amount"), pending.get("unit"),
                      pending.get("loc"), pending.get("spoiled", False)))
        return 0

    amount, unit_user, product_words, loc_hint = parse_what(what)
    if not loc and loc_hint:
        loc = str(loc_hint)
    if not product_words.strip():
        print("Не поняла название продукта. Скажи, например: добавь в запас два яйца.")
        return 0
    products, stock = load_world()
    ranked = rank_products(product_words, products, stock, prefer_in_stock=(act == "remove"))
    if not ranked or ranked[0]["score"] < 0.5:
        print(f"Не нашла «{product_words}» в справочнике. Скажи название иначе или добавь его сканером.")
        return 0
    top = ranked[0]
    second = ranked[1] if len(ranked) > 1 else None
    confident = top["score"] >= 0.88 and (not second or second["score"] <= top["score"] - 0.08 or second["score"] < 0.6)
    if confident:
        if act == "add" and amount is None:
            guard = ask_amount(top)
            if guard:
                print(guard)
                return 0
        print(execute(act, top, amount, unit_user, loc, spoiled_flag))
        return 0
    # ambiguous: keep the best three distinct names and ask
    options, seen = [], set()
    for c in ranked:
        if c["name"] in seen:
            continue
        seen.add(c["name"])
        options.append(c)
        if len(options) == 3:
            break
    save_pending({"act": act, "options": options, "amount": amount, "unit": unit_user,
                  "loc": loc, "spoiled": spoiled_flag})
    print(f"Уточни, что именно: {describe_options(options)}? Скажи «первое», «второе» или «третье».")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        log(f"ERROR {e}")
        print("Что-то пошло не так при работе с запасом.")
        sys.exit(0)

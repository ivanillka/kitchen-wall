#!/usr/bin/env python3
"""Build /config/www/kitchen/match.json — how much of each recipe is in stock.

Reads Grocy stock (GET /api/stock) and products, scores every recipe in
recipes.json (slug, ingredients), writes a compact snapshot the kitchen app
can fetch without ever holding the API key. Per recipe: h/t/p counts, m/mi missing names/ids and
f - a "10..." string of per-ingredient have/not flags aligned with the recipe ingredient list.

Usage: python3 build_match.py [recipes.json] [out.json]
Key:   GROCY-API-KEY env var, or grocy_api_key in /config/secrets.yaml,
       or ~/grocy-api-key.txt
"""
import datetime, difflib, json, os, re, sys, pathlib, unicodedata, urllib.request
from functools import lru_cache
from concurrent.futures import ThreadPoolExecutor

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


_GET_CACHE: dict = {}


def get(path):
    if path in _GET_CACHE:
        return _GET_CACHE[path]
    url = f"{BASE}/api/{path}" + ("&" if "?" in path else "?") + "GROCY-API-KEY=" + KEY
    with urllib.request.urlopen(url, timeout=30) as r:
        data = json.loads(r.read().decode())
    _GET_CACHE[path] = data
    return data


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

CYR = {"а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e", "ж": "zh", "з": "z", "и": "i",
       "й": "y", "к": "k", "л": "l", "м": "m", "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t",
       "у": "u", "ф": "f", "х": "h", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "shch", "ъ": "", "ы": "y",
       "ь": "", "э": "e", "ю": "yu", "я": "ya", "і": "i", "ї": "i", "є": "e", "ґ": "g"}

# Substitution families: an ingredient / product belongs to the family whose keyword phrase occurs
# in its normalised latin name (any word order, word-level or 5+ char prefix). Lets "колбаса"
# match any kolbasa/salami/sausage in stock (another manufacture / variant of the same item).
KINDS = {
    "olive_oil": ["olivkovoe maslo", "olive oil", "olio", "extra virgin"],
    "veg_oil": ["rastitelnoe maslo", "sunflower oil", "podslnecnicoe maslo", "vegetable oil", "slunecnicovy olej"],
    "sesame_oil": ["kunzhutnoe maslo", "sesame oil", "sezamovy olej"],
    "butter": ["slivochnoe maslo", "maslo", "butter", "maslo sladke"],
    "cheese": ["syr", "cheese", "emmentaler", "parmezan", "parmesan", "parmazan", "gouda", "edam", "mozzarella",
               "mascarpone", "feta", "cheddar", "burrata", "kasetaler", "kaese", "eidam"],
    "cottage_cheese": ["tvaroh", "cottage cheese", "tvorog", "quark"],
    "yogurt": ["jogurt", "yogurt", "yoghurt"],
    "sour_cream": ["smetana", "sour cream", "kysana smetana"],
    "cream": ["slivki", "cream", "slehacka", "smotana na slahanie"],
    "kolbasa": ["kolbasa", "klobasa", "salami", "salama", "sausage", "kielbasa", "chorizo", "bratwurst",
                "jamon", "prosciutto", "parky", "parenky", "tocenka", "sunkа", "sunka", "slanina"],
    "flour": ["muka", "flour", "mouka"],
    "sugar": ["sahar", "sugar", "cukr"],
    "salt": ["sol", "salt", "sul"],
    "pepper_black": ["chernyy perets", "chernyy perec", "black pepper", "cerny pepr", "belyy perets", "belyy perec"],
    "milk": ["moloko", "mleko", "milk"],
    "eggs": ["yaytsa", "eggs", "jajka", "vejce", "yaytso", "vajicka"],
    "garlic": ["chesnok", "cesnek", "garlic", "palicka cesneku"],
    "onion": ["luk", "cibule", "onion", "cibulka"],
    "tomato": ["pomidor", "pomidory", "rajcata", "rajce", "tomat", "paradajky", "tomaty"],
    "potato": ["kartofel", "brambory", "potato", "zemak"],
    "carrot": ["morkov", "mrkev", "carrot", "mrkvicka"],
    "lemon": ["limon", "citron", "lemon"],
    "lime": ["laym", "lime", "limeta"],
    "pasta": ["pasta", "spagetti", "spaghetti", "penne", "makarony", "těstoviny", "testoviny", "fusilli", "tagliatelle"],
    "rice": ["ris", "rice", "ryze", "ryza", "jasmínová rýže", "basmati"],
    "chicken": ["kuritsa", "kurinye", "chicken", "kureci", "kuriatko", "prsia"],
    "beef": ["govyadina", "beef", "hovezi", "hovězí"],
    "pork": ["svinina", "pork", "veprove", "veprzove"],
    "turkey": ["indeyka", "turkey", "kruti", "krutí"],
    "salmon": ["losos", "salmon"],
    "tuna": ["tunets", "tuna", "tunak"],
    "fish": ["ryba", "ryby", "fish", "rybi", "pangasius", "treska", "dorsch"],
    "shrimp": ["krevetki", "krevetka", "shrimp", "prawn", "kreveta", "krevety", "gambas"],
    "mushroom": ["griby", "houby", "mushroom", "zampion", "zampiony", "champignon", "hliva", "shitake", "maslaki", "liška", "lisa"],
    "bread": ["hleb", "bread", "chleb", "toast", "bageta", "vika", "veka", "rohlik"],
    "honey": ["med", "honey"],
    "cauliflower": ["tsvetnaya kapusta", "cvetnaya kapusta", "cauliflower", "kvetak", "karfiol"],
    "broccoli": ["brokkoli", "broccoli", "brokolice"],
    "cabbage": ["kapusta", "cabbage", "zeli", "kel", "kapusta bila", "kapusta cervena", "red cabbage", "cervene zeli"],
    "cucumber": ["ogurets", "ogurec", "ogurcy", "ogurtsy", "ogurchik", "cucumber", "okurka", "okurky", "pickle", "nakladane okurky"],
    "bell_pepper": ["paprika", "bell pepper", "bolgarskiy perets", "bolgarskiy perec", "sladka paprika", "kapie", "baby paprika"],
    "zucchini": ["kabachok", "kabachki", "zucchini", "courgette", "cuketa", "cukety"],
    "eggplant": ["baklazhan", "baklazhany", "eggplant", "aubergine", "lilek", "lilky", "patlizan"],
    "pumpkin": ["tykva", "pumpkin", "dyne", "tykev", "hokaido", "butternut", "dynovy"],
    "spinach": ["shpinat", "spinach", "spenat", "spenat listovy"],
    "lettuce": ["salat", "lettuce", "rukola", "rukkola", "arugula", "rocket", "ledovy salat", "hlavkovy salat", "listovy salat"],
    "celery": ["selderey", "celery", "celer", "celerova nat"],
    "leek": ["porey", "leek", "porek", "luk porey"],
    "peas": ["goroshek", "goroh", "peas", "hrasek", "mrazene hrasek"],
    "corn": ["kukuruza", "corn", "maize", "kukurice", "kukurica"],
    "beans": ["fasol", "beans", "fazole", "bean", "cocka", "lentil", "chechevitsa", "socovice", "cizrna"],
    "beet": ["svekla", "beetroot", "beet", "cvikla", "cervena repa"],
    "radish": ["redis", "rediski", "redkva", "radish", "redkev", "redkvicka"],
    "olives": ["olivki", "olives", "olivy", "maseny", "masliny", "olive"],
    "avocado": ["avokado", "avocado", "avokádo"],
    "banana": ["banan", "banany", "banana", "bananek"],
    "apple": ["yabloko", "yabloki", "apple", "jablko", "jablka"],
    "pear": ["grusha", "pear", "hruska", "hrusky"],
    "orange": ["apelsin", "orange", "pomeranc"],
    "mandarin": ["mandarin", "mandarinka", "tangerine"],
    "grapes": ["vinograd", "grapes", "hrozny"],
    "strawberry": ["klubnika", "strawberry", "jahoda", "jahody"],
    "raspberry": ["malina", "raspberry", "malina", "maliny"],
    "blueberry": ["chernika", "blueberry", "boruvka", "bilberry"],
    "blackberry": ["ezhevika", "blackberry", "ostruzina"],
    "ginger": ["imbir", "ginger", "zazvor"],
    "chili": ["chili", "chilli", "chily", "feferonka", "chilli papricka"],
    "parsley": ["petrushka", "parsley", "petrzel"],
    "dill": ["ukrop", "dill", "kopr"],
    "basil": ["bazilik", "basil", "bazalka"],
    "mint": ["myata", "mint", "mata"],
    "cilantro": ["kinza", "koriandr", "cilantro", "coriander"],
    "rosemary": ["rozmarin", "rosemary", "rozmaryn"],
    "thyme": ["timyan", "thyme", "tymian", "chabrec"],
    "oregano": ["oregano", "dobromysl"],
    "bay_leaf": ["lavrovyy list", "lavrushka", "bay leaf", "bobkovy list"],
    "nuts": ["orehi", "nuts", "orechy", "orech"],
    "almond": ["mindal", "almonds", "mandle"],
    "walnut": ["gretskiy oreh", "walnut", "vlassky orech"],
    "pine_nuts": ["kedrovye", "pine nuts", "piniove orisky", "pignola"],
    "sesame": ["kunzhut", "sesame", "sezam"],
    "mustard": ["gorchitsa", "mustard", "horcice"],
}

# Extra substitution coverage (variants, cross-language names, inflections).
KINDS["olive_oil"] += ["olivovy olej", "olivovy", "olivkovoe"]
KINDS["veg_oil"] += ["repkovy olej", "slunecnicovy olej", "rostlinny olej", "olej repkovy", "olej slunecnicovy",
                     "neytralnoe maslo", "rapsovoe maslo", "podsolnechnoe maslo", "maslo dlya zharki",
                     "maslo dlya obzharki", "maslo dlya podzharivaniya"]
KINDS.pop("cheese", None)
KINDS["hard_cheese"] = ["syr", "cheese", "emmentaler", "parmezan", "parmesan", "parmazan", "gouda", "edam", "eidam",
                        "cheddar", "grana", "padano", "pecorino", "manchego", "maasdam", "tilsit", "kasetaler",
                        "kaese", "provolone", "wensleydale", "gruyer", "graviyer", "syr tverdyy", "tverdyy syr",
                        "amerikanskiy syr"]
KINDS["soft_cheese"] = ["mozzarella", "motsarella", "mascarpone", "ricotta", "burrata", "brie", "camembert",
                        "feta", "suluguni", "brynza", "brinza", "halloumi", "adygeyskiy", "chechil",
                        "slivochnyy syr", "cream cheese", "philadelphia"]
KINDS["fish"] += ["anchous", "anchousy", "anchousov", "anchovy", "anchoa", "sardel", "sardinka", "sardinky"]
KINDS["cream"] += ["slivok"]
KINDS["eggs"] += ["yaits"]
KINDS["mustard"] += ["moutarde", "dijon"]
KINDS["mayonnaise"] = ["mayonez", "majoneza", "majonez", "mayonnaise", "mayo"]
KINDS["broth"] = ["bulyon", "vyvar", "knorr", "bouillon", "broth"]
KINDS["ketchup"] = ["ketchup", "kecup", "kecap"]
KINDS["water"] = ["voda", "water"]

# Products that only look like a family but are not a substitute (condensed or plant "milk" is not milk).
EXCLUDE_FAMILY = {
    "milk": ["zahustene", "condensed", "susene", "kokos", "mandl", "ovesn", "sojov", "ryzov", "rastlinne",
             "plant", "almond", "soy", "oat", "coconut"],
    "veg_oil": ["sardinky", "tunak", "tuna", "ryba", "rybi", "olivy", "olivki", "susene", "sušene"],
    "tomato": ["fasol", "fazole", "beans", "boby", "sardinky", "sous", "sauce", "souse", "soup", "sup",
               "ketchup", "kecup", "juice", "sok"],
    "carrot": ["kost", "kosti", "kostochka"],
    "mayonnaise": ["mayoran", "majoran", "marjoram"],
}

# Kitchen tools that sometimes sit in a recipe ingredient list (Lazerson-style notes): never count them.
EQUIP_RE = re.compile(
    r"\b(кастрюл\w*|сито|дуршлаг\w*|марл\w*|полотенц\w*|термометр\w*|груз|миск\w*|тарелк\w*|вилк\w*|венчик\w*|"
    r"блендер\w*|нож|доск\w*|форм\w*|крышк\w*|пакет\w*|плёнк\w*|пленк\w*|фольг\w*|пергамент\w*|духовк\w*|"
    r"микроволнов\w*|сотейник\w*|шумовк\w*|половник\w*|лопатк\w*|щипц\w*|кисточк\w*|пиал\w*|решётк\w*|"
    r"решетк\w*|контейнер\w*|бутылк\w*|скалк\w*|ступк\w*|пестик\w*|ситечк\w*|мешок\w*|перчатк\w*|"
    r"салфетк\w*|стакан\w*|трубочк\w*|шпажк\w*|зубочистк\w*|керамическ\w*|диаметр\w*|стеклянн\w*)\b",
    re.I)


def key(s):
    """Lowercase, transliterate cyrillic to latin, strip diacritics, keep [a-z0-9 ] words."""
    s = (s or "").lower().replace("ё", "е")
    s = "".join(CYR.get(ch, ch) for ch in s)
    s = unicodedata.normalize("NFKD", s)
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


_ENDINGS = ("yami", "ami", "ogo", "ego", "omu", "emu", "ymi", "imi", "aya", "yaya", "uyu", "yuyu",
            "ov", "ev", "ey", "oy", "om", "em", "ah", "yah", "ou", "ech", "am", "yam", "im", "ym", "ich", "ych")


@lru_cache(maxsize=None)
def _stem(w):
    """Crude RU/CZ stemmer: strips one multi-char case ending, then trailing vowels."""
    for suf in _ENDINGS:
        if w.endswith(suf) and len(w) - len(suf) >= 3:
            w = w[:-len(suf)]
            break
    while len(w) > 3 and w[-1] in "aeiouy":
        w = w[:-1]
    return w


@lru_cache(maxsize=None)
def _tok_hit(tok, w):
    if tok == w:
        return True
    if len(tok) >= 5 and len(w) >= 5 and abs(len(tok) - len(w)) <= 2 and (tok.startswith(w) or w.startswith(tok)):
        return True
    # inflected forms: "молока" vs "moloko", "сыром" vs "syr", "мукой" vs "muka"
    st, sw = _stem(tok), _stem(w)
    if st and sw:
        if st == sw:
            return True
        if len(sw) >= 5 and st.startswith(sw) and len(st) - len(sw) <= 1:
            return True
    if len(w) <= 4 and tok.startswith(w) and len(tok) - len(w) <= 3:
        return True
    return False


def _has_phrase(tokens, phrase):
    return all(any(_tok_hit(t, w) for t in tokens) for w in phrase.split())


@lru_cache(maxsize=None)
def family_of(k):
    tokens = k.split()
    best, bl = None, 0
    for fam, kws in KINDS.items():
        for w in kws:
            if _has_phrase(tokens, w) and len(w) > bl:
                best, bl = fam, len(w)
    if best in EXCLUDE_FAMILY:
        ex = EXCLUDE_FAMILY[best]
        if any(_tok_hit(t, x) or t.startswith(x) for t in tokens for x in ex):
            return None
    return best


def is_equipment_row(row):
    """True for a tool/utensil row (no amount and no unit, equipment wording)."""
    if len(row) > 1 and str(row[1] or "").strip():
        return False
    if len(row) > 2 and str(row[2] or "").strip():
        return False
    return bool(EQUIP_RE.search(str(row[0] or "")))


def is_always_have(text):
    """Tap water is not tracked in Grocy but is always on hand."""
    return family_of(key(text)) == "water"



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

    KEY_PROD = [(p["id"], p["name"], key(p["name"])) for p in products]
    PFF = [(pid, nm, pk, family_of(pk)) for pid, nm, pk in KEY_PROD]

    PID_CACHE: dict = {}

    def pid_for(text):
        if text in PID_CACHE:
            return PID_CACHE[text]
        res = _pid_for(text)
        PID_CACHE[text] = res
        return res

    def _pid_for(text):
        n = norm(text)
        a = ALIAS.get(n)
        p = a if a in by_id else (prod_id.get(canon(text)) or prod_id.get(n))
        k = key(text)
        if not p and k:
            for pid, _nm, pk in KEY_PROD:
                if pk == k:
                    p = pid
                    break
        # canonical product known & in stock -> done
        if p and p in in_stock:
            return p
        if k:
            fam = family_of(k)
            if fam:
                # another manufacture / variant of the same item that IS in stock
                ins = [pid for pid, _nm, pk, pf in PFF if pf == fam and pid in in_stock]
                if ins:
                    return ins[0]
        if p:
            return p
        if k:
            best_s, best_pid = 0.0, None
            lk = len(k)
            for pid, _nm, pk in KEY_PROD:
                if abs(len(pk) - lk) > max(4, lk // 3):
                    continue  # length gate: wins most of the difflib cost
                sm = difflib.SequenceMatcher(None, k, pk)
                if sm.quick_ratio() < 0.87:
                    continue
                sc = sm.ratio()
                if sc > best_s:
                    best_s, best_pid = sc, pid
            if best_s >= 0.87:
                return best_pid
        return None

    # product id -> amount in stock (only positive amounts) and earliest best-before date
    in_stock = {}
    stock_due = {}
    for row in stock:
        pid = row.get("product_id")
        amt = float(row.get("amount") or 0)
        if amt > 0 and pid in by_id:
            in_stock[pid] = round(in_stock.get(pid, 0) + amt, 3)
            bb = str(row.get("best_before_date") or "")[:10]
            if bb and (pid not in stock_due or bb < stock_due[pid]):
                stock_due[pid] = bb

    today = datetime.date.today()

    def sub_of(text, pid):
        """Substitute label per ingredient: product name|status(ok|soon|exp)|DD.MM (empty when no substitution)."""
        if is_always_have(text):
            return ""
        if pid is None or pid not in in_stock:
            return ""
        nm = by_id[pid]["name"]
        bb = stock_due.get(pid) or ""
        stt, dd = "ok", ""
        if bb:
            try:
                d = (datetime.date.fromisoformat(bb) - today).days
                dd = bb[8:10] + "." + bb[5:7]
                stt = "exp" if d < 0 else ("soon" if d <= 2 else "ok")
            except Exception:
                pass
        return nm + "|" + stt + "|" + dd

    recipes = json.loads(RECIPES.read_text())
    out = {}
    for r in recipes:
        slug = r.get("k")
        if not slug:
            continue
        core = [i for i in r["i"] if not i[3] and not is_equipment_row(i)] or r["i"]
        have, missing, missing_ids, seen_mi = [], [], [], set()
        flags = []  # per-ingredient "have in stock" boolean, aligned with r["i"] (1 = есть, 0 = нет)
        subs = []   # per-ingredient substitute label, aligned with r["i"] ("" = no substitution shown)
        for ii in r["i"]:
            if is_equipment_row(ii) or is_always_have(ii[0]):
                flags.append(1)
                subs.append("")
            else:
                pid_i = pid_for(ii[0])
                flags.append(1 if pid_i in in_stock else 0)
                subs.append(sub_of(ii[0], pid_i))
        for i in core:
            if is_always_have(i[0]):
                have.append(canon(i[0]))
                continue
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
            "f": "".join("1" if x else "0" for x in flags),
            "sub": subs,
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
        def _uf(pid):
            try:
                return get(f"userfields/products/{pid}")
            except Exception:  # noqa: BLE001
                return None
        with ThreadPoolExecutor(max_workers=8) as ex:
            UF = dict(zip([p["id"] for p in products], ex.map(_uf, [p["id"] for p in products])))
        for p in products:
            k = None
            try:
                uf = UF.get(p["id"])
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
            dated = [b for b in batches if b.get("due")]
            if dated:
                best = min(dated, key=lambda b: b.get("due") or "9999-99-99")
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

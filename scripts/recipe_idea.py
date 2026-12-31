#!/usr/bin/env python3
"""recipe_idea.py - suggests a recipe from what is actually in the kitchen.

Two branches:
  * library search - scores the existing recipes.json against the stock (ingredient coverage,
    bonus for expiring products); when the best match covers >= 80 % it is offered as is;
  * generation - asks an LLM for a new recipe built from the stock (strict JSON, validated,
    one retry) when the library has nothing close.

The candidate is written to /config/www/kitchen/recipe_idea.json with status "pending" and
waits for a human yes (wall card / voice). Nothing is written to Obsidian here: the laptop
script recipe_commit.py picks up status "approved" and commits the note + recipes.json sync.

CLI:
  recipe_idea.py new ["wish"]     library first, generate only when nothing covers 80 %
  recipe_idea.py search "wish"    library only (no LLM)
  recipe_idea.py approve [id]     mark the pending idea approved
  recipe_idea.py reject [id]      drop the pending idea
  recipe_idea.py status           print the current idea as one line

Paths can be overridden through env (KITCHEN_WWW) so the script runs in tests away from HA.
"""
from __future__ import annotations

import json
import os
import pathlib
import random
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.request

WWW = pathlib.Path(os.environ.get("KITCHEN_WWW", "/config/www/kitchen"))
SECRETS = pathlib.Path(os.environ.get("KITCHEN_SECRETS", "/config/secrets.yaml"))
IDEA_OUT = WWW / "recipe_idea.json"
INBOX_OUT = WWW / "recipe_inbox.json"
HISTORY_OUT = WWW / "recipe_ideas_history.json"
ADMIN_OUT = WWW / "recipe_admin.json"

COVERAGE_MIN = 0.8
MINUTES_MAX = 45
RESCUE_WISHES = {"спаси истекающее", "спаси просроченное", "истекающее", "просроченное", "просрочка", "спасай"}
DEEPSEEK_URL = os.environ.get("DEEPSEEK_URL", "https://api.deepseek.com/chat/completions")
DEEPSEEK_MODEL = os.environ.get("DEEPSEEK_MODEL", "deepseek-v4-flash")

EQUIPMENT = "плита, духовка, микроволновка, аэрогриль, блендер"

PANTRY_WORDS = {"соль", "перец", "вода", "сахар", "масло", "растительное", "оливковое", "сливочное",
                "черный", "белый", "молотый", "по", "вкусу"}

UNITS_OK = {"г", "кг", "мл", "л", "шт", "ч. л.", "ст. л.", "щепотка", "пучок", "зубчик", "ломтик",
            "стакан", "банка", "упаковка", "горсть", "по вкусу"}

_UNIT_FIX = {
    "гр": "г", "г.": "г", "g": "г", "грамм": "г", "грамма": "г", "граммов": "г",
    "кг": "кг", "kg": "кг", "килограмм": "кг",
    "мл": "мл", "ml": "мл", "миллилитр": "мл",
    "л": "л", "l": "л", "литр": "л",
    "шт": "шт", "шт.": "шт", "штука": "шт", "штук": "шт", "pcs": "шт",
    "ч.л.": "ч. л.", "ч л": "ч. л.", "чайная ложка": "ч. л.", "tsp": "ч. л.",
    "ст.л.": "ст. л.", "ст л": "ст. л.", "столовая ложка": "ст. л.", "tbsp": "ст. л.",
    "щепотка": "щепотка", "pinch": "щепотка",
    "пучок": "пучок", "bunch": "пучок",
    "зубчик": "зубчик", "зубчика": "зубчик", "clove": "зубчик",
    "ломтик": "ломтик", "slice": "ломтик",
    "стакан": "стакан", "cup": "стакан",
    "банка": "банка", "can": "банка",
    "упаковка": "упаковка", "пачка": "упаковка", "pack": "упаковка",
    "горсть": "горсть", "handful": "горсть",
    "по вкусу": "по вкусу", "по-вкусу": "по вкусу",
}

_ENDINGS = ("ами", "ями", "ого", "его", "ому", "ему", "ыми", "ими", "ой", "ей", "ое", "ее", "ая",
            "яя", "ые", "ие", "ий", "ый", "ия", "ья", "ов", "ев", "ам", "ям", "ах", "ях", "ом",
            "ем", "ую", "юю", "ы", "и", "а", "я", "у", "ю", "е", "о", "ь")


def norm(s: str) -> str:
    s = str(s or "").lower().replace("ё", "е")
    # strip diacritics letter by letter: NFKD on the whole string would split "й" into "и" + mark + space
    s = "".join(ch for ch in unicodedata.normalize("NFD", s) if unicodedata.category(ch) != "Mn")
    s = re.sub(r"[^a-zа-я0-9]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


# Czech (and a few English) product words map onto the Russian ingredient vocabulary so stock names
# like "Selske cerstve mleko" still match a recipe that asks for "молоко".
SYNONYMS = {
    "mleko": "молоко", "maslo": "масло", "jogurt": "йогурт", "syr": "сыр", "tvaroh": "творог",
    "vejce": "яйцо", "chleb": "хлеб", "cibule": "лук", "cesnek": "чеснок", "mrkev": "морковь",
    "brambory": "картофель", "rajcata": "помидоры", "okurka": "огурец", "kure": "курица",
    "maso": "мясо", "ryba": "рыба", "ryze": "рис", "mouka": "мука", "cukr": "сахар", "sul": "соль",
    "ocet": "уксус", "med": "мед", "susene": "сушеный", "rajcatovy": "томатный", "kecup": "кетчуп",
    "horcice": "горчица", "majoneza": "майонез", "smetana": "сметана", "polevka": "суп",
    "pecivo": "выпечка", "tvaroh": "творог", "tvarohu": "творог", "cheese": "сыр", "milk": "молоко",
    "butter": "масло", "egg": "яйцо", "eggs": "яйцо", "bread": "хлеб", "yogurt": "йогурт",
}


def tokens(s: str) -> list[str]:
    out = []
    for w in norm(s).split():
        if len(w) < 3:
            continue
        out.append(SYNONYMS.get(w, w))
    return out


def stem(w: str) -> str:
    for e in _ENDINGS:
        if w.endswith(e) and len(w) - len(e) >= 3:
            return w[: -len(e)]
    return w


def name_match(a: str, b: str) -> bool:
    ta, tb = tokens(a), tokens(b)
    if not ta or not tb:
        return False
    for wa in ta:
        sa = stem(wa)
        for wb in tb:
            sb = stem(wb)
            if sa == sb or (len(sa) >= 4 and len(sb) >= 4 and (sa.startswith(sb) or sb.startswith(sa))):
                return True
    return False


def load_json(path: pathlib.Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001 - missing or broken snapshot
        return default


def load_stock() -> list[dict]:
    """stock.json entries {id, name, u, a, d, due}; d = days left (negative = overdue)."""
    rows = load_json(WWW / "stock.json", [])
    out = []
    for r in rows if isinstance(rows, list) else []:
        if not isinstance(r, dict) or not r.get("name"):
            continue
        out.append({"name": str(r["name"]), "a": r.get("a"), "u": r.get("u") or "", "d": r.get("d")})
    out.sort(key=lambda x: (x["d"] if isinstance(x["d"], (int, float)) else 9999))
    return out


def load_recipes() -> list[dict]:
    rows = load_json(WWW / "recipes.json", [])
    return [r for r in rows if isinstance(r, dict) and r.get("t")] if isinstance(rows, list) else []


HISTORY_MAX = 50


def load_history() -> list[str]:
    h = load_json(HISTORY_OUT, {})
    titles = h.get("titles") if isinstance(h, dict) else None
    return [str(x) for x in titles] if isinstance(titles, list) else []


def save_history(titles: list[str]) -> None:
    try:
        HISTORY_OUT.write_text(json.dumps({"titles": titles[-HISTORY_MAX:]}, ensure_ascii=False), encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass


def is_pantry(name: str) -> bool:
    ws = norm(name).split()
    return bool(ws) and all(w in PANTRY_WORDS for w in ws) and any(w in ("соль", "перец", "вода", "сахар", "масло") for w in ws)


def stock_has(ing_name: str, stock: list[dict]) -> str | None:
    """Return the stock product name that matches an ingredient, or None."""
    if is_pantry(ing_name):
        return "базовое"
    for s in stock:
        if name_match(ing_name, s["name"]):
            return s["name"]
    return None


def score_recipe(rec: dict, stock: list[dict]) -> dict:
    ings = rec.get("i") or []
    need, have, missing, expiring = [], [], [], []
    primary_expiring = False
    for row in ings:
        if not row or not row[0]:
            continue
        nm = str(row[0])
        optional = bool(row[3]) if len(row) > 3 else False
        if optional:
            continue
        first_need = not need
        need.append(nm)
        hit = stock_has(nm, stock)
        if hit:
            have.append({"name": nm, "stock": hit})
            if hit != "базовое":
                st = next((s for s in stock if s["name"] == hit), None)
                if st and isinstance(st.get("d"), (int, float)) and st["d"] <= 3:
                    expiring.append(hit)
                    if first_need:
                        primary_expiring = True
        else:
            missing.append(nm)
    cov = (len(have) / len(need)) if need else 0.0
    return {"rec": rec, "coverage": round(cov, 3), "have": have, "missing": missing, "expiring": expiring,
            "need": need, "primary_expiring": primary_expiring}


# words in a wish that say nothing about the dish itself
WISH_STOP = {"из", "с", "со", "в", "во", "на", "и", "или", "для", "что", "как", "сделать", "приготовить",
             "придумать", "рецепт", "блюдо", "новый", "новое", "нового", "есть", "поесть", "можно", "нам",
             "у", "к", "о", "об", "про", "а", "не", "ли", "бы", "же", "спаси", "спасай", "истекающее",
             "истекающего", "истекающим", "просроченное", "просроченного", "просроченным", "просрочка",
             "хочу", "дай", "подскажи", "нужно", "надо", "чтобы", "это", "его", "ее", "их", "пожалуйста"}


def wish_words(wish: str) -> list[str]:
    out = []
    for w in tokens(wish):
        if w in WISH_STOP:
            continue
        out.append(stem(w))
    return out


def wish_matches(rec: dict, wish: str) -> bool:
    words = wish_words(wish)
    if not words:
        return True
    hay = " ".join([str(rec.get("t", ""))] + [str(x[0]) for x in (rec.get("i") or []) if x and x[0]]
                   + [str(t) for t in (rec.get("tg") or [])]
                   + [str(v.get("name", "")) for v in (rec.get("variants") or []) if isinstance(v, dict)])
    hay_words = [stem(w) for w in tokens(hay)]
    for w in words:
        if not any(h == w or (len(h) >= 4 and len(w) >= 4 and (h.startswith(w) or w.startswith(h))) for h in hay_words):
            return False
    return True


def wish_matches_loose(rec: dict, wish: str) -> bool:
    """Fallback for a wish that names a product (brand words, "что приготовить из X"): any recipe
    ingredient or title word matching ANY wish word counts."""
    words = wish_words(wish)
    if not words:
        return True
    hay = tokens(" ".join([str(rec.get("t", ""))] + [str(x[0]) for x in (rec.get("i") or []) if x and x[0]]
                          + [str(v.get("name", "")) for v in (rec.get("variants") or []) if isinstance(v, dict)]))
    stems = [stem(w) for w in hay]
    for w in words:
        for h in stems:
            if h == w or (len(h) >= 4 and len(w) >= 4 and (h.startswith(w) or w.startswith(h))):
                return True
    return False


def pick_from_library(wish: str, stock: list[dict], exclude: list[str] | None = None) -> dict | None:
    """Best library recipe for the wish. Recipes named in `exclude` (recently shown ideas) are skipped
    first; when nothing is left the wish is retried with a looser match, and only then a repeat wins."""
    wish_n = norm(wish)
    rescue = wish_n in {norm(w) for w in RESCUE_WISHES}
    if rescue:
        wish = ""
    ex = {norm(t) for t in (exclude or []) if str(t or "").strip()}

    def collect(matcher):
        out = []
        for rec in load_recipes():
            if wish and not matcher(rec, wish):
                continue
            sc = score_recipe(rec, stock)
            ok_normal = sc["coverage"] >= COVERAGE_MIN
            ok_rescue = bool(sc["expiring"]) and sc["coverage"] >= 0.5 and len(sc["missing"]) <= 1
            if not (ok_normal or ok_rescue):
                continue
            rank = sc["coverage"] * 100 + len(sc["expiring"]) * (14 if rescue else 6)
            if rescue and sc.get("primary_expiring"):
                rank += 15  # the expiring product is the main ingredient: a real rescue recipe (milk -> tvorog)
            sc["rank"] = rank
            sc["rescue"] = rescue
            out.append(sc)
        out.sort(key=lambda x: -x["rank"])
        return out

    def pick(cands):
        for sc in cands:
            if not ex or norm(str(sc["rec"].get("t", ""))) not in ex:
                return sc
        return None

    cands = collect(wish_matches)
    best = pick(cands)
    if best is None and wish:
        cands = collect(wish_matches_loose)
        best = pick(cands)
    # everything left was already shown: return None so cmd_new falls back to an LLM idea instead of
    # repeating the same recipe (Ivan: "Другой вариант" must give another dish)
    return best


def secrets_lookup(key: str) -> str:
    text = os.environ.get(key.upper(), "")
    if text:
        return text
    if not SECRETS.exists():
        return ""
    for line in SECRETS.read_text(encoding="utf-8", errors="ignore").splitlines():
        m = re.match(rf"^\s*{re.escape(key)}:\s*(\S+)\s*$", line)
        if m:
            return m.group(1).strip().strip("'\"")
    return ""


def fix_unit(u: str) -> str:
    raw = str(u or "").strip().lower()
    if not raw:
        return "шт"
    if raw in _UNIT_FIX:
        return _UNIT_FIX[raw]
    raw2 = raw.rstrip(".")
    if raw2 in _UNIT_FIX:
        return _UNIT_FIX[raw2]
    return raw if raw in UNITS_OK else "шт"


def fix_amount(v) -> str:
    s = str(v if v is not None else "").strip().replace(",", ".")
    if s.lower() in ("", "по вкусу", "to taste", "none", "null"):
        return ""
    try:
        f = float(s)
        return str(int(f)) if abs(f - int(f)) < 1e-9 else str(round(f, 2))
    except Exception:  # noqa: BLE001
        return s


def parse_times(t: dict) -> dict:
    def minutes(val) -> int | None:
        m = re.search(r"(\d+)", str(val or ""))
        return int(m.group(1)) if m else None
    prep, cook = minutes(t.get("prep_time")), minutes(t.get("cook_time"))
    total = minutes(t.get("total_time"))
    if total is None:
        total = (prep or 0) + (cook or 0) or None
    out = {}
    if prep is not None:
        out["prep_time"] = f"{prep} min"
    if cook is not None:
        out["cook_time"] = f"{cook} min"
    if total is not None:
        out["total_time"] = f"{total} min"
    return out


def build_prompt(wish: str, stock: list[dict], recipes: list[dict]) -> str:
    have_lines = []
    for s in stock:
        d = s.get("d")
        if isinstance(d, (int, float)):
            if d < 0:
                dn = f", ПРОСРОЧЕН {-int(d)} дн"
            elif d == 0:
                dn = ", истекает сегодня"
            elif d <= 3:
                dn = f", истекает через {int(d)} дн"
            else:
                dn = ""
        else:
            dn = ""
        amt = f" — {s.get('a')} {s.get('u')}".rstrip() if s.get("a") is not None else ""
        have_lines.append(f"- {s['name']}{amt}{dn}")
    expiring = [s["name"] for s in stock if isinstance(s.get("d"), (int, float)) and s["d"] <= 3]
    rescue = norm(wish) in {norm(w) for w in RESCUE_WISHES}
    titles = [str(r.get("t")) for r in recipes][:60]
    schema = ('{"title": str, "course": str, "tags": [str], "difficulty": str, '
              '"prep_time": "N min", "cook_time": "N min", "total_time": "N min", "servings": int, '
              '"ingredients": [["Название", "количество", "единица"], ...], "steps": [str, ...], '
              '"notes": str, "source": "generated"}')
    return (
        "Ты повар-помощник в домашней кухне. Придумай ОДИН простой домашний рецепт на русском языке "
        f"из продуктов, которые есть дома. Готовка не дольше {MINUTES_MAX} минут, 2-4 порции.\n"
        "Правила:\n"
        "- используй в первую очередь продукты из списка запаса; можно добавить не более двух продуктов, которых нет в списке;\n"
        "- названия ингредиентов пиши так, как они названы в запасе;\n"
        "- количество — числом-строкой (\"300\"), единица — из списка: г, мл, шт, ч. л., ст. л., щепотка, пучок, зубчик, ломтик, стакан, банка, упаковка, горсть; для \"по вкусу\" — количество \"\", единица \"по вкусу\";\n"
        "- шаги — короткие и конкретные, от 3 до 8, с временем и температурой, где нужно;\n"
        "- не повторяй и не перефразируй блюда из списка готовых рецептов;\n"
        "- ответь ТОЛЬКО валидным JSON по схеме, без пояснений и без markdown:\n"
        f"{schema}\n\n"
        f"Пожелание: {'спаси истекающее или просроченное: придумай заготовку или блюдо, где оно полностью перерабатывается' if rescue else (wish or 'любое')}\n"
        f"Техника на кухне: {EQUIPMENT}\n"
        f"Скоро истекает или уже просрочено: {', '.join(expiring) if expiring else 'нет'}\n"
        "Как спасать истекающее: скисшее или истекающее молоко: домашний творог (нагреть до 80-90 °C, добавить лимонный сок или уксус) или сыр; "
        "мягкие овощи и зелень: суп, рагу, запеканка; чёрствый хлеб: гренки, сухари, французские тосты; "
        "спелые фрукты: компот, пюре, выпечка. Для мяса, рыбы и готовых салатов с просрочкой больше 1 дня не придумывай блюдо, "
        "а напиши в notes, что продукт лучше выбросить.\n"
        "В запасе сейчас:\n" + "\n".join(have_lines[:80]) + "\n\n"
        "Уже есть в библиотеке (не повторяй): " + "; ".join(titles) + "\n"
    )


def llm_json(prompt: str) -> str:
    key = secrets_lookup("deepseek_api_key")
    if not key:
        raise RuntimeError("no deepseek_api_key in secrets")
    body = {
        "model": DEEPSEEK_MODEL,
        "temperature": 0.6,
        "max_tokens": 4096,
        "response_format": {"type": "json_object"},
        "messages": [{"role": "user", "content": prompt}],
    }
    req = urllib.request.Request(
        DEEPSEEK_URL, data=json.dumps(body).encode("utf-8"),
        headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=45) as r:
        d = json.loads(r.read().decode("utf-8"))
    return str(((d.get("choices") or [{}])[0].get("message") or {}).get("content") or "")


def extract_json(text: str) -> dict:
    s = text.strip()
    if s.startswith("```"):
        s = re.sub(r"^```[a-z]*\s*", "", s)
        s = re.sub(r"\s*```$", "", s)
    start, end = s.find("{"), s.rfind("}")
    if start >= 0 and end > start:
        s = s[start:end + 1]
    return json.loads(s)


def title_similar(title: str, recipes: list[dict]) -> str | None:
    nt = tokens(title)
    if not nt:
        return "empty title"
    for r in recipes:
        rt = tokens(str(r.get("t", "")))
        if not rt:
            continue
        common = sum(1 for w in nt if any(stem(w) == stem(x) for x in rt))
        if common / max(1, min(len(nt), len(rt))) >= 0.7:
            return str(r.get("t"))
    return None


def validate_generated(data: dict, recipes: list[dict]) -> tuple[dict | None, str]:
    if not isinstance(data, dict):
        return None, "not an object"
    title = str(data.get("title") or "").strip()
    if len(title) < 3:
        return None, "empty title"
    dup = title_similar(title, recipes)
    if dup:
        return None, f"title similar to existing: {dup}"
    steps = [str(x).strip() for x in (data.get("steps") or []) if str(x).strip()]
    if len(steps) < 3:
        return None, "fewer than 3 steps"
    ings_raw = data.get("ingredients") or []
    ings = []
    for row in ings_raw if isinstance(ings_raw, list) else []:
        if isinstance(row, dict):
            nm = str(row.get("name") or "").strip()
            amt = fix_amount(row.get("amount"))
            unit = fix_unit(row.get("unit"))
        elif isinstance(row, (list, tuple)) and len(row) >= 1:
            nm = str(row[0] or "").strip()
            amt = fix_amount(row[1] if len(row) > 1 else "")
            unit = fix_unit(row[2] if len(row) > 2 else "")
        else:
            continue
        if not nm:
            continue
        if unit == "по вкусу":
            amt = ""
        ings.append([nm, amt, unit])
    if len(ings) < 2:
        return None, "fewer than 2 ingredients"
    tm = parse_times(data)
    if "total_time" not in tm:
        tm["total_time"] = f"{MINUTES_MAX} min"
    tags = [str(x).strip().lstrip("#") for x in (data.get("tags") or []) if str(x).strip()][:6]
    if "recipe" not in tags:
        tags.append("recipe")
    if "ai" not in tags:
        tags.append("ai")
    out = {
        "title": title[:80],
        "course": str(data.get("course") or "Main dishes").strip()[:40],
        "tags": tags,
        "difficulty": str(data.get("difficulty") or "⭐").strip()[:20],
        **tm,
        "servings": int(data.get("servings") or 2) if str(data.get("servings") or "2").isdigit() else 2,
        "ingredients": ings,
        "steps": steps[:10],
        "notes": str(data.get("notes") or "").strip()[:600],
        "source": str(data.get("source") or "generated").strip()[:200],
    }
    return out, ""


def generate(wish: str, stock: list[dict], recipes: list[dict]) -> tuple[dict | None, str]:
    prompt = build_prompt(wish, stock, recipes)
    err = ""
    for attempt in range(2):
        try:
            raw = llm_json(prompt if attempt == 0 else prompt + f"\nПрошлый ответ отклонён: {err}. Верни корректный JSON.")
            data = extract_json(raw)
            rec, err = validate_generated(data, recipes)
            if rec:
                return rec, ""
        except Exception as e:  # noqa: BLE001 - network / json errors both mean "try once more"
            err = f"{type(e).__name__}: {e}"
    return None, err


def save_idea(payload: dict) -> None:
    tmp = IDEA_OUT.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, IDEA_OUT)


def load_inbox() -> list:
    rows = load_json(INBOX_OUT, [])
    return [r for r in rows if isinstance(r, dict) and r.get("id")] if isinstance(rows, list) else []


def save_inbox(rows: list) -> None:
    tmp = INBOX_OUT.with_suffix(".tmp")
    tmp.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, INBOX_OUT)


def new_id() -> str:
    return time.strftime("%Y%m%d-%H%M%S") + "-" + str(random.randint(10, 99))


def admin_enqueue(b64: str) -> int:
    """Queue a recipe edit/delete request from the cook page (base64 JSON payload).

    The laptop timer (recipe_commit.py) drains /config/www/kitchen/recipe_admin.json: it rewrites or
    moves the vault note and re-syncs recipes.json.
    """
    import base64
    try:
        raw = base64.b64decode(str(b64 or "").strip().encode(), validate=False).decode("utf-8")
        req = json.loads(raw)
    except Exception as exc:  # noqa: BLE001
        print("bad admin payload: " + str(exc)[:120])
        return 1
    op = str(req.get("op") or "")
    if op not in ("edit", "delete"):
        print("unknown admin op")
        return 1
    rows = load_json(ADMIN_OUT, [])
    if not isinstance(rows, list):
        rows = []
    rows.append({
        "id": new_id(), "ts": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime()),
        "status": "queued", "op": op,
        "key": str(req.get("key") or ""), "fields": req.get("fields") or {},
    })
    tmp = ADMIN_OUT.with_suffix(".tmp")
    tmp.write_text(json.dumps(rows[-60:], ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, ADMIN_OUT)
    print("queued " + op + " " + str(req.get("key") or ""))
    return 0


def idea_line(idea: dict) -> str:
    if idea.get("origin") == "library":
        miss = idea.get("missing") or []
        tail = ("всё есть" if not miss else "не хватает: " + ", ".join(miss[:3]))
        return f"Нашла в библиотеке: {idea['title']}, {idea.get('minutes','')}, {tail}. Сохранить рецепт?"
    miss = idea.get("missing") or []
    have_n = len(idea.get("have") or [])
    tail = "всё есть" if not miss else f"докупить: {', '.join(miss[:3])}"
    return f"Придумала: {idea['title']}, {idea.get('minutes','')}, {tail}. Сохранить рецепт?"


def cmd_new(wish: str) -> int:
    stock = load_stock()
    recipes = load_recipes()
    if not stock:
        print("В запасе пусто — не из чего выбирать.")
        return 1
    history = load_history()
    best = pick_from_library(wish, stock, exclude=history[-12:]) if not os.environ.get("KITCHEN_FORCE_GEN") else None
    if best:
        rec = best["rec"]
        idea = {
            "id": new_id(), "status": "pending", "ts": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime()),
            "origin": "library", "title": rec.get("t"), "key": rec.get("k"),
            "minutes": (rec.get("tm") or {}).get("total", ""),
            "why": ("спасает истекающее: " + ", ".join(best["expiring"])) if best["expiring"] else "есть всё из запаса",
            "have": [h["name"] for h in best["have"]],
            "missing": best["missing"][:6],
            "coverage": best["coverage"],
            "steps": (rec.get("st") or [])[:8],
            "candidate": {"t": rec.get("t"), "k": rec.get("k"), "i": rec.get("i"), "st": rec.get("st"),
                          "tm": rec.get("tm"), "servings": rec.get("s")},
        }
        save_idea(idea)
        titles = load_history()
        if rec.get("t"):
            titles.append(str(rec.get("t")))
            save_history(titles)
        print(idea_line(idea)[:230])
        return 0
    if os.environ.get("KITCHEN_NO_LLM"):
        print("В библиотеке нет подходящего рецепта под запас.")
        return 1
    rec, err = generate(wish, stock, recipes)
    if not rec:
        print(f"Не получилось придумать рецепт: {err[:120]}")
        return 1
    items, have, missing = [], [], []
    for nm, amt, unit in rec["ingredients"]:
        hit = stock_has(nm, stock)
        items.append({"name": nm, "amount": amt, "unit": unit, "have": bool(hit)})
        if hit:
            if hit != "базовое":
                have.append(hit)
        else:
            missing.append(nm)
    exp_names = [s["name"] for s in stock if isinstance(s.get("d"), (int, float)) and s["d"] <= 3]
    exp_hits = [e for e in exp_names if any(name_match(e, h) for h in have)]
    exp_hits += [m for m in missing if any(name_match(m, e) for e in exp_names) and m not in exp_hits]
    idea = {
        "id": new_id(), "status": "pending", "ts": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime()),
        "origin": "generated", "title": rec["title"], "minutes": rec["total_time"],
        "why": "спасает истекающее: " + ", ".join(exp_hits) if exp_hits else "собрано из того, что есть в запасе",
        "have": have, "missing": missing[:6], "items": items, "steps": rec["steps"],
        "candidate": rec,
    }
    save_idea(idea)
    titles = load_history()
    titles.append(rec["title"])
    save_history(titles)
    print(idea_line(idea)[:230])
    return 0


def cmd_search(wish: str) -> int:
    stock = load_stock()
    best = pick_from_library(wish, stock)
    if not best:
        print("В библиотеке нет рецепта с покрытием 80 % и больше.")
        return 1
    rec = best["rec"]
    tail = "всё есть" if not best["missing"] else "не хватает: " + ", ".join(best["missing"][:3])
    print(f"{rec['t']} · {best['coverage']*100:.0f}% · {tail}")
    return 0


def cmd_mark(status: str, idea_id: str) -> int:
    idea = load_json(IDEA_OUT, None)
    if not isinstance(idea, dict) or not idea.get("id"):
        print("Нет идеи рецепта.")
        return 1
    if status == "done":
        target = idea_id or str(idea.get("id"))
        if str(idea.get("id")) == target:
            idea["status"] = "done"
            idea["done_ts"] = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime())
            save_idea(idea)
        inbox = load_inbox()
        left = [x for x in inbox if str(x.get("id")) != str(target)]
        if len(left) != len(inbox):
            save_inbox(left)
        return 0
    if idea_id and str(idea.get("id")) != idea_id:
        print("Идея уже другая.")
        return 1
    if status == "approved":
        if idea.get("status") == "approved":
            print(f"Рецепт уже сохраняется: {idea.get('title')}")
            return 0
        if idea.get("status") != "pending":
            print("Нет новой идеи рецепта.")
            return 1
        idea["status"] = "approved"
        idea["approved_ts"] = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime())
        save_idea(idea)
        # outbox: a new idea may overwrite recipe_idea.json before the laptop commits this one
        inbox = [x for x in load_inbox() if str(x.get("id")) != str(idea.get("id"))]
        inbox.append(idea)
        save_inbox(inbox)
        titles = load_history()
        if idea.get("title") not in titles:
            titles.append(idea.get("title"))
            save_history(titles)
        print(f"Сохраняю рецепт: {idea.get('title')}")
        return 0
    if status == "done":
        target = idea_id or str(idea.get("id"))
        if str(idea.get("id")) == target:
            idea["status"] = "done"
            idea["done_ts"] = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime())
            save_idea(idea)
        inbox = load_inbox()
        left = [x for x in inbox if str(x.get("id")) != str(target)]
        if len(left) != len(inbox):
            save_inbox(left)
        print(f"Готово: {idea.get('title') if str(idea.get('id')) == target else target}")
        return 0
    idea["status"] = "rejected"
    idea["rejected_ts"] = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime())
    save_idea(idea)
    print("Ок, не сохраняю.")
    return 0


def cmd_status() -> int:
    idea = load_json(IDEA_OUT, None)
    if not isinstance(idea, dict) or not idea.get("id"):
        print("Идеи нет.")
        return 0
    print(f"[{idea.get('status')}] {idea.get('title')} · {idea.get('origin')} · {idea.get('minutes','')}")
    return 0


def main() -> int:
    args = sys.argv[1:]
    cmd = (args[0] if args else "status").lower()
    rest = args[1:]
    wish = " ".join(rest).strip()
    if cmd == "admin":
        return admin_enqueue(rest[0] if rest else "")
    if cmd == "new":
        return cmd_new(wish)
    if cmd == "search":
        return cmd_search(wish)
    if cmd == "approve":
        return cmd_mark("approved", rest[0] if rest else "")
    if cmd == "reject":
        return cmd_mark("rejected", rest[0] if rest else "")
    if cmd == "done":
        return cmd_mark("done", rest[0] if rest else "")
    if cmd == "status":
        return cmd_status()
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())

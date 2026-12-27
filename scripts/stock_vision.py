#!/usr/bin/env python3
"""Recognise a grocery product from a photo (base64 JPEG) via OpenClaw vision (OpenRouter fallback).

Called by HA shell_command with the base64 string as argv[1].
Writes /config/www/kitchen/vision.json with name, brand, qty, unit, expiry, group, shelf-life, location, …
"""
import sys, json, time, re, pathlib, urllib.request, urllib.error

OUT = pathlib.Path("/config/www/kitchen/vision.json")
PRODUCTS = pathlib.Path("/config/www/kitchen/products.json")
SECRETS = pathlib.Path("/config/secrets.yaml")
OR_BASE = "https://openrouter.ai/api/v1/chat/completions"
OR_MODEL = "qwen/qwen3-vl-30b-a3b-instruct"
OC_MODEL = "openclaw/eyes"
OC_TIMEOUT = 12
OR_TIMEOUT = 20

ALLOWED_LOCATIONS = [
    "Холодильник", "Морозилка", "Шкаф 2 \u2014 завтраки, чай, кофе", "Шкаф 3 \u2014 консервы, масла",
    "Стеллаж 1", "Стеллаж 2", "Стеллаж 3", "Стеллаж 4 \u2014 банки и химия", "Пол \u2014 кладовка", "Прочее",
    "Над холодильником", "Верхний шкаф · левый",
]

_JSON_NOISE = frozenset({"exec", "null", "none", "error", "tool", "function", "json"})
_TOOL_WORDS = re.compile(
    r"image_generate|not available|tool_call|function_call|<\|tool\|>", re.I)
_TOOL_CALL = re.compile(r'\{\s*"name"\s*:\s*"exec"\s*,\s*"arguments"', re.I)


def valid_name(data, raw=""):
    """True when the model returned a real product name, not tool-talk or JSON noise."""
    raw = str(raw or "")
    if _TOOL_CALL.search(raw) or _TOOL_WORDS.search(raw):
        return False
    if isinstance(data, dict) and data.get("confident") in (False, "false", "False", "no", "0"):
        return False
    name = str((data or {}).get("name") or "").strip() if isinstance(data, dict) else ""
    if not name or name.lower() in _JSON_NOISE:
        return False
    if _TOOL_WORDS.search(name):
        return False
    if _TOOL_CALL.search(name):
        return False
    return True


def norm_date(v):
    """Normalise an OCR'd best-before date to YYYY-MM-DD; ignore nonsense."""
    import datetime, calendar
    if not v:
        return None
    t = str(v).strip().lower()
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", t)
    y = mo = d = None
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    else:
        m = re.search(r"(\d{1,2})[./\-](\d{1,2})[./\-](\d{4})", t)
        if m:
            d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        else:
            m = re.search(r"(\d{1,2})[./\-](\d{4})", t)
            if m:
                mo, y = int(m.group(1)), int(m.group(2))
                d = calendar.monthrange(y, mo)[1] if 1 <= mo <= 12 else None
    if not (y and mo and d):
        return None
    try:
        dt = datetime.date(y, mo, d)
    except Exception:
        return None
    today = datetime.date.today()
    if dt < today - datetime.timedelta(days=60) or dt > today + datetime.timedelta(days=365 * 5):
        return None
    return dt.isoformat()


def write_result(ok, **kw):
    res = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "ok": ok, **kw}
    try:
        OUT.write_text(json.dumps(res, ensure_ascii=False))
    except Exception:
        pass
    print(json.dumps(res, ensure_ascii=False)[:400])
    return 0 if ok else 1


def secrets_lookup(key):
    try:
        t = SECRETS.read_text(errors="ignore")
    except OSError:
        return None
    m = re.search(rf"^\s*{re.escape(key)}:\s*(\S+)\s*$", t, re.M)
    return m.group(1).strip().strip("'\"") if m else None


def load_product_names():
    try:
        return [p["name"] for p in json.loads(PRODUCTS.read_text())]
    except Exception:
        return []


def load_grocy_groups():
    try:
        prods = json.loads(PRODUCTS.read_text())
        return sorted({str(p.get("g") or "").strip() for p in prods if (p.get("g") or "").strip()})
    except Exception:
        return []


ANIMAL_WORDS = {
    "beef": ("hovězí", "hovezi", "beef", "говяд", "buey", "boeuf", "wołowina", "wolowina"),
    "chicken": ("kuřecí", "kureci", "chicken", "кур", "poulet", "huhn", "pollo"),
    "pork": ("vepřové", "veprove", "pork", "свин", "porc", "schwein", "cerdo"),
    "lamb": ("jehněčí", "jehneci", "lamb", "баран", "ягнен", "mouton", "agneau"),
    "turkey": ("krůtí", "kruti", "turkey", "индей", "индюш", "dinde", "puten"),
    "fish": ("rybí", "rybi", "fish", "рыб", "лосос", "тунец", "треск", "sardink", "sardine", "tuna", "salmon"),
}
ANIMAL_RU = {"beef": "Говяжьи", "chicken": "Куриные", "pork": "Свиные", "lamb": "Бараньи",
             "turkey": "Индейка", "fish": "Рыбные"}
ANIMAL_NAME_ROOTS = {"beef": ("говяд", "говяж"), "chicken": ("кури", "кур"), "pork": ("свин",),
                     "lamb": ("баран", "ягнен"), "turkey": ("индей", "индюш"),
                     "fish": ("рыб", "лосос", "тунец", "треск", "сардин", "сельд")}


def animals_in(text: str) -> set:
    low = str(text or "").lower()
    out = set()
    for animal, words in ANIMAL_WORDS.items():
        for w in words:
            if w in low:
                out.add(animal)
                break
    return out


def fix_animal_name(name: str, label_text: str) -> str:
    """Label text wins over the model's guess: «Куриные ножки» on a HOVĚZÍ pack becomes «Говяжьи ножки»."""
    label_animals = animals_in(label_text)
    if not label_animals or not name:
        return name
    name_low = name.lower()
    name_animals = set()
    for animal, roots in ANIMAL_NAME_ROOTS.items():
        if any(r in name_low for r in roots):
            name_animals.add(animal)
    if name_animals & label_animals:
        return name
    animal = sorted(label_animals)[0]
    words = name.split()
    if words:
        first_low = words[0].lower()
        if any(r in first_low for roots in ANIMAL_NAME_ROOTS.values() for r in roots):
            words[0] = ANIMAL_RU[animal]
            return " ".join(words)
    return ANIMAL_RU[animal] + " " + name


def build_prompt(names, groups):
    listed = ", ".join(names[:120])
    grps = ", ".join(groups[:80])
    locs = "; ".join(ALLOWED_LOCATIONS)
    return (
        "You are reading a photo of a grocery package at a kitchen scanner.\n"
        "STEP 1: read the text printed on the package (any language: Czech, Russian, English, German, French…). "
        "Return the raw visible product lines in the \"label\" field exactly as printed, plus the brand.\n"
        "STEP 2: the \"name\" must be a short RUSSIAN name translated from the LABEL TEXT, never guessed from "
        "the picture and never taken from what similar packages usually are. Examples: HOVĚZÍ / BEEF / WOŁOWINA "
        "-> Говядина (adj Говяжьи), KUŘECÍ -> Куриные, VEPŘOVÉ -> Свиные, JEHNĚČÍ -> Бараньи, KRŮTÍ -> Индейка, "
        "RYBÍ / TUNA / LOSOS -> Рыбные. Mixing animals is a critical error.\n"
        "Use an exact name from the user's known products list ONLY when the label text clearly names that same "
        "product: " + listed + ".\n"
        "If the label text is NOT readable (blurry, cut off, no text in frame), set \"name\": \"\" and "
        "\"confident\": false instead of guessing.\n"
        "Grocery groups (pick exactly one name or empty): " + grps + ".\n"
        "Allowed storage spot names: " + locs + ".\n"
        "If the pack shows a nutrition table (per 100 g / 100 ml), read kcal and protein/fat/carbs from it; "
        "otherwise use null for those keys.\n"
        "Reply with STRICT JSON only (no markdown) with keys: "
        '{"label": "<raw text read from the package, one string>", "confident": true, '
        '"name": "<short Russian product name translated from the label text>", '
        '"alt": ["optional alternatives"], '
        '"brand": "<brand text from the pack or empty>", '
        '"qty": <number|null>, '
        '"unit": "г"|"мл"|"шт"|null, '
        '"expires": "YYYY-MM-DD"|null (from the printed date if clearly visible), '
        '"group": "<one of the user\'s grocery groups>", '
        '"days": <typical shelf life in days as a number|null>, '
        '"location": "<best storage spot from the allowed list or empty>", '
        '"kcal": <kcal per 100 g number|null from the label>, '
        '"protein": <grams protein per 100 g|null>, '
        '"fat": <grams fat per 100 g|null>, '
        '"carbs": <grams carbs per 100 g|null>}'
    )


def parse_json_content(content):
    content = str(content or "").strip()
    if isinstance(content, list):
        content = "".join(x.get("text", "") for x in content if isinstance(x, dict))
    content = re.sub(r"^```(?:json)?\s*|```\s*$", "", content, flags=re.M).strip()
    m = re.search(r"\{.*\}", content, re.S)
    if not m:
        return {}
    return json.loads(m.group(0))


def normalise_fields(data, known_groups):
    name_out = str(data.get("name") or "").strip()
    alt_out = data.get("alt") or []
    if not isinstance(alt_out, list):
        alt_out = []
    brand = str(data.get("brand") or "").strip()[:60]
    try:
        qty = float(data.get("qty")) if data.get("qty") not in (None, "", "null") else None
    except Exception:
        qty = None
    if qty is not None and qty <= 0:
        qty = None
    unit = str(data.get("unit") or "").strip().lower()
    if unit not in ("\u0433", "\u043c\u043b", "\u0448\u0442"):
        unit = None
    expires = norm_date(data.get("expires"))
    grp = str(data.get("group") or "").strip()
    if grp and grp not in known_groups:
        grp = ""
    try:
        days = int(float(data.get("days"))) if data.get("days") not in (None, "", "null") else None
    except Exception:
        days = None
    if days is not None and not (1 <= days <= 3650):
        days = None
    loc = str(data.get("location") or "").strip()
    if loc not in ALLOWED_LOCATIONS:
        loc = ""
    return name_out, alt_out, brand, qty, unit, expires, grp, days, loc


def norm_nutrition(data):
    """kcal 0..900, macros 0..100 g per 100 g; only keys present on the label."""
    if not isinstance(data, dict):
        return None

    def kcal(v):
        if v in (None, "", "null"):
            return None
        try:
            f = float(v)
        except (TypeError, ValueError):
            return None
        if not (0 <= f <= 900):
            return None
        return round(f, 1)

    def macro(v):
        if v in (None, "", "null"):
            return None
        try:
            f = float(v)
        except (TypeError, ValueError):
            return None
        if not (0 <= f <= 100):
            return None
        return round(f, 1)

    nut = {}
    k = kcal(data.get("kcal"))
    p = macro(data.get("protein"))
    f = macro(data.get("fat"))
    c = macro(data.get("carbs"))
    if k is not None:
        nut["kcal"] = k
    if p is not None:
        nut["p"] = p
    if f is not None:
        nut["f"] = f
    if c is not None:
        nut["c"] = c
    return nut or None


def chat_completion(url, token, body, timeout, extra_headers=None):
    headers = {"Authorization": "Bearer " + token, "Content-Type": "application/json"}
    if extra_headers:
        headers.update(extra_headers)
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        d = json.loads(r.read().decode())
    content = (((d.get("choices") or [{}])[0].get("message") or {}).get("content") or "")
    return content


def fields_from_content(content, groups):
    data = parse_json_content(content)
    fields = list(normalise_fields(data, groups))
    label_text = str(data.get("label") or "") + " " + str(data.get("alt") or "")
    if not label_text.strip():
        label_text = str(content or "")[:600]
    if fields and fields[0]:
        fields[0] = fix_animal_name(fields[0], label_text)
    return tuple(fields), data


def success_payload(fields, content, t0, via, data=None):
    name_out, alt_out, brand, qty, unit, expires, grp, days, loc = fields
    out = dict(
        ok=True,
        name=name_out,
        alt=alt_out,
        brand=brand,
        qty=qty,
        unit=unit,
        expires=expires,
        group=grp,
        days=days,
        location=loc,
        **{"via": via},
        ms=round((time.time() - t0) * 1000),
        raw=content[:300],
    )
    nutrition = norm_nutrition(data or {})
    if nutrition:
        out["nutrition"] = nutrition
    return out


def main():
    if len(sys.argv) < 2 or not sys.argv[1].strip():
        return write_result(False, error="no image")
    b64 = sys.argv[1].strip()
    names = load_product_names()
    groups = load_grocy_groups()
    prompt = build_prompt(names, groups)
    body = {
        "model": OC_MODEL,
        "temperature": 0,
        "max_tokens": 400,
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + b64}},
                ],
            }
        ],
    }
    t0 = time.time()

    # OpenRouter goes first: direct vision call, usually 2-5 s. The OpenClaw "eyes" agent runs a full
    # agent turn (bootstrap + tools) and takes 13-40+ s, so it is only a fallback with a short budget.
    or_err = ""
    or_content = ""
    key = secrets_lookup("openrouter_vision_key")
    if key:
        try:
            body_or = dict(body)
            body_or["model"] = OR_MODEL
            body_or["max_tokens"] = 300
            or_content = chat_completion(
                OR_BASE, key, body_or, OR_TIMEOUT, {"X-Title": "ha-green-kitchen"}
            )
            fields, data = fields_from_content(or_content, groups)
            if valid_name(data, or_content) and fields[0]:
                return write_result(**success_payload(fields, or_content, t0, "openrouter", data))
            or_err = "openrouter: invalid or empty name from model"
        except urllib.error.HTTPError as e:
            or_err = f"openrouter: HTTP {e.code}: {e.read().decode()[:200]}"
        except json.JSONDecodeError as e:
            or_err = f"openrouter: JSON parse: {e}"
        except Exception as e:
            or_err = f"openrouter: {type(e).__name__}: {e}"
    else:
        or_err = "openrouter: no openrouter key in secrets"

    oc_err = ""
    oc_content = ""
    oc_url = secrets_lookup("openclaw_vision_url")
    oc_token = secrets_lookup("openclaw_vision_token")
    if oc_url and oc_token:
        try:
            oc_content = chat_completion(oc_url, oc_token, body, OC_TIMEOUT)
            try:
                fields, data = fields_from_content(oc_content, groups)
                if valid_name(data, oc_content) and fields[0]:
                    return write_result(**success_payload(fields, oc_content, t0, "openclaw", data))
                oc_err = "openclaw: invalid or empty name from model"
            except json.JSONDecodeError as e:
                oc_err = f"openclaw: JSON parse: {e}"
        except Exception as e:
            oc_err = f"openclaw: {type(e).__name__}: {e}"
    else:
        oc_err = "openclaw: missing openclaw_vision_url or openclaw_vision_token"

    return write_result(
        False,
        error="; ".join(x for x in (oc_err, or_err) if x),
        ms=round((time.time() - t0) * 1000),
        raw=(or_content or oc_content or "")[:300],
    )


if __name__ == "__main__":
    sys.exit(main())
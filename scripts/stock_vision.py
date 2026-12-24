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
OC_TIMEOUT = 45

ALLOWED_LOCATIONS = [
    "Холодильник", "Морозилка", "Шкаф 2 \u2014 завтраки, чай, кофе", "Шкаф 3 \u2014 консервы, масла",
    "Стеллаж 1", "Стеллаж 2", "Стеллаж 3", "Стеллаж 4 \u2014 банки и химия", "Пол \u2014 кладовка", "Прочее",
    "Над холодильником", "Верхний шкаф · левый",
]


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


def build_prompt(names, groups):
    listed = ", ".join(names[:120])
    grps = ", ".join(groups[:80])
    locs = "; ".join(ALLOWED_LOCATIONS)
    return (
        "You are reading a photo of a grocery package at a kitchen scanner. "
        "Prefer an exact name from this list of the user's known products: " + listed + ". "
        "Grocery groups (pick exactly one name or empty): " + grps + ". "
        "Allowed storage spot names: " + locs + ". "
        "Reply with STRICT JSON only (no markdown) with keys: "
        '{"name": "<short Russian product name, prefer an exact name from the user\'s known products list if it fits>", '
        '"alt": ["optional alternatives"], '
        '"brand": "<brand text from the pack or empty>", '
        '"qty": <number|null>, '
        '"unit": "г"|"мл"|"шт"|null, '
        '"expires": "YYYY-MM-DD"|null (from the printed date if clearly visible), '
        '"group": "<one of the user\'s grocery groups>", '
        '"days": <typical shelf life in days as a number|null>, '
        '"location": "<best storage spot from the allowed list or empty>"}'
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


def chat_completion(url, token, body, timeout, extra_headers=None):
    headers = {"Authorization": "Bearer " + token, "Content-Type": "application/json"}
    if extra_headers:
        headers.update(extra_headers)
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        d = json.loads(r.read().decode())
    content = (((d.get("choices") or [{}])[0].get("message") or {}).get("content") or "")
    return content


def main():
    if len(sys.argv) < 2 or not sys.argv[1].strip():
        return write_result(False, error="no image")
    b64 = sys.argv[1].strip()
    names = load_product_names()
    groups = load_grocy_groups()
    prompt = build_prompt(names, groups)
    body = {"model": OC_MODEL, "temperature": 0, "max_tokens": 400,
            "messages": [{"role": "user", "content": [
                {"type": "text", "text": prompt},
                {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + b64}}]}]}
    t0 = time.time()
    content = ""
    err_note = ""
    oc_url = secrets_lookup("openclaw_vision_url")
    oc_token = secrets_lookup("openclaw_vision_token")
    if oc_url and oc_token:
        try:
            content = chat_completion(oc_url, oc_token, body, OC_TIMEOUT)
        except Exception as e:
            err_note = f"openclaw: {type(e).__name__}: {e}"
    else:
        err_note = "openclaw: missing openclaw_vision_url or openclaw_vision_token"
    if not content:
        key = secrets_lookup("openrouter_vision_key")
        if not key:
            return write_result(False, error=err_note or "no openrouter key in secrets")
        try:
            body_or = dict(body)
            body_or["model"] = OR_MODEL
            body_or["max_tokens"] = 300
            content = chat_completion(
                OR_BASE, key, body_or, 60, {"X-Title": "ha-green-kitchen"})
        except urllib.error.HTTPError as e:
            return write_result(False, error=f"HTTP {e.code}: {e.read().decode()[:200]}")
        except Exception as e:
            return write_result(False, error=f"{type(e).__name__}: {e}" + (f" ({err_note})" if err_note else ""))
    try:
        data = parse_json_content(content)
        name_out, alt_out, brand, qty, unit, expires, grp, days, loc = normalise_fields(data, groups)
        if not name_out:
            return write_result(False, error="empty name from model", ms=round((time.time() - t0) * 1000),
                                raw=content[:300])
        return write_result(True, name=name_out, alt=alt_out, brand=brand, qty=qty, unit=unit,
                            expires=expires, group=grp, days=days, location=loc,
                            ms=round((time.time() - t0) * 1000), raw=content[:300])
    except json.JSONDecodeError as e:
        return write_result(False, error=f"JSON parse: {e}", ms=round((time.time() - t0) * 1000),
                            raw=content[:300])
    except Exception as e:
        return write_result(False, error=f"{type(e).__name__}: {e}", ms=round((time.time() - t0) * 1000),
                            raw=content[:300] if content else "")


if __name__ == "__main__":
    sys.exit(main())
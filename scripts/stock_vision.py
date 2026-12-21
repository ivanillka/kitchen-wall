#!/usr/bin/env python3
"""Recognise a grocery product from a photo (base64 JPEG) via OpenRouter vision.

Called by HA shell_command with the base64 string as argv[1].
Writes /config/www/kitchen/vision.json: {"ts","ok","name","alt","ms"} (or error).
"""
import sys, json, time, re, pathlib, urllib.request, urllib.error

OUT = pathlib.Path("/config/www/kitchen/vision.json")
PRODUCTS = pathlib.Path("/config/www/kitchen/products.json")
SECRETS = pathlib.Path("/config/secrets.yaml")
BASE = "https://openrouter.ai/api/v1/chat/completions"
MODEL = "qwen/qwen3-vl-30b-a3b-instruct"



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


def get_key():
    t = SECRETS.read_text(errors="ignore")
    m = re.search(r"^\s*openrouter_vision_key:\s*(\S+)\s*$", t, re.M)
    return m.group(1).strip().strip("'\"") if m else None


def main():
    if len(sys.argv) < 2 or not sys.argv[1].strip():
        return write_result(False, error="no image")
    b64 = sys.argv[1].strip()
    key = get_key()
    if not key:
        return write_result(False, error="no openrouter key in secrets")
    try:
        names = [p["name"] for p in json.loads(PRODUCTS.read_text())]
    except Exception:
        names = []
    listed = ", ".join(names[:120])
    prompt = ("You are reading a photo of a grocery package at a kitchen scanner. "
              "Prefer an exact name from this list of the user's known products: " + listed + ". "
              "Reply with ONLY JSON (no markdown) with keys: "
              "\"name\": \"<exact name from the list if it fits, else a short Russian product name>\", "
              "\"alt\": [\"<up to 3 other names from the list, best first>\"], "
              "\"brand\": \"<brand if visible>\", "
              "\"qty\": <net weight/volume as a number if printed (e.g. 500), else null>, "
              "\"unit\": \"<\u0433\" or \"\u043c\u043b\" or \"\u0448\u0442\">, "
              "\"expires\": \"<best-before or expiry date printed on the package as YYYY-MM-DD; "
              "if only month/year is printed use the last day of that month; null if no date is visible>\"}")
    body = {"model": MODEL, "temperature": 0, "max_tokens": 300,
            "messages": [{"role": "user", "content": [
                {"type": "text", "text": prompt},
                {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + b64}}]}]}
    t0 = time.time()
    try:
        req = urllib.request.Request(BASE, data=json.dumps(body).encode(),
            headers={"Authorization": "Bearer " + key, "Content-Type": "application/json",
                     "X-Title": "ha-green-kitchen"})
        with urllib.request.urlopen(req, timeout=60) as r:
            d = json.loads(r.read().decode())
        content = (((d.get("choices") or [{}])[0].get("message") or {}).get("content") or "")
        if isinstance(content, list):
            content = "".join(x.get("text", "") for x in content if isinstance(x, dict))
        content = content.strip()
        content = re.sub(r"^```(?:json)?|```$", "", content, flags=re.M).strip()
        m = re.search(r"\{.*\}", content, re.S)
        data = json.loads(m.group(0)) if m else {}
        name_out = str(data.get("name") or "").strip()
        alt_out = data.get("alt") or []
        brand = str(data.get("brand") or "").strip()[:60]
        try:
            qty = float(data.get("qty")) if data.get("qty") not in (None, "", "null") else None
        except Exception:
            qty = None
        unit = str(data.get("unit") or "").strip().lower()
        if unit not in ("\u0433", "\u043c\u043b", "\u0448\u0442"):
            unit = None
        expires = norm_date(data.get("expires"))
        return write_result(True, name=name_out, alt=alt_out, brand=brand,
                            qty=qty, unit=unit, expires=expires,
                            ms=round((time.time()-t0)*1000), raw=content[:300])
    except urllib.error.HTTPError as e:
        return write_result(False, error=f"HTTP {e.code}: {e.read().decode()[:200]}")
    except Exception as e:
        return write_result(False, error=f"{type(e).__name__}: {e}")


if __name__ == "__main__":
    sys.exit(main())

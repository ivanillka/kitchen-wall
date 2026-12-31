#!/usr/bin/env python3
"""recipe_find.py — поиск рецепта по названию/тегу/ингредиенту.
Читает /config/www/kitchen/recipes.json, пишет /config/www/kitchen/recipe_find.json
и печатает короткий ответ для голоса (stdout)."""
import json, re, sys

PATH = "/config/www/kitchen/recipes.json"
OUT = "/config/www/kitchen/recipe_find.json"

def norm(s):
    return (s or "").lower().replace("ё", "е")

def main():
    q = " ".join(sys.argv[1:]).strip()
    if not q:
        print("Не сказано, что найти."); return
    recs = json.load(open(PATH, encoding="utf-8"))
    words = [w for w in re.split(r"\s+", norm(q)) if len(w) > 1]
    scored = []
    for i, r in enumerate(recs):
        t = norm(r.get("t", ""));
        tg = " ".join(norm(x) for x in (r.get("tg") or []))
        ing = " ".join(norm(x[0]) for x in (r.get("i") or []) if x and x[0])
        variants = r.get("variants") or []
        vnames = " ".join(norm(v.get("name", "")) + " " + norm(v.get("id", "")) for v in variants if isinstance(v, dict))
        score = 0
        vhit = ""
        for w in words:
            w2 = w
            if w2.endswith("ы") or w2.endswith("и") or w2.endswith("а") or w2.endswith("у"):
                w2 = w2[:-1]
            if w2 in t: score += 10
            elif w2 in tg: score += 4
            elif w2 in ing: score += 2
            if w2 and w2 in vnames:
                # a variation name is an explicit, specific match: it should outrank a recipe whose
                # title merely mentions the same appliance word (e.g. "в эир фраере" in another title)
                score += 15
                if not vhit:
                    for v in variants:
                        if isinstance(v, dict) and w2 in (norm(v.get("name", "")) + " " + norm(v.get("id", ""))):
                            vhit = str(v.get("name", ""))
                            break
        if score:
            scored.append((score, i, r, vhit))
    scored.sort(key=lambda x: -x[0])
    top = scored[:3]
    auto = ""
    if top and (len(top) == 1 or top[0][0] >= top[1][0] + 5) and top[0][0] >= 10:
        auto = str(top[0][1])
    out = {"q": q, "auto": auto, "matches": [{"i": i, "k": r.get("k"), "t": r.get("t"), "time": r.get("tm", {}).get("total", ""), "score": s, "variant": vhit} for s, i, r, vhit in top]}
    open(OUT, "w", encoding="utf-8").write(json.dumps(out, ensure_ascii=False))
    if not top:
        print(f"Рецепт по запросу «{q}» не нашла. Попробуй другое слово.|||")
        return
    parts = []
    for n, (s, i, r, vhit) in enumerate(top, 1):
        tm = r.get("tm", {}).get("total", "")
        parts.append(f"{n}) {r.get('t','?')}" + (f" ({tm})" if tm else "") + (f" · вариант: {vhit}" if vhit else ""))
    print(f"Нашла: " + "; ".join(parts) + "|||" + auto)

if __name__ == "__main__":
    main()

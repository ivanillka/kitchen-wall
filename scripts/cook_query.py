#!/usr/bin/env python3
"""Kitchen cook voice: find_step / amount answers from HA recipe data.

Usage: cook_query.py <op> <q_b64> <qid>
  op: find_step | amount
  q_b64: UTF-8 query, base64
  qid: opaque id echoed in cook_query.json

Writes /config/www/kitchen/cook_query.json atomically. Exit 0, no stdout.
"""
from __future__ import annotations

import base64
import json
import os
import pathlib
import re
import sys
import time

COOKING_PATH = pathlib.Path("/config/www/kitchen/cooking.json")
RECIPES_PATH = pathlib.Path("/config/www/kitchen/recipes.json")
OUT = pathlib.Path("/config/www/kitchen/cook_query.json")

RU_ENDS = (
    "иями",
    "ями",
    "ами",
    "ого",
    "его",
    "ому",
    "ему",
    "ыми",
    "ими",
    "ией",
    "иях",
    "овать",
    "евать",
    "ения",
    "ания",
    "ться",
    "ется",
    "ится",
    "ять",
    "ать",
    "ить",
    "еть",
    "ут",
    "ют",
    "ат",
    "ят",
    "ом",
    "ем",
    "ой",
    "ей",
    "ую",
    "юю",
    "ая",
    "яя",
    "ое",
    "ее",
    "ы",
    "и",
    "а",
    "я",
    "о",
    "е",
    "у",
    "ю",
    "ь",
)

_NON_WORD = re.compile(r"[^\w]+", flags=re.UNICODE)


def ru_stem(w: str) -> str:
    s = str(w or "").lower().replace("ё", "е")
    s = _NON_WORD.sub("", s)
    if len(s) <= 4:
        return s
    for e in RU_ENDS:
        if len(s) > len(e) + 1 and s.endswith(e):
            s = s[: -len(e)]
            break
    return s


def ru_tokens(s: str) -> list[str]:
    parts = _NON_WORD.split(str(s or ""))
    out: list[str] = []
    for p in parts:
        if not p:
            continue
        t = ru_stem(p)
        if len(t) >= 2:
            out.append(t)
    return out


def prefix_match_score(q_tokens: list[str], hay_tokens: list[str]) -> int:
    score = 0
    for qt in q_tokens:
        for ht in hay_tokens:
            if ht.startswith(qt) or qt.startswith(ht):
                score += 1
                break
    return score


def one_line_trim(text: str, limit: int) -> str:
    s = " ".join(str(text or "").split())
    if len(s) > limit:
        s = s[:limit].rstrip()
    return s


def decode_query(q_b64: str) -> str:
    raw = (q_b64 or "").strip()
    if not raw:
        return ""
    try:
        return base64.b64decode(raw).decode("utf-8", errors="replace").strip()
    except Exception:
        return ""


def load_recipe(key: str) -> dict | None:
    try:
        recipes = json.loads(RECIPES_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(recipes, list):
        return None
    for r in recipes:
        if isinstance(r, dict) and str(r.get("k") or "") == key:
            return r
    return None


def cooking_key() -> str | None:
    try:
        data = json.loads(COOKING_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict):
        return None
    if str(data.get("state") or "") != "cooking":
        return None
    key = str(data.get("key") or "").strip()
    return key or None


def write_result(
    *,
    qid: str,
    op: str,
    query: str,
    answer: str,
    step: int,
    ok: bool,
) -> None:
    payload = {
        "qid": qid,
        "op": op,
        "query": query,
        "answer": answer,
        "step": step,
        "ok": ok,
        "ts": int(time.time() * 1000),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, OUT)


def find_step_answer(steps: list, query: str) -> tuple[str, int]:
    q_tokens = ru_tokens(query)
    best_idx = -1
    best_score = 0
    for i, step_text in enumerate(steps):
        score = prefix_match_score(q_tokens, ru_tokens(str(step_text or "")))
        if score > best_score:
            best_score = score
            best_idx = i
    if best_idx < 0 or best_score <= 0:
        return f"Не нашёл шаг про {query}", -1
    text = one_line_trim(steps[best_idx], 10_000)
    answer = one_line_trim(f"Шаг {best_idx + 1}: {text}", 120)
    return answer, best_idx


UNIT_RU = {
    "g": "г", "kg": "кг", "ml": "мл", "l": "л", "pcs": "шт",
    "tbsp": "ст. л.", "tsp": "ч. л.", "clove": "зубч.", "pinch": "щеп.",
    "bunch": "пучок", "cup": "стакан", "slice": "ломтик", "can": "банка",
    "pack": "уп",
}


def amount_answer(rows: list, query: str) -> tuple[str, int]:
    q_tokens = ru_tokens(query)
    best_row = None
    best_score = 0
    for row in rows:
        if not row or not row[0]:
            continue
        score = prefix_match_score(q_tokens, ru_tokens(str(row[0])))
        if score > best_score:
            best_score = score
            best_row = row
    if best_row is None or best_score <= 0:
        return f"В рецепте нет {query}", -1
    name = str(best_row[0])
    qty = best_row[1] if len(best_row) > 1 else ""
    unit = best_row[2] if len(best_row) > 2 else ""
    qty_s = "" if qty is None else str(qty).strip()
    unit_s = "" if unit is None else str(unit).strip()
    if unit_s:
        unit_s = UNIT_RU.get(unit_s, unit_s)
    if not qty_s:
        answer = f"{name}: без количества"
    elif unit_s:
        answer = f"{name}: {qty_s} {unit_s}"
    else:
        answer = f"{name}: {qty_s}"
    return answer, -1


def run(op: str, query: str, qid: str) -> None:
    op = (op or "").strip().lower()
    key = cooking_key()
    if not key:
        write_result(
            qid=qid,
            op=op,
            query=query,
            answer="Готовка не открыта на планшете.",
            step=-1,
            ok=True,
        )
        return
    recipe = load_recipe(key)
    if recipe is None:
        write_result(
            qid=qid,
            op=op,
            query=query,
            answer="Готовка не открыта на планшете.",
            step=-1,
            ok=True,
        )
        return

    if op == "find_step":
        steps = recipe.get("st") or []
        if not isinstance(steps, list):
            steps = []
        answer, step = find_step_answer(steps, query)
        write_result(qid=qid, op=op, query=query, answer=answer, step=step, ok=True)
        return
    if op == "amount":
        rows = recipe.get("i") or []
        if not isinstance(rows, list):
            rows = []
        answer, step = amount_answer(rows, query)
        write_result(qid=qid, op=op, query=query, answer=answer, step=step, ok=True)
        return

    write_result(
        qid=qid,
        op=op,
        query=query,
        answer="Не смог посчитать ответ.",
        step=-1,
        ok=False,
    )


def main() -> int:
    args = sys.argv[1:] + ["", "", ""]
    op = args[0]
    q_b64 = args[1]
    qid = str(args[2] or "").strip()
    query = decode_query(q_b64)
    try:
        run(op, query, qid)
    except Exception:
        try:
            write_result(
                qid=qid,
                op=str(op or ""),
                query=query,
                answer="Не смог посчитать ответ.",
                step=-1,
                ok=False,
            )
        except Exception:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
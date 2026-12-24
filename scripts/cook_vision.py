#!/usr/bin/env python3
"""Cook-readiness vision: photo of current step via OpenRouter (same stack as stock_vision.py).

Usage:
  python3 cook_vision.py <image_b64> <recipe_key> <dish_b64> <step_index> <step_text_b64>

Writes /config/www/kitchen/cook_vision.json atomically. Always exits 0.
"""
from __future__ import annotations

import base64
import json
import os
import pathlib
import re
import sys
import time
import urllib.error
import urllib.request

OUT = pathlib.Path("/config/www/kitchen/cook_vision.json")
SECRETS = pathlib.Path("/config/secrets.yaml")
BASE = "https://openrouter.ai/api/v1/chat/completions"
MODEL = "qwen/qwen3-vl-30b-a3b-instruct"


def get_key() -> str | None:
    try:
        t = SECRETS.read_text(errors="ignore")
    except OSError:
        return None
    m = re.search(r"^\s*openrouter_vision_key:\s*(\S+)\s*$", t, re.M)
    return m.group(1).strip().strip("'\"") if m else None


def b64_utf8(arg: str) -> str:
    if not arg:
        return ""
    try:
        return base64.b64decode(arg).decode("utf-8")
    except Exception:
        return ""


def write_result(
    ok: bool,
    *,
    recipe_key: str = "",
    step: int = 0,
    done: bool | None = None,
    answer: str = "",
    error: str = "",
    ms: int | None = None,
) -> int:
    res: dict = {
        "ts": int(time.time() * 1000),
        "ok": bool(ok),
        "key": recipe_key,
        "step": int(step),
        "done": done,
        "answer": answer,
        "error": error,
    }
    if ms is not None:
        res["ms"] = ms
    try:
        OUT.parent.mkdir(parents=True, exist_ok=True)
        tmp = OUT.with_suffix(".tmp")
        tmp.write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, OUT)
    except OSError:
        pass
    try:
        print(json.dumps(res, ensure_ascii=False)[:500])
    except Exception:
        pass
    return 0


def parse_model_json(content: str) -> dict:
    content = (content or "").strip()
    content = re.sub(r"^```(?:json)?\s*|```\s*$", "", content, flags=re.M).strip()
    m = re.search(r"\{.*\}", content, re.S)
    if not m:
        return {}
    return json.loads(m.group(0))


def build_answer(data: dict) -> tuple[bool | None, str]:
    verdict = str(data.get("verdict") or "").strip()
    tip = str(data.get("tip") or "").strip()
    done_raw = data.get("done")
    if done_raw is None or str(done_raw).lower() in ("null", "none", ""):
        done: bool | None = None
    elif isinstance(done_raw, bool):
        done = done_raw
    else:
        low = str(done_raw).strip().lower()
        if low in ("true", "1", "yes"):
            done = True
        elif low in ("false", "0", "no"):
            done = False
        else:
            done = None
    answer = verdict
    if tip:
        answer = (verdict + ". " + tip).strip() if verdict else tip
    answer = re.sub(r"\s+", " ", answer).strip()[:220]
    return done, answer


def main() -> int:
    if len(sys.argv) < 6:
        return write_result(False, error="usage: image key dish_b64 step text_b64")
    b64 = sys.argv[1].strip()
    recipe_key = sys.argv[2].strip().strip("'\"")
    dish = b64_utf8(sys.argv[3].strip())
    try:
        step = int(sys.argv[4].strip())
    except ValueError:
        return write_result(False, recipe_key=recipe_key, error="bad step index")
    step_text = b64_utf8(sys.argv[5].strip())
    if not b64:
        return write_result(False, recipe_key=recipe_key, step=step, error="no image")
    api_key = get_key()
    if not api_key:
        return write_result(False, recipe_key=recipe_key, step=step, error="no openrouter key in secrets")
    dish_s = dish[:200]
    step_text_s = step_text[:800]
    prompt = (
        "You are a cooking assistant looking at a photo of the current step of a recipe. "
        f"Dish name: {dish_s!r}. Step number (1-based for the user): {step + 1}. "
        f"Step instructions: {step_text_s!r}. "
        "Reply with ONLY JSON (no markdown, no other text) with keys: "
        '"done": true or false or null (null if the photo is unclear or does not show food), '
        '"verdict": "<one short Russian sentence, max 160 characters: what you see and whether it '
        'looks ready/cooked as this step expects>", '
        '"tip": "<optional next action in Russian, max 80 characters, or empty string>". '
        "If the photo is unclear or does not show food, set done to null and say so briefly. "
        "Never give food-safety guarantees. Never output anything except the JSON object."
    )
    body = {
        "model": MODEL,
        "temperature": 0,
        "max_tokens": 300,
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
    try:
        req = urllib.request.Request(
            BASE,
            data=json.dumps(body).encode(),
            headers={
                "Authorization": "Bearer " + api_key,
                "Content-Type": "application/json",
                "X-Title": "ha-green-kitchen",
            },
        )
        with urllib.request.urlopen(req, timeout=60) as r:
            d = json.loads(r.read().decode())
        content = (((d.get("choices") or [{}])[0].get("message") or {}).get("content") or "")
        if isinstance(content, list):
            content = "".join(x.get("text", "") for x in content if isinstance(x, dict))
        data = parse_model_json(str(content))
        done, answer = build_answer(data)
        if not answer:
            return write_result(
                False,
                recipe_key=recipe_key,
                step=step,
                done=done,
                error="empty verdict from model",
                ms=round((time.time() - t0) * 1000),
            )
        return write_result(
            True,
            recipe_key=recipe_key,
            step=step,
            done=done,
            answer=answer,
            ms=round((time.time() - t0) * 1000),
        )
    except urllib.error.HTTPError as e:
        err = f"HTTP {e.code}: {e.read().decode(errors='replace')[:200]}"
        return write_result(
            False,
            recipe_key=recipe_key,
            step=step,
            error=err,
            ms=round((time.time() - t0) * 1000),
        )
    except json.JSONDecodeError:
        return write_result(
            False,
            recipe_key=recipe_key,
            step=step,
            error="bad JSON from model",
            ms=round((time.time() - t0) * 1000),
        )
    except Exception as e:
        return write_result(
            False,
            recipe_key=recipe_key,
            step=step,
            error=f"{type(e).__name__}: {e}"[:200],
            ms=round((time.time() - t0) * 1000),
        )


if __name__ == "__main__":
    sys.exit(main())
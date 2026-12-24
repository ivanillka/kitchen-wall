#!/usr/bin/env python3
"""Generate missing cook-step photos via fal-ai/flux/schnell and upload to Home Assistant.

Reads recipes + queue over SSH, generates JPEGs under /config/www/kitchen/cook_steps/<key>/<idx>.jpg.

  python3 scripts/cook_images.py --ssh ha --key-file ~/.config/fal-key-fotium [--max 12] [--force]
"""
from __future__ import annotations

import argparse
import base64
import json
import pathlib
import subprocess
import sys
import time
import urllib.error
import urllib.request

RECIPES = "/config/www/kitchen/recipes.json"
QUEUE = "/config/www/kitchen/cook_steps_queue.json"
STEPS_DIR = "/config/www/kitchen/cook_steps"
COOK_LOG = "/config/www/kitchen/cook_log.jsonl"
MATCH_JSON = "/config/www/kitchen/match.json"
FAL_QUEUE = "https://queue.fal.run/fal-ai/flux/schnell"


def ssh_cat(host: str, path: str) -> bytes:
    out = subprocess.run(["ssh", host, f"cat {path}"], capture_output=True, timeout=120)
    if out.returncode != 0:
        raise RuntimeError(f"ssh cat {path}: {(out.stderr or out.stdout).decode(errors='ignore')[:200]}")
    return out.stdout


def ssh_ls_steps(host: str, key: str) -> set[int]:
    cmd = f"ls {STEPS_DIR}/{key} 2>/dev/null || true"
    out = subprocess.run(["ssh", host, cmd], capture_output=True, text=True, timeout=60)
    found: set[int] = set()
    for line in (out.stdout or "").splitlines():
        name = line.strip()
        if name.endswith(".jpg"):
            try:
                found.add(int(name[:-4]))
            except ValueError:
                pass
    return found


def upload_jpg(host: str, key: str, idx: int, data: bytes) -> None:
    remote = f"{STEPS_DIR}/{key}/{idx}.jpg"
    cmd = (
        f"mkdir -p {STEPS_DIR}/{key} && "
        f"base64 -d > {remote}.tmp && mv {remote}.tmp {remote} && wc -c < {remote}"
    )
    out = subprocess.run(["ssh", host, cmd], input=base64.b64encode(data), capture_output=True, timeout=180)
    if out.returncode != 0:
        raise RuntimeError(f"upload {remote}: {(out.stderr or out.stdout).decode(errors='ignore')[:200]}")


def read_fal_key(path: pathlib.Path) -> str:
    key = path.expanduser().read_text(encoding="utf-8").strip()
    if not key:
        raise RuntimeError(f"empty fal key in {path}")
    return key


def fal_generate(api_key: str, prompt: str) -> bytes:
    body = json.dumps(
        {"prompt": prompt, "image_size": "landscape_4_3", "num_images": 1},
        ensure_ascii=False,
    ).encode("utf-8")
    req = urllib.request.Request(
        FAL_QUEUE,
        data=body,
        headers={"Authorization": f"Key {api_key}", "Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        job = json.loads(resp.read().decode("utf-8"))
    status_url = job.get("status_url")
    response_url = job.get("response_url")
    if not status_url or not response_url:
        raise RuntimeError(f"fal queue response missing urls: {list(job.keys())}")

    deadline = time.time() + 60
    while time.time() < deadline:
        sreq = urllib.request.Request(status_url, headers={"Authorization": f"Key {api_key}"})
        with urllib.request.urlopen(sreq, timeout=30) as resp:
            st = json.loads(resp.read().decode("utf-8"))
        status = (st.get("status") or "").upper()
        if status == "COMPLETED":
            break
        if status in ("FAILED", "ERROR"):
            raise RuntimeError(f"fal job failed: {st}")
        time.sleep(2)
    else:
        raise RuntimeError("fal job timed out")

    rreq = urllib.request.Request(response_url, headers={"Authorization": f"Key {api_key}"})
    with urllib.request.urlopen(rreq, timeout=60) as resp:
        result = json.loads(resp.read().decode("utf-8"))
    images = result.get("images") or []
    if not images or not images[0].get("url"):
        raise RuntimeError(f"fal result has no image url: {result}")
    img_url = images[0]["url"]
    with urllib.request.urlopen(img_url, timeout=120) as resp:
        return resp.read()


def maybe_resize(data: bytes, max_width: int = 800, quality: int = 82) -> bytes:
    try:
        from PIL import Image  # type: ignore
        import io
    except ImportError:
        return data
    im = Image.open(io.BytesIO(data))
    if im.width > max_width:
        ratio = max_width / im.width
        im = im.resize((max_width, max(1, int(im.height * ratio))), Image.Resampling.LANCZOS)
    if im.mode not in ("RGB", "L"):
        im = im.convert("RGB")
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=quality, optimize=True)
    return buf.getvalue()


def write_queue(host: str, keys: list[str]) -> None:
    payload = json.dumps({"keys": keys, "ts": int(time.time())}, ensure_ascii=False).encode("utf-8")
    b64 = base64.b64encode(payload)
    cmd = f"base64 -d > {QUEUE}.tmp && mv {QUEUE}.tmp {QUEUE}"
    out = subprocess.run(["ssh", host, cmd], input=b64, capture_output=True, timeout=60)
    if out.returncode != 0:
        print(f"warn: queue update failed: {(out.stderr or b'').decode(errors='ignore')[:120]}", file=sys.stderr)


def recipes_by_key(data: list) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for r in data:
        if isinstance(r, dict) and r.get("k"):
            out[str(r["k"])] = r
    return out


def cook_log_ranked(host: str) -> list[str]:
    try:
        raw = ssh_cat(host, COOK_LOG).decode("utf-8")
    except RuntimeError:
        return []
    groups: dict[str, dict[str, int]] = {}
    for line in raw.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            e = json.loads(line)
        except json.JSONDecodeError:
            continue
        k = str(e.get("k") or "").strip()
        if not k:
            continue
        ts = int(e.get("ts") or 0)
        rating = int(e.get("rating") or 0)
        g = groups.setdefault(k, {"n": 0, "max_rating": 0, "last_ts": 0})
        g["n"] += 1
        g["max_rating"] = max(g["max_rating"], rating)
        g["last_ts"] = max(g["last_ts"], ts)
    return sorted(
        groups.keys(),
        key=lambda k: (-groups[k]["n"], -groups[k]["max_rating"], -groups[k]["last_ts"]),
    )


def match_ranked(host: str) -> list[str]:
    try:
        data = json.loads(ssh_cat(host, MATCH_JSON).decode("utf-8"))
    except (RuntimeError, json.JSONDecodeError):
        return []
    recipes = data.get("recipes") or {}
    if not isinstance(recipes, dict):
        return []
    scored = [(str(k), int((v or {}).get("p") or 0)) for k, v in recipes.items() if k]
    scored.sort(key=lambda x: (-x[1], x[0]))
    return [k for k, _ in scored]


def all_steps_on_host(host: str, key: str, n_steps: int) -> bool:
    if n_steps <= 0:
        return True
    existing = ssh_ls_steps(host, key)
    return len(existing) >= n_steps and all(i in existing for i in range(n_steps))


def build_favorites(
    host: str,
    by_key: dict[str, dict],
    n: int,
    queue_set: set[str],
) -> list[str]:
    if n <= 0:
        return []
    fav: list[str] = []
    seen: set[str] = set()

    def candidate_ok(key: str) -> bool:
        rec = by_key.get(key)
        if not rec:
            return False
        steps = rec.get("st") or []
        if not steps:
            return False
        if key in queue_set:
            return False
        try:
            if all_steps_on_host(host, key, len(steps)):
                return False
        except RuntimeError:
            return False
        return True

    def try_add(key: str) -> None:
        if len(fav) >= n or key in seen:
            return
        if not candidate_ok(key):
            return
        seen.add(key)
        fav.append(key)

    for key in cook_log_ranked(host):
        try_add(key)
        if len(fav) >= n:
            return fav
    for key in match_ranked(host):
        try_add(key)
        if len(fav) >= n:
            break
    return fav


def enqueue_favorites(host: str, by_key: dict[str, dict], n: int, queue_keys: list[str]) -> list[str]:
    queue_set = set(queue_keys)
    fav = build_favorites(host, by_key, n, queue_set)
    to_add = [k for k in fav if k not in queue_set]
    if to_add:
        merged: list[str] = []
        seen: set[str] = set()
        for k in queue_keys + to_add:
            if k not in seen:
                seen.add(k)
                merged.append(k)
        write_queue(host, merged)
        queue_keys[:] = merged
    print("favorites queued: " + ",".join(fav))
    return fav


def step_prompt(title: str, step_text: str, i: int) -> str:
    st = (step_text or "").strip()
    return (
        f"Step {i + 1} of cooking {title}: {st}. "
        "Realistic home kitchen photo, natural light, clear focus on the action, "
        "no text, no captions, no watermark, no logos."
    )


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ssh", required=True, help="SSH host alias for Home Assistant")
    ap.add_argument("--key-file", required=True, help="Path to fal.ai API key file")
    ap.add_argument("--max", type=int, default=12, help="Max images per run")
    ap.add_argument("--force", action="store_true", help="Regenerate even if file exists")
    ap.add_argument(
        "--enqueue-favorites",
        type=int,
        default=0,
        help="Append up to N favourite recipe keys to the HA queue before generating",
    )
    args = ap.parse_args(argv)

    try:
        api_key = read_fal_key(pathlib.Path(args.key_file))
    except OSError as exc:
        print(exc, file=sys.stderr)
        return 2

    try:
        recipes_raw = json.loads(ssh_cat(args.ssh, RECIPES).decode("utf-8"))
    except (urllib.error.URLError, RuntimeError, json.JSONDecodeError) as exc:
        print(f"recipes: {exc}", file=sys.stderr)
        return 1
    by_key = recipes_by_key(recipes_raw if isinstance(recipes_raw, list) else [])

    try:
        qraw = json.loads(ssh_cat(args.ssh, QUEUE).decode("utf-8"))
        queue_keys = [str(k) for k in (qraw.get("keys") or []) if k]
    except Exception:
        queue_keys = []

    if args.enqueue_favorites > 0:
        enqueue_favorites(args.ssh, by_key, args.enqueue_favorites, queue_keys)

    generated = 0
    skipped = 0
    errors = 0
    keys_done: list[str] = []

    for key in list(queue_keys):
        if generated >= args.max:
            break
        rec = by_key.get(key)
        if not rec:
            keys_done.append(key)
            continue
        steps = rec.get("st") or []
        if not steps:
            keys_done.append(key)
            continue
        title = str(rec.get("t") or key)
        try:
            existing = ssh_ls_steps(args.ssh, key) if not args.force else set()
        except RuntimeError as exc:
            print(f"{key}: list steps failed: {exc}", file=sys.stderr)
            errors += 1
            continue

        all_present = True
        for i, step_text in enumerate(steps):
            if not args.force and i in existing:
                skipped += 1
                continue
            all_present = False
            if generated >= args.max:
                break
            prompt = step_prompt(title, str(step_text), i)
            try:
                blob = fal_generate(api_key, prompt)
                blob = maybe_resize(blob)
                upload_jpg(args.ssh, key, i, blob)
                generated += 1
                print(f"ok {key}/{i}.jpg ({len(blob)} bytes)")
            except (urllib.error.URLError, RuntimeError, OSError) as exc:
                print(f"fail {key}/{i}: {exc}", file=sys.stderr)
                errors += 1
                break
        else:
            if all_present or (not args.force and len(existing) >= len(steps)):
                keys_done.append(key)

    if keys_done:
        remaining = [k for k in queue_keys if k not in keys_done]
        write_queue(args.ssh, remaining)

    print(f"summary: generated={generated} skipped={skipped} errors={errors} queue_left={len(queue_keys) - len(keys_done)}")
    return 0 if errors == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
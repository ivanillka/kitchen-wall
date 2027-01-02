#!/usr/bin/env python3
"""Keep the Kitchen Wall recipes in sync with the Obsidian vault.

Reads the vault notes (03-Knowledge/Food/Recipes/*.md) through obsidian_recipes.py, merges them with
the recipes.json the kitchen already has and, when something changed, uploads the file to Home
Assistant and asks it to rebuild the match snapshot (shell_command.build_kitchen_match).

Merge rules
  * a title the kitchen already knows keeps its key (slug) and its position in the list;
  * new titles are appended with a fresh slug;
  * when the vault text parses to fewer steps than the kitchen already has, the old entry is kept as
    is (the kitchen data was parsed from a richer recipe version, never regress on a partial parse).

Usage
  python3 sync_recipes.py [--vault DIR] [--ha URL] [--ssh HOST] [--token FILE] [--dry-run] [--force]

The defaults target this home setup (vault under ~/Documents/IvanOS, ssh alias "ha" for the Home
Assistant host); pass options (or env KITCHEN_VAULT / HA_URL / KITCHEN_SSH / HA_TOKEN_FILE) elsewhere.
"""
from __future__ import annotations

import argparse
import json
import re
import os
import pathlib
import subprocess
import sys
import urllib.error
import urllib.request

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import obsidian_recipes  # noqa: E402

REMOTE_PATH = "/config/www/kitchen/recipes.json"
REMOTE_WALL_PATH = "/config/www/kitchen/recipes_wall.json"


def wall_index(recipes: list[dict]) -> list[dict]:
    """Lightweight recipe index for wall.html: titles, timings and ingredient rows only
    (no steps, tags or source metadata), reads by recipeRowFromKey and the cook review."""
    out = []
    for r in recipes or []:
        item = {"k": r.get("k"), "t": r.get("t")}
        if r.get("tm"):
            item["tm"] = r["tm"]
        if r.get("i"):
            item["i"] = r["i"]
        out.append(item)
    return out


def fetch_existing(ha_url: str, ssh_host: str) -> list[dict]:
    try:
        with urllib.request.urlopen(f"{ha_url.rstrip('/')}/local/kitchen/recipes.json", timeout=20) as r:
            return json.loads(r.read().decode("utf-8"))
    except Exception:  # noqa: BLE001 - fall back to ssh when the web url is unreachable
        if not ssh_host:
            raise
    out = subprocess.run(["ssh", ssh_host, f"cat {REMOTE_PATH}"], capture_output=True, text=True, timeout=60)
    if out.returncode != 0 or not out.stdout.strip():
        raise RuntimeError(f"cannot read {REMOTE_PATH}: {out.stderr.strip()[:200]}")
    return json.loads(out.stdout)


def _body_ok(old: dict, new: dict) -> bool:
    """The vault parse may replace an existing entry's ingredients/steps only when it is at least as
    rich and looks like real steps (no ingredient dumps, no empty/tiny lines)."""
    ost, nst = old.get("st") or [], new.get("st") or []
    oi, ni = old.get("i") or [], new.get("i") or []
    if not nst or len(nst) < len(ost):
        return False
    # a cleaner re-parse can legitimately be shorter (equipment groups like "Технические" are dropped),
    # so accept a smaller ingredient list as long as it kept most of the old one and has no empty names
    if not ni or len(ni) < max(3, int(len(oi) * 0.6)):
        return False
    if any(not str((row or [""])[0] or "").strip() for row in ni):
        return False
    for x in nst:
        if not isinstance(x, str) or len(x) < 4 or len(x) > 1500 or x.count(" - ") >= 5:
            return False
    return True


def merge(parsed: list[dict], existing: list[dict]) -> tuple[list[dict], dict]:
    """Existing recipes keep their key, order, ingredients and steps; only empty metadata is filled in
    (servings, timings, tags) because the kitchen data was parsed from a richer version of the note.
    Titles missing from the kitchen are appended with a fresh slug; entries nothing matched are left
    untouched, so a note rename in the vault never drops a recipe."""
    key_of = obsidian_recipes.title_key
    stats = {"added": [], "updated": [], "bodies": [], "unchanged": 0}
    out: list[dict] = [json.loads(json.dumps(e)) for e in existing]
    by_key = {key_of(str(e.get("t", ""))): e for e in out}
    old_keys = {str(e.get("k")) for e in out}

    def find_old(key: str):
        if key in by_key:
            return by_key[key]
        for k, e in by_key.items():
            if len(k) > 12 and (key.startswith(k) or k.startswith(key)):
                return e
        return None

    for r in parsed:
        r = {k: v for k, v in r.items() if not k.startswith("_")}
        old = find_old(key_of(r["t"]))
        if old is None:
            k = r["k"]
            n = 2
            while k in old_keys:
                k = f"{r['k']}-{n}"
                n += 1
            old_keys.add(k)
            r["k"] = k
            out.append(r)
            stats["added"].append(r["t"])
            continue
        changed = False
        # the note was renamed in the vault: keep the stable key, refresh the display title.
        # dash/space typography alone (— vs -) is not a rename, leave the wall title untouched then.
        def _tcmp(x: str) -> str:
            return re.sub(r"\s+", " ", re.sub(r"[\u2010-\u2015\u2212]", "-", str(x or ""))).strip()
        if str(r.get("t") or "").strip() and _tcmp(old.get("t")) != _tcmp(r.get("t")):
            old["t"] = r["t"]
            changed = True
        if not str(old.get("s") or "").strip() and str(r.get("s") or "").strip():
            old["s"] = r["s"]; changed = True
        tm = dict(old.get("tm") or {})
        for part in ("prep", "cook", "total"):
            if not str(tm.get(part) or "").strip() and str((r.get("tm") or {}).get(part) or "").strip():
                tm[part] = r["tm"][part]; changed = True
        if tm != (old.get("tm") or {}):
            old["tm"] = tm
        if not old.get("tg") and r.get("tg"):
            old["tg"] = r["tg"]; changed = True
        # recipe variations (### Вариант: ...) always follow the vault note
        if (r.get("variants") or []) != (old.get("variants") or []):
            if r.get("variants"):
                old["variants"] = r["variants"]
            else:
                old.pop("variants", None)
            changed = True
        # richer vault parse replaces the stored ingredients/steps (gated: never fewer / never a dump)
        if _body_ok(old, r) and ((r.get("st") or []) != (old.get("st") or []) or (r.get("i") or []) != (old.get("i") or [])):
            old["i"] = r.get("i") or old.get("i")
            old["st"] = r.get("st") or old.get("st")
            changed = True
            stats["bodies"].append(old.get("t"))
        if changed:
            stats["updated"].append(old.get("t"))
        else:
            stats["unchanged"] += 1
    return out, stats


def upload_b64(data: list[dict], ssh_host: str) -> None:
    import base64
    payload = base64.b64encode(json.dumps(data, ensure_ascii=False, indent=1).encode("utf-8"))
    cmd = f"base64 -d > {REMOTE_PATH}.tmp && mv {REMOTE_PATH}.tmp {REMOTE_PATH} && wc -c < {REMOTE_PATH}"
    out = subprocess.run(["ssh", ssh_host, cmd], input=payload, capture_output=True, timeout=180)
    if out.returncode != 0:
        raise RuntimeError(f"upload failed: {out.stderr.decode(errors='ignore')[:300]}")
    print(f"uploaded {out.stdout.decode().strip()} bytes to {ssh_host}:{REMOTE_PATH}")


def upload_wall_index(data: list[dict], ssh_host: str) -> None:
    import base64
    payload = base64.b64encode(json.dumps(wall_index(data), ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    cmd = f"base64 -d > {REMOTE_WALL_PATH}.tmp && mv {REMOTE_WALL_PATH}.tmp {REMOTE_WALL_PATH} && wc -c < {REMOTE_WALL_PATH}"
    out = subprocess.run(["ssh", ssh_host, cmd], input=payload, capture_output=True, timeout=180)
    if out.returncode != 0:
        raise RuntimeError(f"wall index upload failed: {out.stderr.decode(errors='ignore')[:300]}")
    print(f"uploaded {out.stdout.decode().strip()} bytes to {ssh_host}:{REMOTE_WALL_PATH}")


def trigger_rebuild(ha_url: str, token_file: str) -> str:
    token = ""
    p = pathlib.Path(token_file).expanduser()
    if p.is_file():
        token = p.read_text().strip()
    if not token:
        return "no token: match.json will refresh on the next 15-minute tick"
    req = urllib.request.Request(f"{ha_url.rstrip('/')}/api/services/shell_command/build_kitchen_match",
                                 data=b"{}", method="POST",
                                 headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=150) as r:
            return f"match rebuild requested ({r.status})"
    except urllib.error.HTTPError as e:
        return f"match rebuild failed: HTTP {e.code}"
    except Exception as e:  # noqa: BLE001
        return f"match rebuild failed: {e}"


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--vault", default=os.environ.get("KITCHEN_VAULT", "~/Documents/IvanOS/03-Knowledge/Food/Recipes"))
    ap.add_argument("--ha", default=os.environ.get("HA_URL", "http://homeassistant.local:8123"))
    ap.add_argument("--ssh", dest="ssh_host", default=os.environ.get("KITCHEN_SSH", "ha"))
    ap.add_argument("--token", default=os.environ.get("HA_TOKEN_FILE", "~/.config/ha-desktop/token"))
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--force", action="store_true", help="upload even when nothing changed")
    ap.add_argument("--write-local", default="", help="also write the merged json to this path")
    args = ap.parse_args(argv)

    vault = pathlib.Path(args.vault).expanduser()
    if not vault.is_dir():
        print(f"vault recipes dir not found: {vault}", file=sys.stderr)
        return 2
    parsed = obsidian_recipes.parse_dir(vault)
    existing = fetch_existing(args.ha, args.ssh_host)
    merged, stats = merge(parsed, existing)
    if args.write_local:
        pathlib.Path(args.write_local).write_text(json.dumps(merged, ensure_ascii=False, indent=1), encoding="utf-8")
    changed = json.dumps(merged, ensure_ascii=False, sort_keys=True) != json.dumps(existing, ensure_ascii=False, sort_keys=True)
    print(f"vault {len(parsed)} recipes · kitchen {len(existing)} -> {len(merged)} "
          f"(+{len(stats['added'])} new, {len(stats['updated'])} metadata-filled, {len(stats['bodies'])} bodies refreshed, {stats['unchanged']} unchanged)")
    for t in stats["added"]:
        print("  new:", t)
    for t in stats["updated"]:
        print("  updated:", t)
    if not changed and not args.force:
        print("up to date")
        return 0
    if args.dry_run:
        print("dry run: nothing uploaded")
        return 0
    if not args.ssh_host:
        print("--ssh is empty: parsed only, nothing uploaded", file=sys.stderr)
        return 2
    upload_b64(merged, args.ssh_host)
    upload_wall_index(merged, args.ssh_host)
    print(trigger_rebuild(args.ha, args.token))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

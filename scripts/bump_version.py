#!/usr/bin/env python3
"""Bump (or print) the Kitchen Wall wall version everywhere it must stay in sync.

The wall version is the single string WALL_VER in www/wall.html. It is also baked into
every ?v= asset reference in wall.html (cache busting) and into the check.py needles that
assert the current version. Bumping by hand is how the cache-busting rule used to break.
On the deployed HA wall root, write version.json with per-page keys: {"wall": <ver>, "scan": "...",
"cook": "...", "v": <ver>}; only the "wall" key reloads the wall.

Usage:
  python3 scripts/bump_version.py            # print the current version
  python3 scripts/bump_version.py --check    # exit 1 if the files are out of sync
  python3 scripts/bump_version.py 2026-12-29-b
"""
from __future__ import annotations

import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
WALL = ROOT / "www" / "wall.html"
CHECK = ROOT / "scripts" / "ci" / "check.py"

VER_RE = re.compile(r'^(\d{4}-\d{2}-\d{2}-[a-z])$')
WALL_VER_RE = re.compile(r'const WALL_VER = "([^"]+)"')
TOKEN_RE = re.compile(r"\b\d{4}-\d{2}-\d{2}-[a-z]\b")


def current_version(wall_text: str) -> str | None:
    m = WALL_VER_RE.search(wall_text)
    return m.group(1) if m else None


def bump_texts(wall_text: str, check_text: str, old: str, new: str) -> tuple[str, str]:
    """Replace the old wall version token in wall.html and check.py."""
    if old == new:
        return wall_text, check_text
    return wall_text.replace(old, new), check_text.replace(old, new)


def wall_tokens(wall_text: str) -> set[str]:
    """Every date-x version token in wall.html belongs to the wall version."""
    return set(TOKEN_RE.findall(wall_text))


def check_wall_tokens(check_text: str) -> set[str]:
    """Version tokens on check.py lines that pin the wall version (not other pages' assets)."""
    out: set[str] = set()
    for line in check_text.splitlines():
        if "WALL_VER" in line or '"wall.html"' in line:
            out.update(TOKEN_RE.findall(line))
    return out


def check_sync(wall_text: str, check_text: str) -> list[str]:
    errors: list[str] = []
    ver = current_version(wall_text)
    if not ver:
        return ["www/wall.html: const WALL_VER not found"]
    if not VER_RE.match(ver):
        errors.append(f"www/wall.html: WALL_VER {ver!r} is not YYYY-MM-DD-x")
    others = sorted(t for t in wall_tokens(wall_text) if t != ver)
    if others:
        errors.append(f"www/wall.html: stale version tokens {others} (WALL_VER is {ver})")
    if 'const WALL_VER = "%s"' % ver not in wall_text:
        errors.append("www/wall.html: WALL_VER literal missing")
    check_tokens = check_wall_tokens(check_text)
    if not check_tokens:
        errors.append("scripts/ci/check.py: no wall version needles found")
    stale = sorted(t for t in check_tokens if t != ver)
    if stale:
        errors.append(f"scripts/ci/check.py: wall version needles disagree with WALL_VER {ver}: {stale}")
    return errors


def main(argv: list[str]) -> int:
    wall_text = WALL.read_text(encoding="utf-8")
    check_text = CHECK.read_text(encoding="utf-8")
    old = current_version(wall_text)
    if not old:
        print("www/wall.html: const WALL_VER not found", file=sys.stderr)
        return 2
    args = argv[1:]
    if not args:
        print(old)
        return 0
    if args[0] == "--check":
        errors = check_sync(wall_text, check_text)
        for e in errors:
            print("FAIL", e)
        if not errors:
            print("ok   version-sync", old)
        return 1 if errors else 0
    new = args[0].strip()
    if not VER_RE.match(new):
        print("new version must look like YYYY-MM-DD-x", file=sys.stderr)
        return 2
    if new == old:
        print("already", old)
        return 0
    new_wall, new_check = bump_texts(wall_text, check_text, old, new)
    if old not in wall_text:
        print("old version not present in wall.html", file=sys.stderr)
        return 2
    WALL.write_text(new_wall, encoding="utf-8")
    CHECK.write_text(new_check, encoding="utf-8")
    print(f"bumped {old} -> {new}:")
    print(f"  www/wall.html: {wall_text.count(old)} replacements")
    print(f"  scripts/ci/check.py: {check_text.count(old)} replacements")
    errors = check_sync(new_wall, new_check)
    if errors:
        for e in errors:
            print("FAIL", e)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

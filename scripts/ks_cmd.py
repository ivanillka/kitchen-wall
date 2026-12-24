#!/usr/bin/env python3
"""Kiosk Satellite REST commands (e.g. announceStop). Stdlib only."""
from __future__ import annotations

import json
import os
import pathlib
import re
import sys
import urllib.error
import urllib.request

SECRETS = pathlib.Path("/config/secrets.yaml")
BASE = os.environ.get("KIOSK_SATELLITE_API", "http://TABLET_IP:2324")
TIMEOUT = 8


def get_pass() -> str | None:
    try:
        text = SECRETS.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return None
    m = re.search(r"^\s*kiosk_satellite_pass:\s*(\S+)\s*$", text, re.M)
    if not m:
        return None
    return m.group(1).strip().strip("'\"")


def api_login(password: str) -> str | None:
    url = BASE.rstrip("/") + "/api/login"
    body = json.dumps({"password": password}).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
    except (urllib.error.URLError, urllib.error.HTTPError, json.JSONDecodeError, OSError):
        return None
    token = data.get("token") if isinstance(data, dict) else None
    return str(token).strip() if token else None


def api_command(token: str, command: str) -> bool:
    url = BASE.rstrip("/") + "/api/commands/" + command
    req = urllib.request.Request(
        url,
        data=b"{}",
        headers={
            "Content-Type": "application/json",
            "Authorization": "Bearer " + token,
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            return 200 <= resp.status < 300
    except (urllib.error.URLError, urllib.error.HTTPError, OSError):
        return False


def out(ok: bool, cmd: str) -> None:
    print(json.dumps({"ok": ok, "cmd": cmd}, ensure_ascii=False))


def main() -> int:
    cmd = (sys.argv[1] if len(sys.argv) > 1 else "").strip()
    if not cmd or not re.fullmatch(r"[A-Za-z]+", cmd):
        out(False, cmd or "")
        return 0
    password = get_pass()
    if not password:
        out(False, cmd)
        return 0
    token = api_login(password)
    if not token:
        out(False, cmd)
        return 0
    out(api_command(token, cmd), cmd)
    return 0


if __name__ == "__main__":
    sys.exit(main())
#!/usr/bin/env python3
"""Add one item to todo.shopping_list and record sidecar tags by item text.

Called by HA shell_command kitchen_shopping_add:
  shopping_add.py '<item>' '<by>' '<recipe>'
"""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request

from shopping_meta import set_text

ENTITY = "todo.shopping_list"
API = "http://supervisor/core/api/services/todo/add_item"


def ha_add_item(item: str) -> None:
    token = os.environ.get("SUPERVISOR_TOKEN", "").strip()
    if not token:
        raise SystemExit("no SUPERVISOR_TOKEN")
    body = json.dumps({"entity_id": ENTITY, "item": item}).encode("utf-8")
    req = urllib.request.Request(
        API,
        data=body,
        method="POST",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        r.read()


def main() -> int:
    item = sys.argv[1] if len(sys.argv) > 1 else ""
    by = sys.argv[2] if len(sys.argv) > 2 else ""
    recipe = sys.argv[3] if len(sys.argv) > 3 else ""
    if not (item or "").strip():
        res = {"ok": False, "error": "item required"}
        print(json.dumps(res, ensure_ascii=False))
        return 1
    try:
        ha_add_item(item.strip())
        meta = set_text(item.strip(), by, recipe)
        res = {"ok": True, "item": item.strip(), "meta": meta}
        print(json.dumps(res, ensure_ascii=False))
        return 0
    except urllib.error.HTTPError as e:
        res = {"ok": False, "error": f"HTTP {e.code}: {e.read().decode()[:200]}"}
        print(json.dumps(res, ensure_ascii=False))
        return 1
    except Exception as e:
        res = {"ok": False, "error": f"{type(e).__name__}: {e}"}
        print(json.dumps(res, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    sys.exit(main())
#!/usr/bin/env python3
"""Write fridge door state for scan.html (FROM_FRIDGE auto-return).

Usage: fridge_state.py on|off

Writes /config/www/kitchen/fridge.json atomically:
  {"s": "on"|"off", "ts": <unix seconds>}

Env: FRIDGE_STATE_OUT overrides the output path.
"""
from __future__ import annotations

import json
import os
import pathlib
import sys
import time

OUT = pathlib.Path(os.environ.get("FRIDGE_STATE_OUT", "/config/www/kitchen/fridge.json"))
VALID = frozenset({"on", "off"})


def write_state(state: str, out: pathlib.Path) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.name + ".tmp")
    payload = {"s": state, "ts": int(time.time())}
    tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, out)


def main(argv: list[str]) -> int:
    if len(argv) != 1 or argv[0] not in VALID:
        print("usage: fridge_state.py on|off", file=sys.stderr)
        return 2
    write_state(argv[0], OUT)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
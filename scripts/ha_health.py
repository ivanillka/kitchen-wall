#!/usr/bin/env python3
"""Health check for a deployed Kitchen Wall (Home Assistant static files, match snapshot, Grocy, disk).

Exit code 0 = everything healthy, 1 = problems found. With --quiet nothing is printed when healthy
(watchdog pattern for cron jobs).

Environment:
  HA_URL              Home Assistant base URL (default http://homeassistant.local:8123)
  HA_TOKEN_FILE       optional file with a long-lived token; enables the /api/ auth ping
  GROCY_URL           Grocy base URL (default: HA_HOST on port 9192)
  HA_HEALTH_SSH       optional ssh alias for the HA host, enables the disk usage check
  HA_HEALTH_DISK_PATH mount point to check over ssh (default /mnt/data)
  HA_HEALTH_DISK_MAX  warn threshold in percent (default 85)
  HA_HEALTH_MATCH_MIN max age of match.json in minutes before it is called stale (default 90)
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime

KITCHEN_FILES = ("wall.html", "cook.html", "scan.html", "recipes.json", "match.json", "version.json")
WALL_VER_RE = re.compile(r'const WALL_VER = "([^"]+)"')


def http_get(url: str, timeout: int = 15) -> tuple[int, bytes]:
    req = urllib.request.Request(url, headers={"Cache-Control": "no-cache"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as exc:
        code = exc.code
        exc.close()
        return code, b""


def parse_match_ts(value: str) -> datetime | None:
    s = str(value or "").strip()
    if not s:
        return None
    s = s.replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(s)
    except ValueError:
        return None
    if dt.tzinfo is not None:
        dt = dt.astimezone().replace(tzinfo=None)
    return dt


def evaluate_local(wall_html: str, recipes, match, version, now: datetime | None = None,
                   max_age_min: float = 90.0) -> list[str]:
    """Data-level checks on already fetched payloads."""
    problems: list[str] = []
    now = now or datetime.now()
    m = WALL_VER_RE.search(wall_html or "")
    ver = m.group(1) if m else ""
    if not ver:
        problems.append("wall.html: WALL_VER not found")
    ver_obj = version if isinstance(version, dict) else {}
    # per-page schema: {"wall": "...", "scan": "...", "cook": "..."}; legacy {"v": "..."} still accepted
    live_ver = str(ver_obj.get("wall") or ver_obj.get("v") or "")
    if ver and live_ver != ver:
        problems.append(f"version.json wall={live_ver!r} does not match live WALL_VER {ver!r}")
    if not isinstance(recipes, list) or not recipes:
        problems.append("recipes.json is empty or not a list")
        recipes = []
    keys = [str(r.get("k") or "") for r in recipes if isinstance(r, dict)]
    if any(not k for k in keys):
        problems.append("recipes.json has entries without a key")
    dups = sorted({k for k in keys if k and keys.count(k) > 1})
    if dups:
        problems.append(f"recipes.json has duplicate keys: {dups[:3]}")
    mrec = (match or {}).get("recipes") if isinstance(match, dict) else None
    if not isinstance(mrec, dict) or not mrec:
        problems.append("match.json has no recipes map")
        mrec = {}
    missing = sorted(set(keys) - set(mrec))
    if missing:
        problems.append(f"match.json misses {len(missing)} recipes: {missing[:3]}")
    ts = parse_match_ts((match or {}).get("ts") if isinstance(match, dict) else "")
    if ts is None:
        problems.append("match.json ts missing or unreadable")
    else:
        age = (now - ts).total_seconds() / 60.0
        if age > max_age_min:
            problems.append(f"match.json is stale: {int(age)} min old (limit {int(max_age_min)})")
        if age < -15:
            problems.append(f"match.json ts is in the future: {ts.isoformat()}")
    return problems


def disk_usage_percent(ssh_alias: str, path: str) -> int | None:
    try:
        out = subprocess.run(["ssh", "-o", "BatchMode=yes", ssh_alias, f"df -P {path}"],
                             capture_output=True, text=True, timeout=25)
    except Exception:  # noqa: BLE001
        return None
    if out.returncode != 0:
        return None
    lines = [l for l in out.stdout.splitlines() if l.strip()]
    if len(lines) < 2:
        return None
    parts = lines[-1].split()
    try:
        return int(parts[4].rstrip("%"))
    except (IndexError, ValueError):
        return None


def collect(ha_url: str, token_file: str = "", grocy_url: str = "", ssh_alias: str = "",
            disk_path: str = "/mnt/data", disk_max: int = 85, match_max: float = 90.0,
            now: datetime | None = None) -> tuple[list[str], dict]:
    """Fetch the live endpoints and return (problems, metrics)."""
    ha_url = ha_url.rstrip("/")
    problems: list[str] = []
    metrics: dict = {}
    stamp = int(time.time())
    blobs: dict[str, object] = {}

    for name in KITCHEN_FILES:
        url = f"{ha_url}/local/kitchen/{name}?ts={stamp}"
        try:
            status, body = http_get(url)
        except Exception as exc:  # noqa: BLE001
            problems.append(f"{name}: unreachable ({exc})")
            continue
        if status != 200:
            problems.append(f"{name}: HTTP {status}")
            continue
        if name.endswith(".json"):
            try:
                blobs[name] = json.loads(body.decode("utf-8", "replace"))
            except ValueError:
                problems.append(f"{name}: not valid JSON")
        else:
            blobs[name] = body.decode("utf-8", "replace")

    if "wall.html" in blobs:
        problems += evaluate_local(blobs.get("wall.html", ""), blobs.get("recipes.json"),
                                   blobs.get("match.json"), blobs.get("version.json"),
                                   now=now, max_age_min=match_max)
        recipes = blobs.get("recipes.json")
        metrics["recipes"] = len(recipes) if isinstance(recipes, list) else 0
        match = blobs.get("match.json")
        if isinstance(match, dict) and isinstance(match.get("recipes"), dict):
            metrics["matched"] = sum(1 for v in match["recipes"].values() if isinstance(v, dict) and (v.get("p") or 0) > 0)
            metrics["stock"] = match.get("in_stock_products")
            metrics["match_ts"] = match.get("ts")

    if token_file and os.path.exists(token_file):
        try:
            token = pathlib.Path(token_file).read_text(encoding="utf-8").strip()
        except OSError:
            token = ""
        if token:
            req = urllib.request.Request(f"{ha_url}/api/", headers={"Authorization": f"Bearer {token}"})
            try:
                with urllib.request.urlopen(req, timeout=15) as r:
                    metrics["ha_api"] = r.status
            except urllib.error.HTTPError as exc:
                problems.append(f"HA /api/ auth failed: HTTP {exc.code}")
                exc.close()
            except Exception as exc:  # noqa: BLE001
                problems.append(f"HA /api/ unreachable ({exc})")

    if grocy_url:
        try:
            status, _ = http_get(grocy_url.rstrip("/") + "/api/system/info", timeout=10)
        except Exception as exc:  # noqa: BLE001
            problems.append(f"Grocy unreachable ({exc})")
        else:
            # 401 without the API key still proves Grocy is up
            if status not in (200, 401):
                problems.append(f"Grocy HTTP {status}")
            metrics["grocy"] = status

    if ssh_alias:
        pct = disk_usage_percent(ssh_alias, disk_path)
        if pct is None:
            problems.append(f"disk: could not read df {disk_path} over ssh {ssh_alias}")
        else:
            metrics["disk_pct"] = pct
            if pct >= disk_max:
                problems.append(f"disk {disk_path} is {pct}% full (limit {disk_max}%)")
    return problems, metrics


def format_report(problems: list[str], metrics: dict) -> str:
    if problems:
        lines = ["Kitchen Wall health: PROBLEMS"]
        lines += [f"- {p}" for p in problems]
        if metrics:
            lines.append("metrics: " + json.dumps(metrics, ensure_ascii=False))
        return "\n".join(lines) + "\n"
    bits = []
    if "recipes" in metrics:
        bits.append(f"recipes {metrics['recipes']}")
    if "matched" in metrics:
        bits.append(f"matched {metrics['matched']}")
    if "match_ts" in metrics:
        bits.append(f"match.ts {metrics['match_ts']}")
    if "disk_pct" in metrics:
        bits.append(f"disk {metrics['disk_pct']}%")
    return "Kitchen Wall health: OK" + (" (" + ", ".join(bits) + ")" if bits else "") + "\n"


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default=os.environ.get("HA_URL", "http://homeassistant.local:8123"))
    ap.add_argument("--token-file", default=os.environ.get("HA_TOKEN_FILE", ""))
    ap.add_argument("--grocy-url", default=os.environ.get("GROCY_URL", ""))
    ap.add_argument("--ssh-alias", default=os.environ.get("HA_HEALTH_SSH", ""))
    ap.add_argument("--disk-path", default=os.environ.get("HA_HEALTH_DISK_PATH", "/mnt/data"))
    ap.add_argument("--disk-max", type=int, default=int(os.environ.get("HA_HEALTH_DISK_MAX", "85")))
    ap.add_argument("--match-max-min", type=float, default=float(os.environ.get("HA_HEALTH_MATCH_MIN", "90")))
    ap.add_argument("--quiet", action="store_true", help="print nothing when healthy")
    args = ap.parse_args(argv[1:])
    grocy_url = args.grocy_url
    if not grocy_url:
        u = urllib.parse.urlparse(args.url)
        if u.hostname:
            grocy_url = f"{u.scheme or 'http'}://{u.hostname}:9192"
    problems, metrics = collect(args.url, args.token_file, grocy_url, args.ssh_alias, args.disk_path,
                                args.disk_max, args.match_max_min)
    if not problems and args.quiet:
        return 0
    sys.stdout.write(format_report(problems, metrics))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

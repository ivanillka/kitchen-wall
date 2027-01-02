#!/usr/bin/env python3
"""Kitchen Wall checks — one script for the local gate and for GitHub Actions (free on a public repo).

Standard library only; PyYAML is used when installed (the workflow installs it) so packages/*.yaml are
parsed for real. Node is required for the inline-JS syntax check (webview code has no build step).

    python3 scripts/ci/check.py            # run everything
    python3 scripts/ci/check.py --list     # list the checks

Exit code 0 = all green, 1 = at least one problem (each is printed as "FAIL <check>: <detail>").
"""
from __future__ import annotations

import base64
import json
import os
import pathlib
import py_compile
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
import time

ROOT = pathlib.Path(__file__).resolve().parents[2]
WWW = ROOT / "www"
SCRIPTS = ROOT / "scripts"
PACKAGES = ROOT / "packages"

# Files that must never be tracked: generated on the HA host (contains real inventory / tokens).
RUNTIME_FILES = {
    "kitchen.json", "products.json", "stock.json", "match.json", "stats.json", "recipes.json",
    "map.json", "vision.json", "baby.json", "last_add.json", "recipe_find.json", "version.json",
    "wall_card.json", "announce.json", "wall-token.txt", "scan_history.json",
    "audit.json", "product_fix.json",
}

# Never in a public repo. Placeholders documented in README stay allowed.
FORBIDDEN = [
    (r"\b10\.\d{1,3}\.\d{1,3}\.\d{1,3}\b", "LAN IP (10.x) in a public repo"),
    (r"\b192\.168\.\d{1,3}\.\d{1,3}\b", "LAN IP (192.168.x) in a public repo"),
    (r"\b172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3}\b", "LAN IP (172.16-31.x) in a public repo"),
    (r"(?<!your-host\.your-tailnet\.)\bts\.net\b", "real tailnet host (use your-host.your-tailnet.ts.net)"),
    (r"(?<!your-home\.ui\.)\bnabu\.casa\b", "real Nabu Casa host (use your-home.ui.nabu.casa)"),
    (r"\bgh[pousr]_[A-Za-z0-9]{20,}", "GitHub token"),
    (r"\beyJ[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{10,}", "JWT / long-lived access token"),
    ("Габ" "риэл|Бур" "гас|gab" "riela", "family name in a public repo"),
    (r"notify\.mobile_app_(?!(?:your_phone|family_phone)\b)[A-Za-z0-9_]+", "personal phone notify target (use notify.mobile_app_your_phone / mobile_app_family_phone)"),
]
TEXT_SUFFIXES = {".md", ".html", ".yaml", ".yml", ".py", ".sh", ".txt", ".json", ".svg", ".css", ".js"}


def sh(*cmd: str, timeout: int = 120) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=timeout)


def check_py_compile() -> list[str]:
    errors: list[str] = []
    with tempfile.TemporaryDirectory() as tmp:
        for path in sorted(SCRIPTS.rglob("*.py")):
            try:
                py_compile.compile(str(path), cfile=os.path.join(tmp, "out.pyc"), doraise=True)
            except py_compile.PyCompileError as exc:
                errors.append(f"{path.relative_to(ROOT)}: {exc.msg}")
    return errors


def check_js_syntax() -> list[str]:
    node = shutil.which("node")
    if not node:
        return ["node not found: the inline JS check needs Node.js 18+ on PATH"]
    errors: list[str] = []

    def _check_js(path: pathlib.Path, label: str, text: str) -> None:
        if not text.strip():
            return
        with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as fh:
            fh.write(text)
            tmp = fh.name
        try:
            res = sh(node, "--check", tmp)
            if res.returncode != 0:
                first = (res.stderr or res.stdout).strip().splitlines()
                msg = next((ln for ln in first if ln.strip()), "syntax error")
                errors.append(f"{label}: {msg}")
        finally:
            os.unlink(tmp)

    for path in sorted(WWW.glob("*.js")):
        _check_js(path, str(path.relative_to(ROOT)), path.read_text(encoding="utf-8"))
    for path in sorted(WWW.glob("*.html")):
        blocks = re.findall(r"<script(?:\s[^>]*)?>(.*?)</script>", path.read_text(encoding="utf-8"), re.S)
        for i, block in enumerate(blocks):
            _check_js(path, f"{path.relative_to(ROOT)} script #{i + 1}", block)
    return errors


def check_yaml() -> list[str]:
    try:
        import yaml  # type: ignore
    except ImportError:
        if os.environ.get("CI"):
            return ["PyYAML is missing in CI: add `pip install pyyaml` to the workflow"]
        print("SKIP yaml: PyYAML not installed (CI installs it; /usr/bin/python3 has it locally)")
        return []
    # HA tags (!secret, !include) are not plain YAML: accept them as opaque strings
    class HALoader(yaml.SafeLoader):
        pass

    for tag in ("!secret", "!include", "!include_dir_named", "!include_dir_merge_list", "!include_dir_merge_named"):
        HALoader.add_constructor(tag, lambda loader, node: f"{node.tag} {loader.construct_scalar(node)}")

    errors: list[str] = []
    for path in sorted(PACKAGES.glob("*.y*ml")) + sorted((ROOT / ".github" / "workflows").glob("*.y*ml")):
        try:
            data = yaml.load(path.read_text(encoding="utf-8"), Loader=HALoader)
        except yaml.YAMLError as exc:
            errors.append(f"{path.relative_to(ROOT)}: {exc}".replace("\n", " ")[:200])
            continue
        if data is None:
            errors.append(f"{path.relative_to(ROOT)}: empty file")
    return errors


def _tracked_files() -> list[pathlib.Path]:
    res = sh("git", "ls-files")
    if res.returncode != 0:
        return [p for p in ROOT.rglob("*") if p.is_file() and ".git" not in p.parts]
    return [ROOT / line for line in res.stdout.splitlines() if line.strip()]


def check_sanitisation() -> list[str]:
    errors: list[str] = []
    patterns = [(re.compile(pat), why) for pat, why in FORBIDDEN]
    for path in _tracked_files():
        rel = path.relative_to(ROOT).as_posix()
        if path.name in RUNTIME_FILES:
            errors.append(f"{rel}: runtime data file must not be tracked")
            continue
        if path.suffix.lower() not in TEXT_SUFFIXES or not path.exists():
            continue
        for lineno, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            if rel in ("scripts/ci/check.py",) or ".github/" in rel:
                continue  # the patterns themselves live here
            for rx, why in patterns:
                if rx.search(line):
                    errors.append(f"{rel}:{lineno}: {why}")
    return errors


def check_wall_card_script() -> list[str]:
    """Smoke test scripts/wall_card.py: normalises choices, clamps ttl, rejects junk."""
    script = SCRIPTS / "wall_card.py"
    errors: list[str] = []
    payload = {
        "text": "Ответ " * 200,
        "title": "T" * 100,
        "icon": "🍳",
        "ttl": 99999,
        "choices": "Да; Нет => нет совсем | Ничего",
    }
    b64 = base64.b64encode(json.dumps(payload, ensure_ascii=False).encode()).decode()
    with tempfile.TemporaryDirectory() as tmp:
        out = pathlib.Path(tmp) / "wall_card.json"
        res = sh(sys.executable, str(script), b64, "--out", str(out))
        if res.returncode != 0 or not out.exists():
            return [f"wall_card.py failed on a valid payload: {(res.stderr or res.stdout).strip()[:160]}"]
        card = json.loads(out.read_text(encoding="utf-8"))
        if len(card.get("choices", [])) != 3:
            errors.append(f"wall_card.py: expected 3 choices from a delimited string, got {len(card.get('choices', []))}")
        if card["choices"] and card["choices"][1] != {"label": "Нет", "prompt": "нет совсем"}:
            errors.append(f"wall_card.py: 'label => prompt' not split as expected: {card['choices'][1]}")
        if card.get("ttl") != 1800:
            errors.append(f"wall_card.py: ttl not clamped to 1800: {card.get('ttl')}")
        if len(card.get("text", "")) > 600:
            errors.append("wall_card.py: text not clipped to 600")
        bad = sh(sys.executable, str(script), "!!!not-base64!!!", "--out", str(pathlib.Path(tmp) / "bad.json"))
        if bad.returncode == 0:
            errors.append("wall_card.py: garbage payload should fail (non-zero exit)")
    return errors


def check_announce_script() -> list[str]:
    """Smoke test scripts/announce.py: normalises chime/category, clips text, rejects junk."""
    script = SCRIPTS / "announce.py"
    errors: list[str] = []
    payload = {
        "text": "Тест " * 200,
        "chime": "bogus",
        "category": "C" * 40,
        "ts": 1700000000000,
    }
    b64 = base64.b64encode(json.dumps(payload, ensure_ascii=False).encode()).decode()
    with tempfile.TemporaryDirectory() as tmp:
        out = pathlib.Path(tmp) / "announce.json"
        res = sh(sys.executable, str(script), b64, "--out", str(out))
        if res.returncode != 0 or not out.exists():
            return [f"announce.py failed on a valid payload: {(res.stderr or res.stdout).strip()[:160]}"]
        ann = json.loads(out.read_text(encoding="utf-8"))
        if ann.get("chime") != "up":
            errors.append(f"announce.py: bogus chime should normalize to up, got {ann.get('chime')}")
        if len(ann.get("category", "")) > 24:
            errors.append("announce.py: category not clipped to 24")
        if len(ann.get("text", "")) > 400:
            errors.append("announce.py: text not clipped to 400")
        if ann.get("ts") != 1700000000000:
            errors.append(f"announce.py: ts not preserved: {ann.get('ts')}")
        bad = sh(sys.executable, str(script), "!!!not-base64!!!", "--out", str(pathlib.Path(tmp) / "bad.json"))
        if bad.returncode == 0:
            errors.append("announce.py: garbage payload should fail (non-zero exit)")
    return errors


def check_ux_kit() -> list[str]:
    """Feel & sound kit (fx.js/fx.css) and responsive page hooks."""
    errors: list[str] = []
    fxjs = WWW / "fx.js"
    fxcss = WWW / "fx.css"
    if not fxjs.is_file():
        errors.append("www/fx.js: missing")
    if not fxcss.is_file():
        errors.append("www/fx.css: missing")
    if fxjs.is_file():
        body = fxjs.read_text(encoding="utf-8")
        for needle, why in [
            ("FX.tap", "FX.tap export missing"),
            ("FX.done", "FX.done export missing"),
            ("FX.setQuiet", "FX.setQuiet export missing"),
            ("kw_fx", "kw_fx localStorage key missing"),
            ("fx-ripple", "fx-ripple ripple helper missing"),
        ]:
            if needle not in body:
                errors.append(f"www/fx.js: {why}")
    if fxcss.is_file():
        css_body = fxcss.read_text(encoding="utf-8")
        if "fx-ripple" not in css_body:
            errors.append("www/fx.css: fx-ripple keyframes missing")
    pages = ("wall.html", "cook.html", "scan.html", "recount.html", "map.html", "storage.html", "kitchen.html")
    for name in pages:
        path = WWW / name
        if not path.is_file():
            errors.append(f"www/{name}: missing")
            continue
        text = path.read_text(encoding="utf-8")
        if 'fx.js?v=' not in text:
            errors.append(f"www/{name}: fx.js cache-buster link missing")
        if 'fx.css?v=' not in text:
            errors.append(f"www/{name}: fx.css cache-buster link missing")
        if 'name="viewport"' not in text:
            errors.append(f"www/{name}: viewport meta missing")
    wall = WWW / "wall.html"
    if wall.is_file() and 'id="btnFx"' not in wall.read_text(encoding="utf-8"):
        errors.append('www/wall.html: id="btnFx" missing')
    mascot = WWW / "mascot.js"
    if mascot.is_file() and "cheer" not in mascot.read_text(encoding="utf-8"):
        errors.append("www/mascot.js: cheer helper missing")
    return errors


def check_storage_plan() -> list[str]:
    """Scanner "where to put" map renders the kitchen storage plan (kitchen.json) with generated art."""
    errors: list[str] = []
    plan = WWW / "plan"
    for name in ("fridge", "freezer", "cabinet", "pantry", "pantry_floor", "above_fridge"):
        art = plan / f"{name}.webp"
        if not art.is_file():
            errors.append(f"www/plan/{name}.webp: missing")
        elif art.stat().st_size > 200 * 1024:
            errors.append(f"www/plan/{name}.webp: larger than 200 KB ({art.stat().st_size})")
    scan = WWW / "scan.html"
    if scan.is_file():
        body = scan.read_text(encoding="utf-8")
        for needle, why in [
            ("kitchen.json", "scanner does not load kitchen.json (the storage plan)"),
            ("function renderPlan(", "renderPlan() missing"),
            ("plan/' + PLAN_ILL[sec.id] + '.webp", "section art not wired to www/plan/*.webp"),
            ('id="mapchips"', "fallback location chips missing"),
            ('id="mapsub"', "map subtitle missing"),
        ]:
            if needle not in body:
                errors.append(f"www/scan.html: {why}")
        for gone in ('data-loc="4"><rect x="10"', 'viewBox="0 0 360 500"'):
            if gone in body:
                errors.append("www/scan.html: hand-drawn abstract map is back")
        if '13:"Над холодильником"' not in body:
            errors.append("www/scan.html: location 13 (Над холодильником) missing from LOCS")
        if "newUnit = 2; // new products start as pieces" not in body:
            errors.append("www/scan.html: new products must start in pieces, not in the OFF unit")
    for name, needle in (("storage.html", "id:13"), ("kitchen.html", "id:13")):
        page = WWW / name
        if page.is_file() and needle not in page.read_text(encoding="utf-8"):
            errors.append(f"www/{name}: location 13 missing from LOCS")
    stock_add = ROOT / "scripts" / "stock_add.py"
    if stock_add.is_file() and "allocate_in_plan" not in stock_add.read_text(encoding="utf-8"):
        errors.append("scripts/stock_add.py: allocate_in_plan missing (new stock would not reach the plan)")
    return errors


def check_mascot_files() -> list[str]:
    """Shared mascot assets and page hooks."""
    errors: list[str] = []
    css = WWW / "mascot.css"
    js = WWW / "mascot.js"
    if not css.is_file():
        errors.append("www/mascot.css: missing")
    if not js.is_file():
        errors.append("www/mascot.js: missing")
    if js.is_file():
        body = js.read_text(encoding="utf-8")
        for needle, why in [
            ("window.Mascot", "window.Mascot export missing"),
            ("mount: mount", "Mascot.mount export missing"),
            ("kw_mascot_pos", "mascot position localStorage key missing"),
            ('id="m-visor"', "mascot visor part missing"),
            ('id="m-mouth"', "mascot mouth part missing"),
            ("SPRITES", "sprite strips manifest missing"),
            ("m-sprite", "sprite layer missing"),
            ("m-strip", "sprite strip inner layer missing"),
            ("m-shadow", "mascot static shadow layer missing"),
            ("translateX(", "sprite frame stepping via transform missing"),
            ("mascot/idle.webp", "idle sprite strip not referenced"),
            ("classList.toggle(\"flip\"", "mascot facing flip missing"),
            ("setTalk", "sprite lip-sync setTalk API missing"),
            ("errUntil", "error flash guard (errUntil) missing"),
        ]:
            if needle not in body:
                errors.append(f"www/mascot.js: {why}")
        if js.is_file() and "new Image" not in body and "ensureSprite" not in body:
            errors.append("www/mascot.js: sprite preload/fallback (new Image or ensureSprite) missing")
        if "requestAnimationFrame" in body:
            errors.append("www/mascot.js: sprite animation must use timers, not a 60 fps requestAnimationFrame loop")
    if not (WWW / "mascot" / "idle.webp").is_file():
        errors.append("www/mascot/idle.webp: sprite strip missing")
    for strip in ("idle", "listening", "thinking", "responding", "error", "happy", "sleepy", "drag"):
        if not (WWW / "mascot" / f"{strip}.webp").is_file():
            errors.append(f"www/mascot/{strip}.webp: sprite strip missing")
    if js.is_file():
        js_body = js.read_text(encoding="utf-8")
        for strip in ("listening", "thinking", "responding", "error", "happy", "sleepy", "drag"):
            if f"mascot/{strip}.webp" not in js_body:
                errors.append(f"www/mascot.js: {strip} strip not in SPRITES")
    if css.is_file():
        css_body = css.read_text(encoding="utf-8")
        for needle, why in [
            ("st-listening", "mascot listening state class missing"),
            ("#mascot.lip", "mascot lip-sync CSS class missing"),
            ("transition:none !important", "global transition kill missing (KS WebView never advances CSS transitions)"),
            ("#m-strip", "sprite strip element styles missing"),
            ("#m-shadow", "static mascot shadow layer missing"),
            ("overflow:hidden", "#m-sprite clipping (overflow:hidden) missing"),
        ]:
            if needle not in css_body:
                errors.append(f"www/mascot.css: {why}")
    for name in ("cook.html", "scan.html", "recount.html"):
        path = WWW / name
        if not path.is_file():
            errors.append(f"www/{name}: missing")
            continue
        text = path.read_text(encoding="utf-8")
        if 'href="mascot.css' not in text:
            errors.append(f"www/{name}: mascot.css link missing")
        if 'src="mascot.js' not in text:
            errors.append(f"www/{name}: mascot.js script missing")
    return errors


def check_fridge_pick_script() -> list[str]:
    """Smoke test scripts/fridge_pick.py: fresh picks first, full rotation, no immediate repeat, gap."""
    script = SCRIPTS / "fridge_pick.py"
    errors: list[str] = []
    items = [
        {"key": "a", "text": "A text"},
        {"key": "b", "text": "B text", "ttl_hours": 72},
        {"key": "c", "text": "C text"},
    ]
    now = 1797887000000
    with tempfile.TemporaryDirectory() as tmp:
        store = pathlib.Path(tmp) / "seen.json"

        def call(offset_min: int = 0, gap: float = 0) -> dict:
            payload = {"now": now + int(offset_min * 60000), "min_gap_minutes": gap,
                       "default_ttl_hours": 24, "items": items}
            b64 = base64.b64encode(json.dumps(payload, ensure_ascii=False).encode()).decode()
            res = sh(sys.executable, str(script), b64, "--out", str(store))
            out = (res.stdout or "").strip().splitlines()
            return json.loads(out[-1]) if out else {}

        first = [call(i) for i in range(4)]
        keys = [r.get("key") for r in first]
        if keys[:3] != ["a", "b", "c"]:
            errors.append(f"fridge_pick.py: expected the first rotation a,b,c, got {keys}")
        if first[0].get("fresh") is not True or first[3].get("fresh") is not False:
            errors.append("fridge_pick.py: fresh flag wrong (first true, wrapped false)")
        if keys[3] == keys[2]:
            errors.append("fridge_pick.py: wrapped pick repeated the previous item")
        if call(4, 10).get("reason") != "gap":
            errors.append("fridge_pick.py: min_gap_minutes not enforced")
        empty = {"now": now + 999000, "items": []}
        b64 = base64.b64encode(json.dumps(empty).encode()).decode()
        res = sh(sys.executable, str(script), b64, "--out", str(pathlib.Path(tmp) / "e.json"))
        if "empty" not in (res.stdout or ""):
            errors.append("fridge_pick.py: empty candidate list should answer reason empty")
    if not (PACKAGES / "kitchen_fridge_queue.yaml").is_file():
        errors.append("packages/kitchen_fridge_queue.yaml: missing")
    return errors


def check_wall_page() -> list[str]:
    """Cheap invariants of www/wall.html (no browser needed)."""
    errors: list[str] = []
    page = (WWW / "wall.html").read_text(encoding="utf-8")
    for needle, why in [
        ('const WALL_VER = "', "WALL_VER marker missing"),
        ('id="card"', "answer card overlay missing"),
        ('id="announce"', "announce overlay missing"),
        ('id="nav"', "bottom nav missing"),
        ('id="scr-help"', "help screen missing"),
        ('id="btnHelp"', "help header button missing"),
        ('mascotTipsTick', "mascot tips missing"),
        ('id="pillVoice"', "voice status pill missing"),
        ('id="pillGuest"', "guest mode pill missing"),
        ("kitchen_wall_guest", "guest mode entity marker missing"),
        ("kitchen_wall_guest_until", "guest mode until entity marker missing"),
        ("data-q=", "tappable help rows missing"),
        ('id="help-note"', "help tap hint missing"),
        ('href="mascot.css', "mascot.css link missing"),
        ('src="mascot.js', "mascot.js script missing"),
        ("function resolveMascotState", "resolveMascotState helper missing"),
        ("Mascot.mount", "Mascot.mount call missing"),
        ("transition:none !important", "global transition kill missing (KS WebView never advances CSS transitions)"),
        ("kwCardIn", "card reveal keyframes missing"),
        ('id="m-bubble"', "mascot speech bubble layer missing"),
        ("function mascotSay", "mascotSay helper missing"),
        ("function fetchAnnounce", "fetchAnnounce helper missing"),
        ("announce.json", "announce.json fetch missing"),
        ("function mascotTips", "mascotTips helper missing"),
        ("function bubblePlace", "bubblePlace helper missing"),
        ("kwPop", "bubble pop keyframes missing"),
        ("function mascotLip", "mascotLip lip-sync helper missing"),
        ("function mascotLipStop", "mascotLipStop helper missing"),
        ("Mascot.setTalk", "sprite lip-sync Mascot.setTalk call missing"),
        ("getActiveUser", "Kiosk Satellite getActiveUser wiring missing"),
        ("kiosksatellite:active-user", "Kiosk Satellite active-user event missing"),
        ('id="ksUserChip"', "KS active user header chip missing"),
        ('id="idle-greet"', "idle screen greeting missing"),
        ('id="lampCard"', "living-room lamp tile missing"),
        ("light.living_room_light", "lamp entity marker missing"),
        ('id="lampFx"', "lamp effects sheet missing"),
        ("effect_list", "lamp effect_list read missing"),
        ("color_temp_kelvin", "lamp colour temperature call missing"),
        ("brightness_pct", "lamp brightness call missing"),
        ("rgb_color", "lamp rgb call missing"),
        ("lampInit", "lamp init missing"),
        ("kitchen_wall_active_user", "ESPHome active-user select fallback missing"),
    ]:
        if needle not in page:
            errors.append(f"www/wall.html: {why}")
    guest_pkg = PACKAGES / "kitchen_wall_guest.yaml"
    if not guest_pkg.is_file():
        errors.append("packages/kitchen_wall_guest.yaml: missing")
    ver = re.search(r'const WALL_VER = "([^"]+)"', page)
    if not ver:
        errors.append("www/wall.html: WALL_VER value not found")
    if 'wall-token.txt' not in page:
        errors.append("www/wall.html: wall-token.txt fetch missing")
    return errors


def check_recipes_sync() -> list[str]:
    """Obsidian recipe sync: parser + sync tool exist and keep their key contracts."""
    errors: list[str] = []
    for name, needles in (
        ("scripts/obsidian_recipes.py", ("def parse_dir", "def parse_recipe_file", "def merge_keys", "title_key", "Технические")),
        ("scripts/sync_recipes.py", ("def merge", "def upload_b64", "build_kitchen_match", "recipes.json")),
    ):
        path = ROOT / name
        if not path.is_file():
            errors.append(f"{name}: missing")
            continue
        body = path.read_text(encoding="utf-8")
        for needle in needles:
            if needle not in body:
                errors.append(f"{name}: {needle} missing")
    errors.extend(_check_cooklang_annotations())
    return errors


def _check_cooklang_annotations() -> list[str]:
    """Optional inline step annotations: parser output + cook.html wiring."""
    errors: list[str] = []
    cook = (WWW / "cook.html").read_text(encoding="utf-8")
    for needle in ("cookSec", "cookCw", "r.stm", "r.sec", "recipeStepTimers", "cwchip", "2026-12-24-f"):
        if needle not in cook:
            errors.append(f"www/cook.html: {needle} missing (cooklang annotations)")
    sys.path.insert(0, str(SCRIPTS))
    try:
        import obsidian_recipes as orp  # type: ignore
    except ImportError as exc:
        return [f"scripts/obsidian_recipes.py: import failed: {exc}"]
    annotated = """---
servings: 2
tags: [recipe]
---
# Annot test

## Ингредиенты
- мука – 100 г

## Приготовление
==Соус==
1. Тушить ~соус{10%мин} на медленном огне на #сковорода{}
"""
    plain = """---
servings: 2
tags: [recipe]
---
# Plain test

## Ингредиенты
- соль – 1 ч. л.

## Приготовление
1. Довести воду до кипения и посолить
"""

    def _parse(note: str) -> dict:
        with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8") as fh:
            fh.write(note)
            path = pathlib.Path(fh.name)
        try:
            r = orp.parse_recipe_file(path)
        finally:
            path.unlink(missing_ok=True)
        if not r:
            raise ValueError("parse returned None")
        return r

    try:
        r = _parse(annotated)
        if r.get("st") != ["Тушить на медленном огне"]:
            errors.append(f"cooklang: st text wrong: {r.get('st')!r}")
        stm = r.get("stm")
        if not stm or stm[0] != [{"n": "соус", "s": 600}]:
            errors.append(f"cooklang: stm wrong: {stm!r}")
        if r.get("cw") != [["сковорода"]]:
            errors.append(f"cooklang: cw wrong: {r.get('cw')!r}")
        if r.get("sec") != ["Соус"]:
            errors.append(f"cooklang: sec wrong: {r.get('sec')!r}")
        p = _parse(plain)
        for key in ("stm", "cw", "sec"):
            if key in p:
                errors.append(f"cooklang: plain recipe must not have {key!r}")
    except Exception as exc:  # noqa: BLE001
        errors.append(f"cooklang: parser test failed: {exc}")
    finally:
        if str(SCRIPTS) in sys.path:
            sys.path.remove(str(SCRIPTS))
    return errors


def check_state_memory() -> list[str]:
    """Door-open state on the wall + page memory (scan bag/draft, cooking phase, recount draft)."""
    errors: list[str] = []
    wall = (WWW / "wall.html").read_text(encoding="utf-8")
    for needle in ('id="pillDoor"', "function renderDoorPill", "renderDoorPill();"):
        if needle not in wall:
            errors.append(f"www/wall.html: {needle} missing")
    if "if (on && !_fridgeDoorOn) fridgeTipShow();" in wall:
        errors.append("www/wall.html: local fridge tip on door open is back (duplicates the HA announcement)")
    for needle in ("fridgeAutoScan", "scan.html?from=fridge"):
        if needle not in wall:
            errors.append(f"www/wall.html: {needle} missing (fridge auto-scan)")
    for name, needles in (
        ("scan.html", ("kw_scan_state", "kw_scan_draft", "function restoreScanState", "fridgeStrip", "fridge.json")),
        ("cook.html", ("kw_cook_state", "function cookSaved", "s.steps")),
        ("recount.html", ("kw_recount_draft", "function applyRecountDraft")),
    ):
        body = (WWW / name).read_text(encoding="utf-8")
        for needle in needles:
            if needle not in body:
                errors.append(f"www/{name}: {needle} missing (page state would be lost on navigation)")
    queue = ROOT / "packages" / "kitchen_fridge_queue.yaml"
    if queue.is_file():
        qb = queue.read_text(encoding="utf-8")
        if "Скажи «Hey Franky» и спроси меня голосом" in qb:
            errors.append("packages/kitchen_fridge_queue.yaml: UI instruction tips are back in the fridge pool")
        if "fridge_last_phrase" not in qb:
            errors.append("packages/kitchen_fridge_queue.yaml: fridge_last_phrase guard missing")
        if "'key': 'hungry:'" not in qb:
            errors.append("packages/kitchen_fridge_queue.yaml: many-opens candidate missing")
    if not (SCRIPTS / "fridge_state.py").is_file():
        errors.append("scripts/fridge_state.py: missing")
    if not (PACKAGES / "kitchen_wall_scan.yaml").is_file():
        errors.append("packages/kitchen_wall_scan.yaml: missing")
    return errors


def check_fed_clears_reminders() -> list[str]:
    """After «Покормили», feeding reminder tags/note/pill hide until the fed flag clears."""
    errors: list[str] = []
    wall = (WWW / "wall.html").read_text(encoding="utf-8")
    for needle in (
        "const fedRemHide = !!SNAP.fed",
        "tags.hidden = fedRemHide",
        "phaseSlot.hidden = fedRemHide",
        "noteEl.hidden = fedRemHide",
        "pf.hidden = fedRemHide",
        "gab-pill-fed",
        "#scr-baby #gab-tags[hidden]",
        "#scr-baby #gab-phase-slot[hidden]",
        "#scr-baby #gab-note[hidden]",
        "#scr-baby #gab-pill-fed[hidden]",
    ):
        if needle not in wall:
            errors.append(f"www/wall.html: {needle} missing (fed clears reminders)")
    start = wall.find("const fedRemHide = !!SNAP.fed")
    end = wall.find('const ps = $("#gab-pill-sleep")', start)
    if start < 0 or end < 0:
        errors.append("www/wall.html: could not extract fedRemHide block from renderBaby")
        return errors
    snippet = textwrap.indent(wall[start:end].strip(), "  ")
    node = shutil.which("node")
    if not node:
        return errors
    js = (
        """
let SNAP = { fed: false };
const dom = {
  "#gab-note": { hidden: false },
  "#gab-pill-fed": {
    hidden: false,
    classList: { toggle(cls, on) { if (cls === "on") this.on = on; }, on: false },
  },
};
function $(sel) { return dom[sel] || null; }
function assert(cond, msg){ if(!cond) throw new Error(msg); }
function runFedRemHide(tags, phaseSlot) {
"""
        + snippet
        + """
}
function resetRem(){ return { hidden: false }; }
let tags = resetRem();
let phaseSlot = resetRem();
SNAP.fed = true;
runFedRemHide(tags, phaseSlot);
assert(tags.hidden && phaseSlot.hidden && dom["#gab-note"].hidden && dom["#gab-pill-fed"].hidden, "fed hides reminders");
assert(!dom["#gab-pill-fed"].classList.on, "fed hides pill not on");
tags = resetRem();
phaseSlot = resetRem();
dom["#gab-note"].hidden = false;
dom["#gab-pill-fed"].hidden = false;
dom["#gab-pill-fed"].classList.on = false;
SNAP.fed = false;
runFedRemHide(tags, phaseSlot);
assert(!tags.hidden && !phaseSlot.hidden && !dom["#gab-note"].hidden && !dom["#gab-pill-fed"].hidden, "unfed shows reminders");
"""
    )
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as fh:
        fh.write(js)
        tmp = fh.name
    try:
        res = sh(node, tmp)
        if res.returncode != 0:
            msg = (res.stderr or res.stdout or "fedRemHide test failed").strip().splitlines()
            errors.append(f"fedRemHide: {msg[-1] if msg else 'failed'}")
    finally:
        os.unlink(tmp)
    readme = ROOT / "README.md"
    if readme.is_file() and "are hidden until the fed flag is cleared" not in readme.read_text(encoding="utf-8"):
        errors.append("README.md: fed-clears-reminders note missing")
    return errors


def check_plan_binding() -> list[str]:
    """Baby lines on the wall and in the fridge pool come from the feeding plan sensors, never from
    the static age tip / baby.json snapshot."""
    errors: list[str] = []
    wall = (WWW / "wall.html").read_text(encoding="utf-8")
    if "const f = SNAP.feeding || (B0 && B0.feeding) || {};" not in wall:
        errors.append("www/wall.html: Baby screen prefers baby.json over the live plan sensor again")
    for needle in ("_allergenDays", 'dish: a.dish || ""'):
        if needle not in wall:
            errors.append(f"www/wall.html: {needle} missing")
    queue = (ROOT / "packages" / "kitchen_fridge_queue.yaml").read_text(encoding="utf-8")
    if "state_attr('sensor.baby_age_text', 'tip')" in queue:
        errors.append("packages/kitchen_fridge_queue.yaml: the stale age tip is back in the fridge pool")
    if "sensor.baby_dress_tip" in queue:
        errors.append("packages/kitchen_fridge_queue.yaml: dress tip is not part of the feeding plan")
    for needle in ("sensor.baby_feeding_today", "state_attr(pf, 'allergen')", "'dish'", "event_today"):
        if needle not in queue:
            errors.append(f"packages/kitchen_fridge_queue.yaml: plan field {needle} missing")
    return errors


def check_cook_cuisine() -> list[str]:
    """Cuisine filter on the cook page + cuisine emitted from the Obsidian recipes."""
    errors: list[str] = []
    cook = (WWW / "cook.html").read_text(encoding="utf-8")
    for needle in ("function cuisines()", 'id="cuichips"', "data-cui=", "state.cui",
                   "r.cu !== state.cui", "function listFiltered", 'id="fltsheet"', "function openFilters",
                   "function updateListRows"):
        if needle not in cook:
            errors.append(f"www/cook.html: {needle} missing (cuisine filter)")
    ob = (SCRIPTS / "obsidian_recipes.py").read_text(encoding="utf-8")
    for needle in ("CUISINE_MAP", "CUISINE_TAG_MAP", 'out["cu"]', 'fm.get("cuisine")'):
        if needle not in ob:
            errors.append(f"scripts/obsidian_recipes.py: {needle} missing (cuisine field)")
    return errors


def check_cook_log() -> list[str]:
    """Cooking session journal: cook.html ends a session into a webhook, HA stores jsonl + photos,
    the vault sync turns it into 03-Knowledge/Food/Cooking log.md."""
    errors: list[str] = []
    cook = (WWW / "cook.html").read_text(encoding="utf-8")
    for needle in ("kw_cook_log", "kw_cook_session", "function finishCook", "function openCookLog",
                   "clPhotoInp", "function enoughTime", "function clDownscale", "function renderLog",
                   "cookLogCoverBtn", "id=\"clCover\"", "id=\"clStoreBtn\"", "id=\"clStoreName\"",
                   "id=\"clStoreExp\"", "STOCK_ADD_WH = '/api/webhook/kitchen_stock_2065f8aed248'",
                   "function clAddToStock", "function clIsoPlus"):
        if needle not in cook:
            errors.append(f"www/cook.html: {needle} missing (cooking journal)")
    m = re.search(r"CL_WEBHOOK = '/api/webhook/([a-z0-9_]+)'", cook)
    if not m:
        errors.append("www/cook.html: journal webhook id missing")
    pkg = ROOT / "packages" / "kitchen_cook_log.yaml"
    if not pkg.is_file():
        errors.append("packages/kitchen_cook_log.yaml: missing")
    else:
        ptext = pkg.read_text(encoding="utf-8")
        if m and f"webhook_id: {m.group(1)}" not in ptext:
            errors.append("packages/kitchen_cook_log.yaml: webhook_id does not match cook.html")
        if "kitchen_cook_log_add" not in ptext:
            errors.append("packages/kitchen_cook_log.yaml: shell_command action missing")
        if "base64_encode" not in ptext:
            errors.append("packages/kitchen_cook_log.yaml: base64 text arguments missing")
    spkg = ROOT / "packages" / "kitchen_stock.yaml"
    if spkg.is_file() and "webhook_id: kitchen_stock_2065f8aed248" not in spkg.read_text(encoding="utf-8"):
        errors.append("packages/kitchen_stock.yaml: stock webhook id for cook result missing")
    script = ROOT / "scripts" / "cook_log.py"
    if not script.is_file():
        errors.append("scripts/cook_log.py: missing")
    else:
        import tempfile as _tf
        with _tf.TemporaryDirectory() as td:
            env = dict(os.environ, COOK_LOG_OUT=td + "/log.jsonl", COOK_LOG_PHOTOS=td + "/photos", COOK_LOG_IMG=td + "/img")
            def b64(x):
                return base64.b64encode(x.encode("utf-8")).decode()
            photo = base64.b64encode(b"\xff\xd8fakejpg").decode()
            args = ["101", "grechka", b64("Гречка"), "1797950000", "24", "6", "1", "5", b64("больше соли"), b64("мало масла"), "1", ""]
            run = lambda *cmd: subprocess.run([sys.executable, str(script), *cmd], env=env, capture_output=True, text=True, timeout=60)
            r1 = run(*args)
            if r1.returncode != 0:
                errors.append(f"scripts/cook_log.py: first upsert failed: {(r1.stdout or '')[:120]} {(r1.stderr or '')[:120]}")
            args2 = list(args); args2[10] = "0"; args2[11] = photo; args2.append("1")  # later photo + cover, same id
            r2 = run(*args2)
            if r2.returncode != 0:
                errors.append(f"scripts/cook_log.py: photo upsert failed: {(r2.stderr or '')[:120]}")
            try:
                lines = [json.loads(x) for x in open(td + "/log.jsonl", encoding="utf-8") if x.strip()]
            except Exception as e:  # noqa: BLE001
                lines = []
                errors.append(f"scripts/cook_log.py: unreadable jsonl: {e}")
            if len(lines) != 1:
                errors.append(f"scripts/cook_log.py: upsert by id broken (lines={len(lines)})")
            elif lines[0].get("photo") != "1797950000_grechka.jpg" or lines[0].get("pending") is not False:
                errors.append("scripts/cook_log.py: photo/pending not updated on the second call")
            elif lines[0].get("tags") != ["больше соли"] or lines[0].get("rating") != 5:
                errors.append("scripts/cook_log.py: tags/rating decoded wrong")
            if not os.path.isfile(td + "/photos/1797950000_grechka.jpg"):
                errors.append("scripts/cook_log.py: photo file not written")
            if not os.path.isfile(td + "/img/grechka.jpg"):
                errors.append("scripts/cook_log.py: cover image not written to img/<slug>.jpg")
            if lines and lines[0].get("cover") is not True:
                errors.append("scripts/cook_log.py: cover flag not stored")
    sync = ROOT / "scripts" / "sync_cook_log.py"
    if not sync.is_file():
        errors.append("scripts/sync_cook_log.py: missing")
    else:
        st = sync.read_text(encoding="utf-8")
        for needle in ("cook_log.jsonl", "Cooking log.md", "cook_photos"):
            if needle not in st:
                errors.append(f"scripts/sync_cook_log.py: {needle} missing")
    return errors


def check_lamp_extras() -> list[str]:
    """Living-room lamp extras: editable favourites, idle chip, night helper package, upper-left cabinet."""
    errors: list[str] = []
    wall = (WWW / "wall.html").read_text(encoding="utf-8")
    for needle in ("kw_lamp_fav", "lamp-fx-star", "function lampFavList", "lampFavToggle"):
        if needle not in wall:
            errors.append(f"www/wall.html: {needle} missing (lamp favourites)")
    if "lampOnNow()) {" not in wall and "if (lampOnNow())" not in wall:
        errors.append("www/wall.html: idle lamp chip missing")
    pkg = ROOT / "packages" / "kitchen_living_room_lamp.yaml"
    if not pkg.is_file():
        errors.append("packages/kitchen_living_room_lamp.yaml: missing")
    else:
        t = pkg.read_text(encoding="utf-8")
        for needle in ("living_room_lamp_night", "light.living_room_light", "brightness_pct: 12", "after: \"23:00:00\""):
            if needle not in t:
                errors.append(f"packages/kitchen_living_room_lamp.yaml: {needle} missing")
    for name, needle in (("scan.html", '14:"Верхний шкаф · левый"'), ("storage.html", "id:14"),
                         ("kitchen.html", 'id:14,name:"Верхний шкаф · левый"')):
        if needle not in (WWW / name).read_text(encoding="utf-8"):
            errors.append(f"www/{name}: {needle} missing (upper-left cabinet location)")
    return errors


def check_media_synth() -> list[str]:
    """Old-school synth media screen: structure, data sources and controls."""
    errors: list[str] = []
    wall = (WWW / "wall.html").read_text(encoding="utf-8")
    for needle in ('id="scr-media"', 'data-scr="media"', "function renderMedia", "function medInit",
                   "MED_SRC", "input_select.living_room_scene", "script.assist_tv_living_spotify",
                   "MED_LAMP_ENT", "media_position_updated_at", "syn-grid", "@keyframes synEq"):
        if needle not in wall:
            errors.append(f"www/wall.html: {needle} missing (synth media screen)")
    for ent in ("media_player.living_room_televizor", "media_player.music_frame", "media_player.xboxone",
                "light.living_room_light"):
        if ent not in wall:
            errors.append(f"www/wall.html: media source entity {ent} missing")
    if "renderMedia();" not in wall:
        errors.append("www/wall.html: renderMedia never called")
    return errors


def check_wall_camera_box() -> list[str]:
    """Kitchen screen camera box (always-on mini preview) + simple scan actions (add / remove / open)."""
    errors: list[str] = []
    wall = (WWW / "wall.html").read_text(encoding="utf-8")
    for needle in ('id="nwCam"', 'id="nwCamVid"', 'id="nwCamMsg"', "kitchen camera box",
                   "function wanted()", "BarcodeDetector", 'scan.html?code=', '&live=1', "window.__nwCamSync"):
        if needle not in wall:
            errors.append(f"www/wall.html: {needle} missing (kitchen camera box)")
    if '__nwCamSync' not in wall.split("function show(scr", 1)[-1][:1200]:
        errors.append("www/wall.html: show() must call the camera box sync hook")
    scan = (WWW / "scan.html").read_text(encoding="utf-8")
    hero = scan.split('<div class="heroRow" id="heroRow">', 1)
    if len(hero) < 2:
        errors.append("www/scan.html: heroRow missing")
    else:
        block = hero[1].split("</div>", 1)[0]
        for bid in ('id="actAddPrimary"', 'id="actAdd"', 'id="actEat"', 'id="actOpen"'):
            if bid not in block:
                errors.append(f"www/scan.html: {bid} must sit in heroRow (add / remove / open trio)")
    for needle in ("pendingScanCode", "params.get('code')", "pendingScanLive", "pendingScanLive) startLive()",
                   "'− Убрать '", "'＋ Добавить '"):
        if needle not in scan:
            errors.append(f"www/scan.html: {needle} missing (deep link code/live + simple action labels)")
    return errors


def check_recipe_full_steps() -> list[str]:
    """Parser keeps steps from every method section and expands nested numbered sub-steps."""
    errors: list[str] = []
    sys.path.insert(0, str(SCRIPTS))
    try:
        import obsidian_recipes as orp  # type: ignore
    except ImportError as exc:
        return [f"scripts/obsidian_recipes.py: import failed: {exc}"]
    note = """---
servings: 2
tags: [recipe]
---
# Full steps test

## Ингредиенты
- молоко – 1 л

## Air Fryer Instructions:
1. Разогреть до 200 C.
2. Жарить 20 минут.

## Сборка (Zero Dish Method):
### 1) Соус
1. Смешать йогурт.
2. Посолить.

### 2) Подача
- Полить соусом.
"""
    def _parse(text: str) -> dict:
        with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8") as fh:
            fh.write(text)
            path = pathlib.Path(fh.name)
        try:
            r = orp.parse_recipe_file(path)
        finally:
            path.unlink(missing_ok=True)
        if not r:
            raise ValueError("parse returned None")
        return r
    try:
        r = _parse(note)
        st = r.get("st") or []
        if len(st) < 5:
            errors.append(f"recipe steps: multi-section method lost steps: {st!r}")
        joined = " | ".join(st)
        for needle in ("Разогреть до 200 C", "Смешать йогурт", "Посолить"):
            if needle not in joined:
                errors.append(f"recipe steps: {needle!r} missing from parsed steps")
    except Exception as exc:  # noqa: BLE001
        errors.append(f"recipe steps: parser test failed: {exc}")
    finally:
        if str(SCRIPTS) in sys.path:
            sys.path.remove(str(SCRIPTS))
    return errors


def check_cook_precook() -> list[str]:
    """Pre-cook ingredient check card: servings + yes/no have/not, agree to start."""
    errors: list[str] = []
    cook = (WWW / "cook.html").read_text(encoding="utf-8")
    for needle in ('id="precook"', 'id="pcIng"', 'id="pcGo"', 'id="pcMinus"', 'id="pcPlus"',
                   "function renderPreCook", "function openPreCook", "function pcFlags",
                   "document.getElementById('startCook').onclick = ()=>openPreCook();",
                   "haveflag have", "haveflag miss", "✓ есть", "✗ нет"):
        if needle not in cook:
            errors.append(f"www/cook.html: {needle} missing (pre-cook check card)")
    pc_go = cook.split("document.getElementById('pcGo').onclick", 1)
    if len(pc_go) < 2 or "startCook()" not in pc_go[1][:200]:
        errors.append("www/cook.html: pcGo must start cooking only after the check card")
    return errors


def check_match_flags() -> list[str]:
    """match.json emits per-ingredient have/not flags + multilingual vegetable families."""
    errors: list[str] = []
    bm = (SCRIPTS / "build_match.py").read_text(encoding="utf-8")
    for needle in ('"f":', "flags", "cauliflower", "broccoli", "cucumber", "zucchini", "eggplant",
                   "tsvetnaya kapusta", "kvetak", "cuketa", "lilek", "hrasek", "fazole", "mrkev"):
        if needle not in bm:
            errors.append(f"scripts/build_match.py: {needle} missing (per-ingredient flags / multilingual veg)")
    return errors


def check_live_refresh() -> list[str]:
    """wall.html and cook.html pick up newly added recipes without a manual reload."""
    errors: list[str] = []
    wall = (WWW / "wall.html").read_text(encoding="utf-8")
    for needle in ("function refreshRecipesLight", "setInterval(refreshRecipesLight, 20000)", "_recipesSig"):
        if needle not in wall:
            errors.append(f"www/wall.html: {needle} missing (live recipe refresh)")
    cook = (WWW / "cook.html").read_text(encoding="utf-8")
    for needle in ("function refreshRecipes", "setInterval(refreshRecipes, 20000)", "function recipesSig",
                   "_recipesSig = recipesSig(R)"):
        if needle not in cook:
            errors.append(f"www/cook.html: {needle} missing (live recipe refresh)")
    return errors


def check_version_sync() -> list[str]:
    """WALL_VER, every ?v= in wall.html and the check.py needles must be one version string."""
    sys.path.insert(0, str(SCRIPTS))
    import bump_version  # noqa: PLC0415 - local helper script
    wall = (WWW / "wall.html").read_text(encoding="utf-8")
    check = pathlib.Path(__file__).read_text(encoding="utf-8")
    errors = bump_version.check_sync(wall, check)
    # version.json is per-page: only the "wall" key may reload the wall (scan/cook bumps must not)
    if 'j.wall && j.wall !== WALL_VER' not in wall:
        errors.append("www/wall.html: version poll must compare the per-page wall key (j.wall)")
    if 'j.v && j.v !== WALL_VER' in wall:
        errors.append("www/wall.html: version poll still reloads on the legacy global j.v key")
    if 'function pageVer(' not in wall or 'pageVer("scan")' not in wall:
        errors.append("www/wall.html: pageVer(\"scan\") link helper missing (per-page scan version)")
    if "const PAGE_VERS = { wall: WALL_VER, scan: \"\", cook: \"\" }" not in wall:
        errors.append("www/wall.html: PAGE_VERS map missing")
    return errors


def check_scan_sheet_compact() -> list[str]:
    """The scanned-product sheet: one strong status line first, compact blocks, no duplicated stock text."""
    errors: list[str] = []
    scan = (WWW / "scan.html").read_text(encoding="utf-8")
    needles = (
        "compact scan sheet",
        "#stock .shTags .st-pill{margin:0;padding:6px 14px;font-size:15px;font-weight:800",
        "#stock.st-in .shCols{grid-template-columns:1fr 1fr}",
        "#stock .qtyrow{grid-template-columns:46px minmax(84px,130px) 46px",
        "text: 'в запасе: ' + a + ' ' + u + due",
        "due = ' · до ' + fmtDue(st.due);",
        "#stock #sheetHero{width:44px;height:44px;border-radius:11px}",
        "/* 2027-01-02: sheet polish", "#stock .newhint", "id=\"newHint\"",
        "#stock #heroRow .btn.primary.hero{grid-column:1/-1;min-height:64px",
    )
    for needle in needles:
        if needle not in scan:
            errors.append(f"www/scan.html: {needle!r} missing (compact scan sheet)")
    if "'в запасе: ' + st.a" in scan or "f.push('в запасе: ' + st.a" in scan:
        errors.append("www/scan.html: sheetFactsHtml still repeats the stock amount already shown in the status pill")
    return errors


def check_polling_efficiency() -> list[str]:
    """Wall/cook polling must revalidate with ETag (no full 400 KB JSON every 20 s) and pause while the screen is off."""
    errors: list[str] = []
    wall = (WWW / "wall.html").read_text(encoding="utf-8")
    cook = (WWW / "cook.html").read_text(encoding="utf-8")
    for needle in ("function fetchJsonEtag", "If-None-Match", "function wallSleeping",
                   'data-src="map.html"', 'data-src="storage.html"', "camFailUntil",
                   'if (scr === "map")', 'if (scr === "baby") renderBaby();',
                   "if (wallSleeping()) return;", 'fetchJsonEtag("match.json", "match")',
                   'fetchJsonEtag("recipes.json", "recipes")', "forceRecipes",
                   "if (wallSleeping() || _liveLoading) return;", "finally { _liveLoading = false; }",
                   "fetchWallRecipes", "recipes_wall.json"):
        if needle not in wall:
            errors.append(f"www/wall.html: {needle!r} missing (polling efficiency)")
    if 'recipes.json?ts=' in wall or 'match.json?ts=' in wall:
        errors.append("www/wall.html: old cache-busting recipes/match fetch still present")
    if "function recipeCatalogValues" not in wall or "const _ETAG = {}, _JSON_CACHE = {};" not in wall:
        errors.append("www/wall.html: catalog reuse / ETag json cache helpers missing")
    if wall.find("window.isSecureContext") > wall.find("<style>"):
        errors.append("www/wall.html: LAN->Nabu secure-context redirect should run in <head> before CSS/HTML")
    if "<script>\n/* Audio capture" not in wall:
        errors.append("www/wall.html: early LAN->Nabu redirect must be wrapped in <script> in <head>")
    ui_css = (WWW / "ui.css").read_text(encoding="utf-8") if (WWW / "ui.css").is_file() else ""
    for w in ("500", "600", "700"):
        if f"manrope-{w}-" in ui_css:
            errors.append(f"www/ui.css: weight {w} references a duplicate font file instead of the shared 400 files")
    for needle in ("function fetchJsonEtag", "If-None-Match", "if (document.hidden) return false",
                   "fetchJsonEtag(DATA_URL, 'recipes')", "fetchJsonEtag('/local/kitchen/match.json', 'match')"):
        if needle not in cook:
            errors.append(f"www/cook.html: {needle!r} missing (polling efficiency)")
    if "DATA_URL + '?v=' + Date.now()" in cook:
        errors.append("www/cook.html: old DATA_URL cache-busting poll still present")
    return errors


def check_recipe_variants() -> list[str]:
    """Recipe variations: parser emits variants, cook flow picks one before start, search finds by variant."""
    errors: list[str] = []
    sys.path.insert(0, str(SCRIPTS))
    try:
        import obsidian_recipes as orp  # type: ignore
    except ImportError as exc:
        return [f"scripts/obsidian_recipes.py: import failed: {exc}"]
    note = """---
servings: "4"
total_time: 100 min
tags: [recipe]
---
# Пиканья

## Ингредиенты
- пиканья - 1 кг

## Технология
1. Разогреть духовку.
2. Запекать.

## Вариации
- идея без шагов

### Вариант: в эйр фраере
**Время:** 25 мин

#### Ингредиенты
- пиканья - 1 кг
- масло - 1 ч. л.

1. Нарезать стейки.
2. Готовить 12 минут.

### Заметка
Текст без нумерации.
"""
    try:
        with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8") as fh:
            fh.write(note)
            path = pathlib.Path(fh.name)
        try:
            r = orp.parse_recipe_file(path)
        finally:
            path.unlink(missing_ok=True)
        if not r:
            errors.append("recipe variants: parser returned None")
        else:
            if len(r.get("st") or []) != 2:
                errors.append(f"recipe variants: base steps changed: {r.get('st')!r}")
            vs = r.get("variants") or []
            if len(vs) != 1:
                errors.append(f"recipe variants: expected 1 variant (bare heading without steps ignored), got {vs!r}")
            v = vs[0] if vs else {}
            if v.get("id") != "v-eyr-fraere" or v.get("name") != "в эйр фраере":
                errors.append(f"recipe variants: id/name wrong: {v!r}")
            if len(v.get("st") or []) != 2:
                errors.append(f"recipe variants: variant steps wrong: {v.get('st')!r}")
            if (v.get("tm") or {}).get("total") != "25 мин":
                errors.append(f"recipe variants: variant time wrong: {v.get('tm')!r}")
            if len(v.get("i") or []) != 2:
                errors.append(f"recipe variants: variant ingredients wrong: {v.get('i')!r}")
    except Exception as exc:  # noqa: BLE001
        errors.append(f"recipe variants: parser test failed: {exc}")
    finally:
        if str(SCRIPTS) in sys.path:
            sys.path.remove(str(SCRIPTS))
    needles = {
        "scripts/obsidian_recipes.py": ("def parse_variants", 'out["variants"] = variants', "VARIANT_PREFIX_RE"),
        "scripts/sync_recipes.py": ('r.get("variants")',),
        "scripts/recipe_find.py": ('variants = r.get("variants") or []', '"variant": vhit'),
        "scripts/recipe_idea.py": ('rec.get("variants")',),
        "scripts/cook_log.py": ('"variant": d64(args[13]).strip()',),
        "scripts/cook_state.py": ('"variant": variant',),
        "scripts/cooking.py": ('"variant": variant',),
        "packages/kitchen_cook_log.yaml": ("trigger.json.variant",),
        "packages/kitchen_cook_state.yaml": ("trigger.json.variant",),
        "packages/kitchen_cooking.yaml": ("trigger.json.variant",),
        "www/cook.html": (
            "function recipeVariantList", "function activeSteps", "function setRecipeVariant",
            'id="pcVar"', 'id="pcVarChips"', "function activeIngredients",
            "recipeVariantList(R[state.id]).length && !wantResume",
            "sessStart(state.id, total, cook.step, v0 ? v0.id : '')",
            "variant: vv ? vv.name : ''", "entry.variant || ''", "variant: entry.variant || ''",
            "const curvC = recipeVariant(r);", "recipeStepTimers(r, cook.step)",
        ),
        "www/wall.html": ("c.variant_id", "cook.html?cook=1&resume=1"),
    }
    for rel, reqs in needles.items():
        path = ROOT / rel
        if not path.is_file():
            errors.append(f"{rel}: missing (recipe variants)")
            continue
        body = path.read_text(encoding="utf-8")
        for needle in reqs:
            if needle not in body:
                errors.append(f"{rel}: {needle!r} missing (recipe variants)")
    return errors


def check_match_substitutes() -> list[str]:
    """Ingredient matching tolerates RU/CZ inflections, similar products / other brands, ignores tools and tap water."""
    errors: list[str] = []
    bm = (SCRIPTS / "build_match.py").read_text(encoding="utf-8")
    for needle in ("def _stem", "def _tok_hit", "def is_equipment_row", "def is_always_have", "EXCLUDE_FAMILY",
                   "wensleydale", "mayonez", "voda", "zahustene", "is_equipment_row(ii)", "is_always_have(ii[0])",
                   "is_equipment_row(i)", "is_always_have(i[0])", "from functools import lru_cache",
                   "@lru_cache(maxsize=None)\ndef _tok_hit", "stock_due", "def sub_of", '"sub": subs'):
        if needle not in bm:
            errors.append(f"scripts/build_match.py: {needle} missing (smart substitutes)")
    cook = (WWW / "cook.html").read_text(encoding="utf-8")
    for needle in ("function pcSubOf", "function pcSubHtml", "pcSubHtml(r, n)", 'class=\"subline '):
        if needle not in cook:
            errors.append(f"www/cook.html: {needle} missing (substitute hint)")
    return errors


def check_wall_smart_actions() -> list[str]:
    """Kitchen list rows open smart actions: consume / bin / recipe idea / tip."""
    errors: list[str] = []
    wall = (WWW / "wall.html").read_text(encoding="utf-8")
    for needle in ("function renderSmartSheet", "function openShopSheet", "function expireTipFor",
                   'id="expireActs"', 'id="expireTipBox"', "openExpireSheet(it); if (window.FX",
                   "openShopSheet(s); if (window.FX", "smartRecipe", "smartTip", "ideaStart(\"что приготовить из \"",
                   "shopDone", "shopDel", "expireUsed", "expireThrown", "expireShop",
                   "cookConsumePlan", "cookConvertQty", "✏ кол-во", "row._consume.amount", "tbsp: 15", "Math.max(a, b)",
                   "isSpiceItem", "SPICE_RE", "pieceGramsFor", "PIECE_GRAMS", "cookIsSpiceIng", "совет: по вкусу", "✓ использовано",
                   "expireAmtRow", "_sheetAmt", "expireAmtAll", "sheetAmtNow()",
                   "expireSheetPic", "expireDateRow", "expireDateSave", "expireSetDate",
                   "product_img.json", "SNAP.productImg"):
        if needle not in wall:
            errors.append(f"www/wall.html: {needle} missing (smart item actions)")
    return errors


def check_design_system() -> list[str]:
    """Stitch Kitchen Wall design tokens: local Manrope fonts, editorial palette, no remote fonts."""
    errors: list[str] = []
    ui = (WWW / "ui.css").read_text(encoding="utf-8")
    for needle in ("font-family:'Manrope'", 'fonts/manrope-400-cyrillic.woff2', '--font:"Manrope"',
                   "--on-primary:#003062", "--bg:#111318"):
        if needle not in ui:
            errors.append(f"www/ui.css: {needle} missing (design system fonts/tokens)")
    wall = (WWW / "wall.html").read_text(encoding="utf-8")
    for needle in ("editorial design pass", "--surface:#1E2025", "--primary:#A8C8FF", "--fresh:#45DFA4"):
        if needle not in wall:
            errors.append(f"www/wall.html: {needle} missing (design system tokens)")
    fonts = sorted((WWW / "fonts").glob("manrope-*.woff2")) if (WWW / "fonts").is_dir() else []
    if len(fonts) < 12:
        errors.append(f"www/fonts: expected 12 manrope woff2 files, found {len(fonts)}")
    for f in list(WWW.glob("*.html")) + list(WWW.glob("*.css")):
        txt = f.read_text(encoding="utf-8", errors="ignore")
        if "fonts.gstatic.com" in txt or "fonts.googleapis.com" in txt:
            errors.append(f"{f.name}: remote Google Fonts URL (fonts must be served locally)")
    return errors


def check_recipe_admin() -> list[str]:
    """Recipe editor: cook.html edit/delete UI, admin queue script, commit timer drain, HA webhook package."""
    errors: list[str] = []
    cook = (WWW / "cook.html").read_text(encoding="utf-8")
    for needle in ('id="rcpEdit"', 'id="rcpDel"', 'id="rcpModal"', 'id="rmIng"', 'id="rmSteps"',
                   "kitchen_recipe_admin_4d8a2c6f9b13", "function openRecipeEditor",
                   "function saveRecipeEdit", "function askDeleteRecipe", "recipeEditorInit();"):
        if needle not in cook:
            errors.append(f"www/cook.html: {needle} missing (recipe editor)")
    idea = (ROOT / "scripts" / "recipe_idea.py").read_text(encoding="utf-8")
    for needle in ("def admin_enqueue", "recipe_admin.json", 'if cmd == "admin":'):
        if needle not in idea:
            errors.append(f"scripts/recipe_idea.py: {needle} missing (recipe admin queue)")
    commit = (ROOT / "scripts" / "recipe_commit.py").read_text(encoding="utf-8")
    for needle in ("def build_recipe_note", "def process_admin", "recipe_admin.json", "_deleted"):
        if needle not in commit:
            errors.append(f"scripts/recipe_commit.py: {needle} missing (recipe admin drain)")
    pkg = PACKAGES / "kitchen_recipe_admin.yaml"
    if not pkg.is_file():
        errors.append("packages/kitchen_recipe_admin.yaml: missing")
    else:
        body = pkg.read_text(encoding="utf-8")
        for needle in ("kitchen_recipe_admin_4d8a2c6f9b13", "cmd: admin", "shell_command.kitchen_recipe_idea"):
            if needle not in body:
                errors.append(f"packages/kitchen_recipe_admin.yaml: {needle} missing")
    return errors


def check_scan_flow() -> list[str]:
    """Scanner decision card: in-stock actions, redate webhook, back-to-wall idle return."""
    errors: list[str] = []
    scan = WWW / "scan.html"
    if not scan.is_file():
        errors.append("www/scan.html: missing")
        return errors
    body = scan.read_text(encoding="utf-8")
    for needle, why in [
        ("kitchen_redate_9b3f6c2a71d4", "redate webhook missing"),
        ("scan_history.json", "scan_history.json fetch missing"),
        ("loadHistoryNow", "loadHistoryNow() missing"),
        ("function histFor", "histFor() helper missing"),
        ("function stockOf", "stockOf() helper missing"),
        ('id="actEat"', "actEat button missing"),
        ('id="actAdd"', "actAdd button missing"),
        ('id="actOpen"', "actOpen button missing"),
        ('id="openToggle"', "openToggle chip missing"),
        ('id="editPanel"', "editPanel missing"),
        ('id="backWall"', "backWall link missing"),
        ('location.href = "wall.html"', "idle auto-return to wall missing"),
        ("camUi", "fullscreen cam overlay missing"),
        ("setLiveUi", "setLiveUi() missing"),
        ("body.live", "body.live fullscreen CSS missing"),
        ("scan-more", "scan-more secondary panel toggle missing"),
        ("tsMs(", "tsMs() UTC timestamp helper missing"),
        ("kw_cam_facing", "kw_cam_facing localStorage key missing"),
        ('id="actRemove"', "actRemove button missing"),
        ('id="scanMore"', "scanMore toggle missing"),
        ('id="sheetMore"', "sheetMore toggle missing"),
        ('id="sheetAll"', "sheetAll expander missing"),
        ('id="sheetHero"', "sheetHero delight block missing"),
        ("lastPhotoDataUrl", "lastPhotoDataUrl session photo missing"),
        ("openfoodfacts.org", "Open Food Facts hero fetch missing"),
        ('id="actMorePhoto"', "actMorePhoto quick action missing"),
        ("kwPopIn", "kwPopIn delight animation missing"),
        ('id="afterRes"', "after-panel result line missing"),
        ('id="actAddPrimary"', "actAddPrimary wide add button missing"),
        ("function barcodeName", "barcodeName display helper missing"),
        ('id="snameMsg"', "snameMsg in-sheet vision feedback missing"),
        ("90000", "vision photo base64 size cap (90000) missing"),
        ("Впишите название: сейчас это только штрихкод", "new-product barcode name guard missing"),
        ('id="after"', "after action bar missing"),
        ('id="nextscan"', "nextscan quick rescan missing"),
    ]:
        if needle not in body:
            errors.append(f"www/scan.html: {why}")
    if "return 'user'" not in body.replace('"', "'"):
        errors.append("www/scan.html: default camera facing must be user (selfie), the fridge flow opens on the front camera")
    for needle in ('id="camQuick"', "function renderCamQuick", "function fridgeQuickPick", 'scanFacing = "user"', 'id="cqRow"'):
        if needle not in body:
            errors.append(f"www/scan.html: {needle} missing (fridge quick pick on the live camera)")
    for needle in ('id="sheetState"', "function stockStateOf", "function applySheetState", "В запасе 0: списывать нечего", "stateLegend"):
        if needle not in body:
            errors.append(f"www/scan.html: {needle} missing (stock state colours / zero floor)")
    for needle in ('id="qtyMain"', "function renderPackChips", "function updateQtyLabels", "function bindStepper", "function openEditPanel", "dragstart"):
        if needle not in body:
            errors.append(f"www/scan.html: {needle} missing (clean scan sheet: amount row / steppers / drag guard)")
    for needle in ("function grabCamFrameB64", "function autoVisionIdentify", "function offNutrition", "await openSheet(null, nm, code, off)"):
        if needle not in body:
            errors.append(f"www/scan.html: {needle} missing (barcode scan auto photo identify)")
    if "setTimeout(() => { try{ $('vpfile').click(); }catch(e){} }, 350);" in body:
        errors.append("www/scan.html: barcode scan must not pop the photo picker (double work)")
    if not (SCRIPTS / "stock_redate.py").is_file():
        errors.append("scripts/stock_redate.py: missing")
    else:
        redate_body = (SCRIPTS / "stock_redate.py").read_text(encoding="utf-8")
        if "stock/entry/" not in redate_body:
            errors.append("scripts/stock_redate.py: must use stock/entry/ API")
    hist = SCRIPTS / "scan_history.py"
    if not hist.is_file():
        errors.append("scripts/scan_history.py: missing")
    elif "def main" not in hist.read_text(encoding="utf-8"):
        errors.append("scripts/scan_history.py: def main missing")
    pkg = PACKAGES / "kitchen_stock.yaml"
    if pkg.is_file() and "kitchen_stock_redate" not in pkg.read_text(encoding="utf-8"):
        errors.append("packages/kitchen_stock.yaml: kitchen_stock_redate missing")
    return errors


def check_shop_tags() -> list[str]:
    """Shopping list sidecar tags: scripts, package webhooks, wall + cook hooks."""
    errors: list[str] = []
    meta_py = ROOT / "scripts/shopping_meta.py"
    if not meta_py.is_file():
        errors.append("scripts/shopping_meta.py: missing")
    elif "prune" not in meta_py.read_text(encoding="utf-8"):
        errors.append("scripts/shopping_meta.py: prune op missing")
    pkg = PACKAGES / "kitchen_shopping.yaml"
    if not pkg.is_file():
        errors.append("packages/kitchen_shopping.yaml: missing")
    else:
        text = pkg.read_text(encoding="utf-8")
        for needle in ("kitchen_shopping_meta_2f6d8a41c3b7", "kitchen_shopping_add_7c41b9e2d6a3", "action: todo.add_item"):
            if needle not in text:
                errors.append(f"packages/kitchen_shopping.yaml: {needle} missing")
    wall = (WWW / "wall.html").read_text(encoding="utf-8")
    for needle in ("shopping_meta.json", "shopTag", "kitchen_shopping_meta_2f6d8a41c3b7", "_allRecipes"):
        if needle not in wall:
            errors.append(f"www/wall.html: {needle} missing (shop-tags)")
    cook = (WWW / "cook.html").read_text(encoding="utf-8")
    if "kitchen_shopping_add_7c41b9e2d6a3" not in cook:
        errors.append("www/cook.html: kitchen_shopping_add_7c41b9e2d6a3 missing (shop-tags)")
    return errors


def check_openclaw_vision() -> list[str]:
    """Stock photo recognition: OpenClaw gateway primary, sheet fields, Grocy group on add."""
    errors: list[str] = []
    vis = SCRIPTS / "stock_vision.py"
    if vis.is_file():
        body = vis.read_text(encoding="utf-8")
        if body.find("or_err = \"\"") > body.find("oc_err = \"\"") and body.find("or_err = \"\"") > 0:
            errors.append("scripts/stock_vision.py: OpenRouter must be tried before the slow OpenClaw eyes agent")
        for needle in ("openclaw_vision_url", "openclaw/eyes", '"group"', '"location"', '"days"', "valid_name", '"via"'):
            if needle not in body:
                errors.append(f"scripts/stock_vision.py: {needle} missing (OpenClaw vision)")
        for needle in ("fix_animal_name", "ANIMAL_RU", "confident"):
            if needle not in body:
                errors.append(f"scripts/stock_vision.py: {needle} missing (label-over-guess animal check)")
    else:
        errors.append("scripts/stock_vision.py: missing")
    scan = WWW / "scan.html"
    if scan.is_file():
        st = scan.read_text(encoding="utf-8")
        if "visionGroup" not in st:
            errors.append("www/scan.html: visionGroup missing (vision group on sheet)")
        for needle in ("Сканер v47", "v47 · список покупок"):
            if needle not in st:
                errors.append(f"www/scan.html: {needle} missing (scanner version bump)")
        for needle in ("visionNutrition", "auditProteinIn"):
            if needle not in st:
                errors.append(f"www/scan.html: {needle} missing (nutrition capture)")
    add = SCRIPTS / "stock_add.py"
    if add.is_file():
        ab = add.read_text(encoding="utf-8")
        if "resolve_product_group" not in ab or "objects/product_groups" not in ab:
            errors.append("scripts/stock_add.py: product_groups handling missing (vision group)")
        if "nutrition_store" not in ab:
            errors.append("scripts/stock_add.py: nutrition_store missing")
    fix_py = SCRIPTS / "stock_fix.py"
    if fix_py.is_file() and "nutrition_store" not in fix_py.read_text(encoding="utf-8"):
        errors.append("scripts/stock_fix.py: nutrition_store missing")
    nut = SCRIPTS / "nutrition_store.py"
    if not nut.is_file():
        errors.append("scripts/nutrition_store.py: missing")
    return errors


def check_staples_batches() -> list[str]:
    """Bulk staples vs batch products: aggregated stock.json, scanner refill, redate add."""
    errors: list[str] = []
    build = SCRIPTS / "build_match.py"
    if build.is_file() and "batches" not in build.read_text(encoding="utf-8"):
        errors.append("scripts/build_match.py: aggregated batches[] missing")
    wall = WWW / "wall.html"
    if wall.is_file():
        wt = wall.read_text(encoding="utf-8")
        if "productKind" not in wt:
            errors.append("www/wall.html: productKind helper missing")
        if "пора проверить" not in wt:
            errors.append("www/wall.html: bulk «пора проверить» label missing")
    scan = WWW / "scan.html"
    if scan.is_file():
        st = scan.read_text(encoding="utf-8")
        for needle, why in [
            ("productKind", "productKind helper missing"),
            ("пополнить", "bulk refill chip missing"),
            ("kw_last_amt", "pack-size localStorage key missing"),
        ]:
            if needle not in st:
                errors.append(f"www/scan.html: {why}")
    redate = SCRIPTS / "stock_redate.py"
    if redate.is_file() and "add_amount" not in redate.read_text(encoding="utf-8"):
        errors.append("scripts/stock_redate.py: add_amount arg missing")
    return errors


def check_cook_assistant() -> list[str]:
    """Cooking assistant: voice webhook, parallel timers, FAL step images pipeline."""
    errors: list[str] = []
    cook_pkg = PACKAGES / "kitchen_cooking.yaml"
    if cook_pkg.is_file():
        t = cook_pkg.read_text(encoding="utf-8")
        if "kitchen_cookvoice_4a7c9e2b8d31" not in t:
            errors.append("packages/kitchen_cooking.yaml: kitchen_cookvoice_4a7c9e2b8d31 missing")
        if "assist_satellite.announce" not in t:
            errors.append("packages/kitchen_cooking.yaml: assist_satellite.announce missing")
    else:
        errors.append("packages/kitchen_cooking.yaml: missing")
    img_pkg = PACKAGES / "kitchen_cook_images.yaml"
    if not img_pkg.is_file():
        errors.append("packages/kitchen_cook_images.yaml: missing")
    elif "kitchen_cookimg_7e2b5d1a9c46" not in img_pkg.read_text(encoding="utf-8"):
        errors.append("packages/kitchen_cook_images.yaml: kitchen_cookimg_7e2b5d1a9c46 missing")
    for rel in ("scripts/cook_queue.py", "scripts/cook_images.py"):
        if not (ROOT / rel).is_file():
            errors.append(f"{rel}: missing")
    cook = (WWW / "cook.html").read_text(encoding="utf-8")
    for needle in (
        "kw_cook_timers",
        "cookSay",
        "cookActiveTimers",
        "cookPhoto",
        "cook_steps/",
        "kitchen_cookimg_7e2b5d1a9c46",
        "resolveRecipeId",
        "resumeCard",
        "cookCancelBtn",
        "kw_cook_resume",
        "?cook=1",
        "kw_cook_spoken",
        "speakStepOnce",
        "cookSpeakBtn",
        "Через минуту закончится таймер",
        "fitCookText",
        "cook-textbox",
        "cookFlank",
        "durationsIn",
        "timer-inline",
        "inlineTimerLabel",
        "ic('minus'",
        "paused",
        "cookTouch",
        "cookSwipeEnd",
        "cookSilenceRingingTimers",
        "kw_cook_used",
        "scaleStepText",
        "cookServMinus",
        "cookServPlus",
        "usechip.used",
    ):
        if needle not in cook:
            errors.append(f"www/cook.html: {needle} missing (cook-assistant)")
    cook_img = (ROOT / "scripts" / "cook_images.py").read_text(encoding="utf-8")
    if "--enqueue-favorites" not in cook_img:
        errors.append("scripts/cook_images.py: --enqueue-favorites missing (cook-assistant)")
    wall = (WWW / "wall.html").read_text(encoding="utf-8")
    if "cook.html?cook=1#" not in wall:
        errors.append("www/wall.html: cook.html?cook=1# missing (cook resume link)")
    return errors


def check_scale_step_text() -> list[str]:
    """Step text scaling must not touch oven temps; food units need a word boundary."""
    errors: list[str] = []
    cook_path = WWW / "cook.html"
    cook = cook_path.read_text(encoding="utf-8")
    if "(?![а-яa-z])" not in cook:
        errors.append("www/cook.html: scaleStepText food-unit boundary (?![а-яa-z]) missing")
    m = re.search(r"const FOOD_UNIT_RE = '([^']+)'", cook)
    if not m:
        errors.append("www/cook.html: FOOD_UNIT_RE missing")
    elif m.group(1).startswith("(?:г|"):
        errors.append("www/cook.html: FOOD_UNIT_RE must list кг/мл before bare г/л")
    if "state.servings>=12" not in cook.replace(" ", ""):
        errors.append("www/cook.html: recipe servings + must cap at 12 like cook overlay")
    start = cook.find("const FOOD_UNIT_RE")
    end = cook.find("function recipeHasScalableQty", start)
    if start < 0 or end < 0:
        errors.append("www/cook.html: could not extract scaleStepText block")
        return errors
    snippet = cook[start:end]
    node = shutil.which("node")
    if not node:
        return errors
    js = (
        "const state = { servings: 2 };\n"
        + snippet
        + """
function assert(cond, msg){ if(!cond) throw new Error(msg); }
let t = scaleStepText('Разогрей духовку до 180 градусов');
assert(t.includes('180'), 'scaled oven temp: ' + t);
assert(!t.includes('360'), 'scaled oven temp: ' + t);
t = scaleStepText('Выпекайте при 200 градусах 25 минут');
assert(t.includes('200 градусах'), 'scaled temp in case: ' + t);
t = scaleStepText('Добавьте 2 стакана молока и 50 г масла');
assert(t.includes('4 стакана'), 'cup plural: ' + t);
assert(t.includes('100 г'), 'grams: ' + t);
t = scaleStepText('3 стакана воды');
assert(t.includes('6 стаканов'), 'cup genitive plural: ' + t);
"""
    )
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as fh:
        fh.write(js)
        tmp = fh.name
    try:
        res = sh(node, tmp)
        if res.returncode != 0:
            msg = (res.stderr or res.stdout or "scaleStepText test failed").strip().splitlines()
            errors.append(f"scaleStepText: {msg[-1] if msg else 'failed'}")
    finally:
        os.unlink(tmp)
    return errors


def check_cook_timers() -> list[str]:
    """HA-backed cook timers: script, package, cook.html publish/sync, wall chips."""
    errors: list[str] = []
    for rel in ("scripts/cook_timers.py", "packages/kitchen_cook_timers.yaml"):
        if not (ROOT / rel).is_file():
            errors.append(f"{rel}: missing")
    cook = (WWW / "cook.html").read_text(encoding="utf-8")
    for needle in ("COOK_TIMER_WH", "publishTimer", "cook_timers.json"):
        if needle not in cook:
            errors.append(f"www/cook.html: {needle} missing (cook timers)")
    wall = (WWW / "wall.html").read_text(encoding="utf-8")
    if "cook_timers.json" not in wall:
        errors.append("www/wall.html: cook_timers.json missing (cook timers)")
    script = SCRIPTS / "cook_timers.py"
    if script.is_file():
        with tempfile.TemporaryDirectory() as td:
            out = pathlib.Path(td) / "cook_timers.json"
            env = {**os.environ, "COOK_TIMERS_OUT": str(out)}
            key_b64 = base64.b64encode("grechka".encode()).decode()
            lbl_b64 = base64.b64encode("варить".encode()).decode()
            tid = "timer1"
            past_ends = int(time.time() * 1000) - 2000

            def run(*cmd: str) -> subprocess.CompletedProcess[str]:
                return subprocess.run(
                    [sys.executable, str(script), *cmd],
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=30,
                )

            r1 = run("set", tid, key_b64, "2", lbl_b64, "120", str(past_ends))
            if r1.returncode != 0:
                errors.append("scripts/cook_timers.py: set failed")
            r2 = run("due")
            if r2.returncode != 0:
                errors.append("scripts/cook_timers.py: due failed")
            else:
                try:
                    due = json.loads((r2.stdout or "").strip() or "{}")
                except json.JSONDecodeError:
                    due = {}
                if due.get("id") != tid:
                    errors.append(f"scripts/cook_timers.py: due should pick expired timer, got {due!r}")
            r3 = run("due")
            if r3.returncode == 0:
                try:
                    due2 = json.loads((r3.stdout or "").strip() or "{}")
                except json.JSONDecodeError:
                    due2 = {}
                if due2.get("id") != tid:
                    errors.append("scripts/cook_timers.py: due must not pick a second timer while one is due")
            if run("ack", tid).returncode != 0:
                errors.append("scripts/cook_timers.py: ack failed")
            if out.is_file():
                data = json.loads(out.read_text(encoding="utf-8"))
                if data.get("due") is not None:
                    errors.append("scripts/cook_timers.py: ack should clear due")
                if any(t.get("id") == tid for t in data.get("timers") or []):
                    errors.append("scripts/cook_timers.py: ack should remove timer")
    pkg = PACKAGES / "kitchen_cook_timers.yaml"
    if pkg.is_file():
        text = pkg.read_text(encoding="utf-8")
        for needle in (
            "kitchen_cooktimer_8f3c2a9d51b7",
            "sensor.kitchen_cook_timer_due",
            "kitchen_cook_timer_announce",
            "Таймер закончился",
            "kitchen_cook_active",
            "Переходи к шагу",
        ):
            if needle not in text:
                errors.append(f"packages/kitchen_cook_timers.yaml: {needle} missing")
    cook_pkg = PACKAGES / "kitchen_cooking.yaml"
    if cook_pkg.is_file():
        if "kitchen_wall_screen_on" not in cook_pkg.read_text(encoding="utf-8"):
            errors.append("packages/kitchen_cooking.yaml: kitchen_wall_screen_on missing")
    cook_html = (WWW / "cook.html").read_text(encoding="utf-8")
    for needle in ("wakeLock", "cookWakeLockOn"):
        if needle not in cook_html:
            errors.append(f"www/cook.html: {needle} missing")
    return errors


def check_cook_state() -> list[str]:
    """Cook overlay step state: script, HA package, cook.html publisher, wall one-tap cook."""
    errors: list[str] = []
    for rel in ("scripts/cook_state.py", "packages/kitchen_cook_state.yaml"):
        if not (ROOT / rel).is_file():
            errors.append(f"{rel}: missing")
    cook = (WWW / "cook.html").read_text(encoding="utf-8")
    for needle in ("COOK_STATE_WH", "publishCookState"):
        if needle not in cook:
            errors.append(f"www/cook.html: {needle} missing (cook state)")
    wall = (WWW / "wall.html").read_text(encoding="utf-8")
    for needle in ("cook.html?cook=1#", "cook-go"):
        if needle not in wall:
            errors.append(f"www/wall.html: {needle} missing (cook state)")
    pkg = PACKAGES / "kitchen_cook_state.yaml"
    if pkg.is_file():
        text = pkg.read_text(encoding="utf-8")
        for needle in ("kitchen_cook_step", "kitchen_cook_state_webhook"):
            if needle not in text:
                errors.append(f"packages/kitchen_cook_state.yaml: {needle} missing")
    script = SCRIPTS / "cook_state.py"
    if script.is_file():
        with tempfile.TemporaryDirectory() as td:
            out = pathlib.Path(td) / "cook_state.json"
            env = {**os.environ, "COOK_STATE_OUT": str(out)}
            dish_b64 = base64.b64encode("борщ".encode()).decode()
            r = subprocess.run(
                [sys.executable, str(script), "borsch", dish_b64, "2", "8", "1"],
                env=env,
                capture_output=True,
                text=True,
                timeout=30,
            )
            if r.returncode != 0:
                errors.append("scripts/cook_state.py: write failed")
            elif not out.is_file():
                errors.append("scripts/cook_state.py: did not create output")
            else:
                try:
                    data = json.loads(out.read_text(encoding="utf-8"))
                except json.JSONDecodeError:
                    errors.append("scripts/cook_state.py: invalid json output")
                    data = {}
                if data.get("key") != "borsch" or data.get("dish") != "борщ":
                    errors.append("scripts/cook_state.py: key/dish mismatch")
                if data.get("step") != 2 or data.get("total") != 8 or data.get("active") is not True:
                    errors.append("scripts/cook_state.py: step/total/active mismatch")
    return errors


def check_cook_vision() -> list[str]:
    """Cook readiness vision: script, HA package, cook.html UI, voice check_ready."""
    errors: list[str] = []
    for rel in ("scripts/cook_vision.py", "packages/kitchen_cook_vision.yaml"):
        if not (ROOT / rel).is_file():
            errors.append(f"{rel}: missing")
    pkg = PACKAGES / "kitchen_cook_vision.yaml"
    if pkg.is_file():
        text = pkg.read_text(encoding="utf-8")
        if "kitchen_cookready_5a9d2f7c4e18" not in text:
            errors.append("packages/kitchen_cook_vision.yaml: webhook id missing")
    cook = (WWW / "cook.html").read_text(encoding="utf-8")
    for needle in ("COOK_VISION_WH", "cookReadinessCheck", "cookVisionShow", "check_ready"):
        if needle not in cook:
            errors.append(f"www/cook.html: {needle} missing (cook vision)")
    voice = PACKAGES / "kitchen_cook_voice_cmds.yaml"
    if voice.is_file():
        if "kitchen_cook_voice_check_ready" not in voice.read_text(encoding="utf-8"):
            errors.append("packages/kitchen_cook_voice_cmds.yaml: kitchen_cook_voice_check_ready missing")
    cmd_py = SCRIPTS / "cook_cmd.py"
    if cmd_py.is_file():
        if "check_ready" not in cmd_py.read_text(encoding="utf-8"):
            errors.append("scripts/cook_cmd.py: check_ready missing")
    return errors


def check_cook_voice_cmds() -> list[str]:
    """Cook overlay voice commands: mailbox script, HA package, cook.html poller."""
    errors: list[str] = []
    for rel in (
        "scripts/cook_cmd.py",
        "scripts/cook_query.py",
        "packages/kitchen_cook_voice_cmds.yaml",
    ):
        if not (ROOT / rel).is_file():
            errors.append(f"{rel}: missing")
    cook = (WWW / "cook.html").read_text(encoding="utf-8")
    for needle in ("cook_cmd.json", "applyCookCmd", "cookCmdSeen"):
        if needle not in cook:
            errors.append(f"www/cook.html: {needle} missing (cook voice cmds)")
    pkg = PACKAGES / "kitchen_cook_voice_cmds.yaml"
    if pkg.is_file():
        text = pkg.read_text(encoding="utf-8")
        for needle in (
            "kitchen_cook_voice_next",
            "kitchen_cook_voice_go_step",
            "kitchen_cook_voice_amount",
            "kitchen_cook_query",
            "kitchen_cook_query_answer",
            "qid",
            "find_step",
            "amount",
            "set_conversation_response",
            "assist_satellite.announce",
        ):
            if needle not in text:
                errors.append(f"packages/kitchen_cook_voice_cmds.yaml: {needle} missing")
    cmd_py = SCRIPTS / "cook_cmd.py"
    if cmd_py.is_file():
        cpt = cmd_py.read_text(encoding="utf-8")
        for needle in ("find_step", "amount"):
            if needle not in cpt:
                errors.append(f"scripts/cook_cmd.py: {needle} missing")
    query_py = SCRIPTS / "cook_query.py"
    if query_py.is_file():
        qpt = query_py.read_text(encoding="utf-8")
        for needle in ("find_step", "amount", "cook_query.json"):
            if needle not in qpt:
                errors.append(f"scripts/cook_query.py: {needle} missing")
    for needle in ("ruStem", "ruTokens", "find_step", "amount", "cookVisionShow"):
        if needle not in cook:
            errors.append(f"www/cook.html: {needle} missing (cook voice cmds)")
    return errors


def check_cook_ru_match() -> list[str]:
    """Russian stem/token helpers for cook voice find_step / amount."""
    errors: list[str] = []
    cook_path = WWW / "cook.html"
    cook = cook_path.read_text(encoding="utf-8")
    start = cook.find("function ruStem")
    end = cook.find("function applyCookCmd", start)
    if start < 0 or end < 0:
        errors.append("www/cook.html: could not extract ruStem/ruTokens block")
        return errors
    snippet = cook[start:end]
    node = shutil.which("node")
    if not node:
        return errors
    js = (
        snippet
        + """
function prefixMatchScore(qTokens, hayTokens){
  let matched = 0;
  for (const qt of qTokens){
    for (const ht of hayTokens){
      if (ht.startsWith(qt) || qt.startsWith(ht)){ matched++; break; }
    }
  }
  return matched;
}
function findStepIdx(st, query){
  const qTokens = ruTokens(query);
  let best = -1, bestScore = 0;
  for (let i = 0; i < st.length; i++){
    const score = prefixMatchScore(qTokens, ruTokens(st[i]));
    if (score > bestScore){ bestScore = score; best = i; }
  }
  return bestScore > 0 ? best : -1;
}
function matchIngredient(rows, query){
  const qTokens = ruTokens(query);
  let best = null, bestScore = 0;
  for (const row of rows){
    if (!row || !row[0]) continue;
    const score = prefixMatchScore(qTokens, ruTokens(row[0]));
    if (score > bestScore){ bestScore = score; best = row; }
  }
  return bestScore > 0 ? best : null;
}
function assert(cond, msg){ if(!cond) throw new Error(msg); }
const st = ['Добавить яйца и размешать', 'Нарезать лук'];
assert(findStepIdx(st, 'где добавляю яйца') === 0, 'find step eggs');
assert(findStepIdx(st, 'лук нарезать') === 1, 'find step onion');
assert(matchIngredient([['сахар','2','tbsp',0]], 'сахара')[0] === 'сахар', 'amount sugar');
"""
    )
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as fh:
        fh.write(js)
        tmp = fh.name
    try:
        res = sh(node, tmp)
        if res.returncode != 0:
            msg = (res.stderr or res.stdout or "cook ru match test failed").strip().splitlines()
            errors.append(f"cookRuMatch: {msg[-1] if msg else 'failed'}")
    finally:
        os.unlink(tmp)
    return errors


def check_cook_voice_extras() -> list[str]:
    """Hands-free cook Q&A: timer left, step ingredients, silence announce."""
    errors: list[str] = []
    if not (SCRIPTS / "ks_cmd.py").is_file():
        errors.append("scripts/ks_cmd.py: missing")
    timers_pkg = PACKAGES / "kitchen_cook_timers.yaml"
    if timers_pkg.is_file():
        t = timers_pkg.read_text(encoding="utf-8")
        for needle in ("kitchen_cook_timers_left", "cook_timers.py brief"):
            if needle not in t:
                errors.append(f"packages/kitchen_cook_timers.yaml: {needle} missing")
    state_pkg = PACKAGES / "kitchen_cook_state.yaml"
    if state_pkg.is_file():
        if "kitchen_cook_step_use" not in state_pkg.read_text(encoding="utf-8"):
            errors.append("packages/kitchen_cook_state.yaml: kitchen_cook_step_use missing")
    voice_pkg = PACKAGES / "kitchen_cook_voice_cmds.yaml"
    if voice_pkg.is_file():
        vt = voice_pkg.read_text(encoding="utf-8")
        for needle in (
            "kitchen_cook_voice_time_left",
            "kitchen_cook_voice_step_what",
            "kitchen_cook_voice_stop",
            "announceStop",
        ):
            if needle not in vt:
                errors.append(f"packages/kitchen_cook_voice_cmds.yaml: {needle} missing")
    timers_py = SCRIPTS / "cook_timers.py"
    if timers_py.is_file() and "brief" not in timers_py.read_text(encoding="utf-8"):
        errors.append("scripts/cook_timers.py: brief op missing")
    state_py = SCRIPTS / "cook_state.py"
    if state_py.is_file() and "use_b64" not in state_py.read_text(encoding="utf-8"):
        errors.append("scripts/cook_state.py: use_b64 arg missing")
    cook = (WWW / "cook.html").read_text(encoding="utf-8")
    if "cookStepUseText" not in cook:
        errors.append("www/cook.html: cookStepUseText missing")
    return errors


def check_cook_duck() -> list[str]:
    """Cook timer duck: living-room media snapshot + lower volume during kitchen announce."""
    errors: list[str] = []
    pkg = PACKAGES / "kitchen_cook_duck.yaml"
    if not pkg.is_file():
        errors.append("packages/kitchen_cook_duck.yaml: missing")
        return errors
    text = pkg.read_text(encoding="utf-8")
    for needle in (
        "kitchen_cook_timer_duck",
        "kitchen_timer_duck",
        "kitchen_cook_media_duck_on",
        "kitchen_cook_media_duck_off",
        "kitchen_cook_duck",
        "duck_players",
        "volume_level: 0.15",
        "* 0.45",
        "scene.delete",
        "entity_id: scene.kitchen_cook_duck",
        "sensor.kitchen_cook_timer_due",
        "sensor.kitchen_cook_active",
    ):
        if needle not in text:
            errors.append(f"packages/kitchen_cook_duck.yaml: {needle} missing")
    readme = ROOT / "README.md"
    if readme.is_file() and "kitchen_cook_duck.yaml" not in readme.read_text(encoding="utf-8"):
        errors.append("README.md: kitchen_cook_duck.yaml missing (package list)")
    return errors


def check_cook_ambience() -> list[str]:
    """Cook ambience: optional package warms kitchen Yeelight on cook start, off when session ends."""
    errors: list[str] = []
    pkg = PACKAGES / "kitchen_cook_ambience.yaml"
    if not pkg.is_file():
        errors.append("packages/kitchen_cook_ambience.yaml: missing")
        return errors
    text = pkg.read_text(encoding="utf-8")
    for needle in (
        "kitchen_cook_ambience_on",
        "kitchen_cook_ambience_off",
        "kitchen_cook_light_auto",
        "light.yeelight_color_0x5e28caf_fd",
        "sensor.kitchen_cook_active",
    ):
        if needle not in text:
            errors.append(f"packages/kitchen_cook_ambience.yaml: {needle} missing")
    readme = ROOT / "README.md"
    if readme.is_file() and "kitchen_cook_ambience.yaml" not in readme.read_text(encoding="utf-8"):
        errors.append("README.md: kitchen_cook_ambience.yaml missing (package list)")
    return errors


def check_cooking_mode() -> list[str]:
    """Cooking mode: state script, HA package, wall banner/review, cook start hook, scan offAo."""
    errors: list[str] = []
    cook_py = SCRIPTS / "cooking.py"
    if not cook_py.is_file():
        errors.append("scripts/cooking.py: missing")
    elif "cooking.json" not in cook_py.read_text(encoding="utf-8"):
        errors.append("scripts/cooking.py: cooking.json path missing")
    pkg = PACKAGES / "kitchen_cooking.yaml"
    if not pkg.is_file():
        errors.append("packages/kitchen_cooking.yaml: missing")
    else:
        text = pkg.read_text(encoding="utf-8")
        for needle in (
            "kitchen_cookstart_3e9a5c7b1d24",
            "kitchen_cookdone_9d4a1f7c2e58",
            "kitchen_cookclear_5c8e2b6f4a71",
        ):
            if needle not in text:
                errors.append(f"packages/kitchen_cooking.yaml: {needle} missing")
    clog = PACKAGES / "kitchen_cook_log.yaml"
    if clog.is_file() and "kitchen_cooking" not in clog.read_text(encoding="utf-8"):
        errors.append("packages/kitchen_cook_log.yaml: kitchen_cooking action missing")
    wall = (WWW / "wall.html").read_text(encoding="utf-8")
    for needle in ("cooking.json", "cookBanner", "cookReview"):
        if needle not in wall:
            errors.append(f"www/wall.html: {needle} missing (cooking mode)")
    cook = (WWW / "cook.html").read_text(encoding="utf-8")
    if "kitchen_cookstart_3e9a5c7b1d24" not in cook:
        errors.append("www/cook.html: kitchen_cookstart_3e9a5c7b1d24 missing")
    scan = (WWW / "scan.html").read_text(encoding="utf-8")
    if "offAo" not in scan:
        errors.append("www/scan.html: offAo missing")
    return errors


def check_scan_fridge_draft() -> list[str]:
    """Fridge auto-scan: half-filled scan drafts must not cover the live camera."""
    errors: list[str] = []
    scan = (WWW / "scan.html").read_text(encoding="utf-8")
    for needle in ('id="draftChip"', "scanCameraAutoMode", "maybeRestoreScanDraft", "FROM_FRIDGE"):
        if needle not in scan:
            errors.append(f"www/scan.html: {needle} missing (fridge draft must not auto-open sheet)")
    block = scan.split("function maybeRestoreScanDraft", 1)
    if len(block) < 2 or "scanCameraAutoMode()" not in block[1][:800]:
        errors.append("www/scan.html: draft restore must skip auto-open when scanCameraAutoMode() (from=fridge / put / take)")
    return errors


def check_fridge_quick_mark() -> list[str]:
    """Fridge quick-mark: take sheet, deep links, post-close hint."""
    errors: list[str] = []
    wall = (WWW / "wall.html").read_text(encoding="utf-8")
    for needle in ('id="takeSheet"', "openTakeSheet", "kitchen_consume_c082cf02bfd9",
                   "scan.html?mode=put&loc=3", "scan.html?mode=take&loc=3", "maybeFridgeHint",
                   "kw_fridge_hint_stats", 'id="fridgeHint"', "products.json", "kw_fridge_hint"):
        if needle not in wall:
            errors.append(f"www/wall.html: {needle} missing (fridge quick-mark)")
    storage = (WWW / "storage.html").read_text(encoding="utf-8")
    for needle in ("URLSearchParams", "take", "loc"):
        if needle not in storage:
            errors.append(f"www/storage.html: {needle} missing (fridge quick-mark)")
    scan = (WWW / "scan.html").read_text(encoding="utf-8")
    for needle in ("URLSearchParams", "mode"):
        if needle not in scan:
            errors.append(f"www/scan.html: {needle} missing (fridge quick-mark)")
    return errors


def check_templates() -> list[str]:
    """Settings screen with 10 wall templates (one for all screens or default + per-screen)."""
    errors: list[str] = []
    wall = (WWW / "wall.html").read_text(encoding="utf-8")
    for needle in ('id="scr-settings"', 'data-scr="settings"', "const TPL = [", "function applyTpl",
                   "function renderTplSettings", "function tplInit", "kw_tpl", "TPL_KEY",
                   'id: "kids"', "section.screen[data-tpl=", "tpl-grid", "tpl-mode"):
        if needle not in wall:
            errors.append(f"www/wall.html: {needle} missing (templates settings)")
    ids = ["classic", "synth", "kids", "light", "wood", "ocean", "forest", "space", "sunset", "pixel"]
    for tid in ids:
        if f'id: "{tid}", name:' not in wall:
            errors.append(f"www/wall.html: template {tid} missing")
    if 'id: "paper"' in wall:
        errors.append('www/wall.html: paper template must not be present')
    if sum(1 for tid in ids if f'id: "{tid}", name:' in wall) != 10:
        errors.append("www/wall.html: expected exactly 10 templates")
    return errors


def check_chrome_icons() -> list[str]:
    """Stroke SVG sprite (www/icons.js) wired into wall + cook chrome."""
    errors: list[str] = []
    icons = WWW / "icons.js"
    if not icons.is_file():
        errors.append("www/icons.js: missing")
    else:
        body = icons.read_text(encoding="utf-8")
        for needle in ("window.ic", "i-timer", "kwIcons"):
            if needle not in body:
                errors.append(f"www/icons.js: {needle} missing")
    ui = (WWW / "ui.css").read_text(encoding="utf-8")
    if ".ico.sm" not in ui:
        errors.append("www/ui.css: .ico.sm missing")
    for name, ver in (
        ("wall.html", "icons.js?v=2027-01-02-i"),
        ("cook.html", "icons.js?v=2026-12-24-f"),
    ):
        text = (WWW / name).read_text(encoding="utf-8")
        if ver not in text:
            errors.append(f"www/{name}: {ver} missing")
    return errors


def check_menu_sensors() -> list[str]:
    """Week menu HA sensors: today/baby titles + full week attributes for the Telegram Dom bot."""
    errors: list[str] = []
    script = SCRIPTS / "menu_state.py"
    if not script.is_file():
        errors.append("scripts/menu_state.py: missing")
    pkg = PACKAGES / "kitchen_menu_sensors.yaml"
    if not pkg.is_file():
        errors.append("packages/kitchen_menu_sensors.yaml: missing")
        return errors
    text = pkg.read_text(encoding="utf-8")
    for needle in (
        "kitchen_menu_today",
        "kitchen_menu_baby_today",
        "kitchen_menu_week",
        "json_attributes",
        "menu_state.py today",
        "menu_state.py baby",
    ):
        if needle not in text:
            errors.append(f"packages/kitchen_menu_sensors.yaml: {needle} missing")
    readme = ROOT / "README.md"
    if readme.is_file() and "kitchen_menu_sensors.yaml" not in readme.read_text(encoding="utf-8"):
        errors.append("README.md: kitchen_menu_sensors.yaml missing (package list)")
    return errors


def check_week_menu() -> list[str]:
    """Weekly menu generator + wall badge for today's planned dinner."""
    errors: list[str] = []
    script = ROOT / "scripts" / "week_menu.py"
    if not script.is_file():
        errors.append("scripts/week_menu.py: missing")
    else:
        body = script.read_text(encoding="utf-8")
        for needle in (
            "week_menu.json",
            "Меню на неделю.md",
            "baby",
            "Baby Meal Calendar",
            "title_tokens",
            "Детское меню",
        ):
            if needle not in body:
                errors.append(f"scripts/week_menu.py: {needle} missing")
    wall = (WWW / "wall.html").read_text(encoding="utf-8")
    for needle in ("week_menu.json", "menuHero", "menuTodayKey", "todayIso"):
        if needle not in wall:
            errors.append(f"www/wall.html: {needle} missing (week menu)")
    return errors


def check_dashboard_redesign() -> list[str]:
    """Kitchen + baby tablet dashboards: hero cards, compact lists, CI needles."""
    errors: list[str] = []
    wall = (WWW / "wall.html").read_text(encoding="utf-8")
    for needle in (
        'id="menuHero"',
        "menuHeroTitle",
        "menuHeroGo",
        'id="exp-count"',
        'id="calToggle"',
        "bcal-row.past",
        'id="alle-count"',
        "renderMenuHero",
        ".k-rec .chev",
    ):
        if needle not in wall:
            errors.append(f"www/wall.html: {needle} missing (dashboard redesign)")
    if 'const WALL_VER = "2027-01-02-i"' not in wall:
        errors.append("www/wall.html: WALL_VER must be 2027-01-02-i")
    for needle in (
        'id="purchasesModule"',
        "renderSmartList",
        'id="expireSheet"',
        "kitchen_spoil_5e7c1a9b3d24",
    ):
        if needle not in wall:
            errors.append(f"www/wall.html: {needle} missing (smart shopping module)")
    spoil_pkg = PACKAGES / "kitchen_stock.yaml"
    if spoil_pkg.is_file() and "kitchen_stock_spoil" not in spoil_pkg.read_text(encoding="utf-8"):
        errors.append("packages/kitchen_stock.yaml: kitchen_stock_spoil missing")
    consume_py = SCRIPTS / "stock_consume.py"
    if consume_py.is_file():
        ct = consume_py.read_text(encoding="utf-8")
        if "spoiled" not in ct:
            errors.append("scripts/stock_consume.py: spoiled missing")
        if "capped" not in ct or "avail" not in ct:
            errors.append("scripts/stock_consume.py: stock zero-floor (avail clamp / capped) missing")
    for needle in ('id="mascotToggle"', "kw_mascot_hidden", "mascot-off"):
        if needle not in wall:
            errors.append(f"www/wall.html: {needle} missing (mascot toggle)")
    for needle in ("today-row", "pill-go", "k-foot-tile", 'ic("apps"', 'ic("media"'):
        if needle not in wall:
            errors.append(f"www/wall.html: {needle} missing (kitchen tabs rebalance)")
    nav_m = re.search(r'<nav id="nav">(.*?)</nav>', wall, re.S)
    if nav_m:
        nav_body = nav_m.group(1)
        if re.search(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]", nav_body):
            errors.append("www/wall.html: emoji left inside nav#nav")
        if "🧩" in nav_body:
            errors.append("www/wall.html: Приложения tab must not use emoji")
    for needle in ("ct-warm", "ct-blue", "ct-red", "ct-sage", "ct-violet", "ct-dim"):
        if needle not in wall:
            errors.append(f"www/wall.html: {needle} missing (calm style)")
    for needle in ('id="camZoom"', 'id="camZoomImg"', "cam-zoom", "camZoomImg", "setInterval(refreshCamZoomImg"):
        if needle not in wall:
            errors.append(f"www/wall.html: {needle} missing (camera zoom)")
    return errors


def check_notice_deck() -> list[str]:
    """Calm notice deck, journal, and toast/fridge-hint rewires."""
    errors: list[str] = []
    wall = (WWW / "wall.html").read_text(encoding="utf-8")
    for needle in (
        'id="noticeDeck"',
        "const Notice",
        'id="noticeLog"',
        "kw_notices",
        'id="noticeCount"',
        "nt-btn",
        'id="fridgeHint"',
        "window.Notify",
        "kw_notices_seen",
    ):
        if needle not in wall:
            errors.append(f"www/wall.html: {needle} missing (notice deck)")
    return errors


def check_smart_notices() -> list[str]:
    """Context-aware proactive notices: Smart layer + live expiry text."""
    errors: list[str] = []
    wall = (WWW / "wall.html").read_text(encoding="utf-8")
    for needle in (
        "Smart.once",
        "kw_smart_once",
        "Smart.quiet",
        "Smart.busy",
        "Smart.cooking",
        "buildExpireProactive",
        "истекает сегодня",
        "истекает завтра",
        "buildFeedProactive",
        "smartProactiveTick",
        "window.Smart",
        "Notice.act(",
        "actGet",
        "nl-act",
        "data-actid",
        "legacyActId",
        "renderNowModule",
        "nowModule",
        "nowTimersChips",
        "nowQTimers",
    ):
        if needle not in wall:
            errors.append(f"www/wall.html: {needle} missing (smart notices)")
    if 'const WALL_VER = "2027-01-02-i"' not in wall:
        errors.append("www/wall.html: WALL_VER must be 2027-01-02-i (smart notices)")
    return errors


def check_stock_audit() -> list[str]:
    """Daily stock audit script, HA package, wall notice, scanner review card."""
    errors: list[str] = []
    audit_py = SCRIPTS / "stock_audit.py"
    if not audit_py.is_file():
        errors.append("scripts/stock_audit.py missing")
    else:
        text = audit_py.read_text(encoding="utf-8")
        for needle in ("audit.json", "product_groups", "--dry-run"):
            if needle not in text:
                errors.append(f"scripts/stock_audit.py: {needle} missing")
        if "nutrition_store" not in text and "nutri" not in text:
            errors.append("scripts/stock_audit.py: nutrition_store/nutri missing")
    fix_py = SCRIPTS / "stock_fix.py"
    if not fix_py.is_file():
        errors.append("scripts/stock_fix.py missing")
    pkg = PACKAGES / "kitchen_audit.yaml"
    if not pkg.is_file():
        errors.append("packages/kitchen_audit.yaml missing")
    else:
        ptext = pkg.read_text(encoding="utf-8")
        for needle in ("kitchen_stock_audit_daily", "kitchen_product_fix_87c2e4b6f1d9"):
            if needle not in ptext:
                errors.append(f"packages/kitchen_audit.yaml: {needle} missing")
    wall = (WWW / "wall.html").read_text(encoding="utf-8")
    for needle in ("audit.json", "kw_audit_notified"):
        if needle not in wall:
            errors.append(f"www/wall.html: {needle} missing (stock audit notice)")
    scan = (WWW / "scan.html").read_text(encoding="utf-8")
    for needle in ("audit=1", "auditCard", "product_fix.json"):
        if needle not in scan:
            errors.append(f"www/scan.html: {needle} missing (audit review card)")
    return errors


def check_routine_layer() -> list[str]:
    """Inventory routine: counters, streak, evening summary, settings, audit praise."""
    errors: list[str] = []
    wall = (WWW / "wall.html").read_text(encoding="utf-8")
    for needle in (
        "Routine.log",
        "kw_routine_stats",
        "kw_routine_summary_day",
        "kw_routine_milestone",
        "routineMilestoneCheck",
        "День учёта",
        "routineSettingsCard",
        "buildRoutineNudge",
    ):
        if needle not in wall:
            errors.append(f"www/wall.html: {needle} missing (routine layer)")
    if 'const WALL_VER = "2027-01-02-i"' not in wall:
        errors.append("www/wall.html: WALL_VER must be 2027-01-02-i (routine layer)")
    if '<div class="tpl-head">\n        <h2>Оформление</h2>' not in wall:
        errors.append("www/wall.html: settings tpl-head wrapper missing before Оформление (screens leak out of main, nav pushed off-screen)")
    scan = (WWW / "scan.html").read_text(encoding="utf-8")
    for needle in ("Routine.log", "kw_routine_stats", "Спасибо", "auditFixedCount"):
        if needle not in scan:
            errors.append(f"www/scan.html: {needle} missing (routine layer)")
    return errors


def check_unified_style() -> list[str]:
    """Shared ui.css, docs/STYLE.md, and page links."""
    errors: list[str] = []
    ui = WWW / "ui.css"
    if not ui.is_file():
        errors.append("www/ui.css missing")
    else:
        ui_text = ui.read_text(encoding="utf-8")
        if "--accent:#A8C8FF" not in ui_text.replace(" ", ""):
            if "--accent:" not in ui_text or "#A8C8FF" not in ui_text:
                errors.append("www/ui.css: --accent:#A8C8FF missing")
    wall = (WWW / "wall.html").read_text(encoding="utf-8")
    for bad in ("Iowan", "--serif", 'id: "paper"'):
        if bad in wall:
            errors.append(f"www/wall.html: must not contain {bad!r}")
    if "ui.css?v=" not in wall:
        errors.append("www/wall.html: ui.css link missing")
    for page in ("wall.html", "storage.html", "scan.html", "cook.html", "recount.html", "kitchen.html", "map.html"):
        text = (WWW / page).read_text(encoding="utf-8")
        if "ui.css?v=" not in text:
            errors.append(f"www/{page}: ui.css link missing")
    style = ROOT / "docs" / "STYLE.md"
    if not style.is_file():
        errors.append("docs/STYLE.md missing")
    elif "Allowed components" not in style.read_text(encoding="utf-8"):
        errors.append("docs/STYLE.md: Allowed components missing")
    if ui.is_file():
        ui_compact = ui_text.replace(" ", "")
        for needle, why in (
            ("--chrome-top:52px", "density token --chrome-top:52px"),
            ("--chrome-nav:56px", "density token --chrome-nav:56px"),
            ("--tap:44px", "density token --tap:44px"),
        ):
            if needle not in ui_compact:
                errors.append(f"www/ui.css: {why} missing")
    wcompact = wall.replace(" ", "")
    if "min-height:var(--chrome-top)" not in wcompact:
        errors.append("www/wall.html: top bar must use min-height:var(--chrome-top)")
    if "min-height:var(--chrome-nav)" not in wcompact:
        errors.append("www/wall.html: bottom nav must use min-height:var(--chrome-nav)")
    if re.search(r"body\s*\{[^}]*font-size\s*:\s*16px", wall):
        errors.append("www/wall.html: body must not use font-size:16px (use var(--fs))")
    return errors


def check_anatomy_page() -> list[str]:
    """Generated isometric explainer (www/anatomy.html) and its build inputs."""
    errors: list[str] = []
    page_path = WWW / "anatomy.html"
    build = ROOT / "anatomy" / "build.mjs"
    kit = ROOT / "anatomy" / "kit" / "iso-kit.mjs"
    for path, what in ((page_path, "www/anatomy.html"), (build, "anatomy/build.mjs"), (kit, "anatomy/kit/iso-kit.mjs")):
        if not path.is_file():
            errors.append(f"{what}: missing")
    if not (ROOT / "anatomy" / "kit" / "LICENSE").is_file():
        errors.append("anatomy/kit/LICENSE: missing (MIT, wheresryan22/anatomy)")
    if page_path.is_file():
        page = page_path.read_text(encoding="utf-8")
        for needle, why in (
            ("an-readout", "live readout slot missing"),
            ("stock.json", "stock.json fetch missing"),
            ("audit.json", "audit.json fetch missing"),
            ('id="an-scan"', "СКАН button missing"),
            ('id="an-tick"', "ТИК button missing"),
            ('id="an-back"', "back link to wall.html (an-back) missing"),
            ('href="wall.html"', "back link target wall.html missing"),
            ("Кухонный комбайн", "figure title missing"),
            ('lang="ru"', "page language must be ru"),
        ):
            if needle not in page:
                errors.append(f"www/anatomy.html: {why}")
        solids = re.search(r'data-solids="(\d+)"', page)
        if not solids:
            errors.append("www/anatomy.html: data-solids marker missing")
        elif int(solids.group(1)) < 45:
            errors.append(f"www/anatomy.html: only {solids.group(1)} solids (Figure tier needs >= 45)")
    wall = (WWW / "wall.html").read_text(encoding="utf-8")
    if 'url:"anatomy.html' not in wall.replace(" ", ""):
        errors.append("www/wall.html: apps tile for anatomy.html missing")
    if 't:"Анатомия"' not in wall:
        errors.append("www/wall.html: apps tile title «Анатомия» missing")
    return errors


def check_voice_fast() -> list[str]:
    """Instant local voice answers for routine kitchen questions."""
    errors: list[str] = []
    pkg = ROOT / "packages" / "kitchen_voice_fast.yaml"
    script = ROOT / "scripts" / "kitchen_expiring.py"
    for path, what in ((pkg, "packages/kitchen_voice_fast.yaml"), (script, "scripts/kitchen_expiring.py")):
        if not path.is_file():
            errors.append(f"{what}: missing")
    if pkg.is_file():
        text = pkg.read_text(encoding="utf-8")
        for needle, why in (
            ("trigger: conversation", "local conversation triggers missing"),
            ("set_conversation_response", "set_conversation_response missing"),
            ("sensor.kitchen_expiring_text", "expiring sensor missing"),
            ("todo.get_items", "shopping list lookup missing"),
            ("script.kitchen_recipe_find", "recipe search call missing"),
            ("sensor.kitchen_menu_today", "menu sensor missing"),
            ("((у нас )?)", "hassil optional must use [..], not (..)?"),
        )[:-1]:
            if needle not in text:
                errors.append(f"packages/kitchen_voice_fast.yaml: {why}")
        if re.search(r"\([^)]*\)\?", text):
            errors.append("packages/kitchen_voice_fast.yaml: hassil optionals must be written as [word], not (word)? (silently never matches)")
        for needle in ("weather.get_forecasts", "binary_sensor.fridge_door_up", "states.person", "media_title",
                       "current_temperature"):
            if needle not in text:
                errors.append(f"packages/kitchen_voice_fast.yaml: {needle} missing (housey fast intents)")
    if script.is_file():
        body = script.read_text(encoding="utf-8")
        for needle in ("stock.json", "[:250]"):
            if needle not in body:
                errors.append(f"scripts/kitchen_expiring.py: {needle} missing")
    return errors


def check_stock_patch() -> list[str]:
    """Post-cook inventory: review applies deductions and stock.json is patched instantly."""
    errors: list[str] = []
    wall = (WWW / "wall.html").read_text(encoding="utf-8")
    for needle, why in (
        ('id="nowReviewOpen"', "now module review action missing"),
        ("Списать и закрыть", "review primary button label missing"),
        ("row._consume", "review row consume payload missing"),
        ("nowReviewOpen", "review state handler missing"),
    ):
        if needle not in wall:
            errors.append(f"www/wall.html: {why}")
    # cookReviewDone must actually POST consumes before clearing the review state
    i = wall.find('$("#cookReviewDone").addEventListener')
    j = wall.find("COOK_WH_CLEAR", i) if i >= 0 else -1
    if i < 0 or j < 0:
        errors.append("www/wall.html: cookReviewDone handler missing")
    elif wall.find("COOK_WH_CONSUME", i) > j:
        errors.append("www/wall.html: cookReviewDone must consume before clear")
    for name in ("stock_consume.py", "stock_inventory.py"):
        p = ROOT / "scripts" / name
        if not p.is_file() or "patch_stock(" not in p.read_text(encoding="utf-8"):
            errors.append(f"scripts/{name}: instant stock.json patch missing")
    return errors


def check_stock_backfill() -> list[str]:
    """OFF backfill script + scanner name fallback (barcode-named products)."""
    errors: list[str] = []
    p = ROOT / "scripts" / "stock_backfill.py"
    if not p.is_file():
        errors.append("scripts/stock_backfill.py: missing")
    else:
        body = p.read_text(encoding="utf-8")
        for needle, why in (
            ("product_name_fr", "localized OFF name fallback missing"),
            ("energy-kcal_100g", "kcal backfill missing"),
            ("files/productpictures/", "picture upload missing"),
            ("picture_file_name", "picture_file_name missing"),
            ("429", "OFF rate limit handling missing"),
        ):
            if needle not in body:
                errors.append(f"scripts/stock_backfill.py: {why}")
    scan = (WWW / "scan.html").read_text(encoding="utf-8")
    for needle, why in (
        ("product_name_fr,product_name_en", "scanner OFF fields lack localized names"),
        ("p.product_name_fr || p.product_name_en", "scanner name fallback missing"),
    ):
        if needle not in scan:
            errors.append(f"www/scan.html: {why}")
    return errors


def check_recipe_idea() -> list[str]:
    """Recipe idea pipeline: scripts, HA package, wall card, commit callback."""
    errors: list[str] = []
    for name, needles in (
        ("scripts/recipe_idea.py", ("def pick_from_library", "def generate", "COVERAGE_MIN = 0.8", "def cmd_mark", "def wish_matches_loose", "exclude=history[-12:]")),
        ("scripts/recipe_commit.py", ("def build_note", "def run_sync", "kitchen_recipe_idea_done_61f4a8c2e7b3", "sync_recipes.py")),
    ):
        p = ROOT / name
        if not p.is_file():
            errors.append(f"{name}: missing")
            continue
        body = p.read_text(encoding="utf-8")
        for needle in needles:
            if needle not in body:
                errors.append(f"{name}: {needle} missing (recipe idea)")
    wall_p = WWW / "wall.html"
    if wall_p.is_file():
        wt = wall_p.read_text(encoding="utf-8")
        for needle in ("kitchen_recipe_idea_new_5e7a1c9b3d24", "kitchen_recipe_idea_approve_8f2d4a6c1e90",
                       "kitchen_recipe_idea_reject_c3b9e2a7d501", "ideaCheckPending", 'id="nowQIdea"'):
            if needle not in wt:
                errors.append(f"www/wall.html: {needle} missing (recipe idea card)")
    pkg = PACKAGES / "kitchen_recipe_idea.yaml"
    if not pkg.is_file():
        errors.append("packages/kitchen_recipe_idea.yaml: missing")
    else:
        body = pkg.read_text(encoding="utf-8")
        for needle in ("kitchen_recipe_idea_new_5e7a1c9b3d24", "kitchen_recipe_idea_approve_8f2d4a6c1e90",
                       "kitchen_recipe_idea_reject_c3b9e2a7d501", "kitchen_recipe_idea_done_61f4a8c2e7b3",
                       "придумай [новый] рецепт"):
            if needle not in body:
                errors.append(f"packages/kitchen_recipe_idea.yaml: {needle} missing (recipe idea)")


def check_wall_wake_word():
    errors = []
    pkg = PACKAGES / "kitchen_wall_wake_word.yaml"
    if not pkg.is_file():
        errors.append("packages/kitchen_wall_wake_word.yaml: missing")
    else:
        body = pkg.read_text(encoding="utf-8")
        for needle in ("select.kitchen_wall_wake_word", "Hey Franky", 'option: "Hey Franky"',
                       "sensor.kitchen_wall_app_uptime", "binary_sensor.kitchen_wall_online",
                       "!= 'Hey Franky'"):
            if needle not in body:
                errors.append(f"packages/kitchen_wall_wake_word.yaml: {needle} missing (wake word guard)")
    return errors


def check_voice_stock():
    errors = []
    script = ROOT / "scripts" / "voice_stock.py"
    if not script.is_file():
        errors.append("scripts/voice_stock.py: missing")
    else:
        body = script.read_text(encoding="utf-8")
        for needle in ("voice_stock_pending.json", "def score_name", "def do_add", "def do_remove", "def ask_amount"):
            if needle not in body:
                errors.append(f"scripts/voice_stock.py: {needle} missing (voice stock)")
    pkg = PACKAGES / "kitchen_voice_stock.yaml"
    if not pkg.is_file():
        errors.append("packages/kitchen_voice_stock.yaml: missing")
    else:
        t = pkg.read_text(encoding="utf-8")
        for needle in ("kitchen_voice_stock", "добавь в запас {what}", "убери из запаса {what}", "первое", "отмена"):
            if needle not in t:
                errors.append(f"packages/kitchen_voice_stock.yaml: {needle} missing (voice stock)")
        if re.search(r"\([^)]*\)\?", t):
            errors.append("packages/kitchen_voice_stock.yaml: hassil optionals must be written as [word], not (word)? (silently never matches)")
    if (ROOT / "www" / "voice_stock_pending.json").exists() or (ROOT / "www" / "voice_stock.log").exists():
        errors.append("www/: voice stock runtime files must not be committed")
    return errors


CHECKS = [
    ("py-compile", check_py_compile),
    ("js-syntax", check_js_syntax),
    ("yaml", check_yaml),
    ("sanitisation", check_sanitisation),
    ("wall-card-script", check_wall_card_script),
    ("announce-script", check_announce_script),
    ("fridge-pick-script", check_fridge_pick_script),
    ("wall-page", check_wall_page),
    ("mascot-files", check_mascot_files),
    ("ux-kit", check_ux_kit),
    ("storage-plan", check_storage_plan),
    ("recipes-sync", check_recipes_sync),
    ("week-menu", check_week_menu),
    ("dashboard-redesign", check_dashboard_redesign),
    ("notice-deck", check_notice_deck),
    ("smart-notices", check_smart_notices),
    ("menu-sensors", check_menu_sensors),
    ("state-memory", check_state_memory),
    ("plan-binding", check_plan_binding),
    ("fed-clears-reminders", check_fed_clears_reminders),
    ("cook-log", check_cook_log),
    ("cook-cuisine", check_cook_cuisine),
    ("lamp-extras", check_lamp_extras),
    ("media-synth", check_media_synth),
    ("templates", check_templates),
    ("chrome-icons", check_chrome_icons),
    ("unified-style", check_unified_style),
    ("fridge-quick-mark", check_fridge_quick_mark),
    ("scan-fridge-draft", check_scan_fridge_draft),
    ("scan-flow", check_scan_flow),
    ("recipe-full-steps", check_recipe_full_steps),
    ("cook-precook", check_cook_precook),
    ("match-flags", check_match_flags),
    ("version-sync", check_version_sync),
    ("scan-sheet-compact", check_scan_sheet_compact),
    ("recipe-variants", check_recipe_variants),
    ("polling-efficiency", check_polling_efficiency),
    ("live-refresh", check_live_refresh),
    ("match-substitutes", check_match_substitutes),
    ("wall-smart-actions", check_wall_smart_actions),
    ("design-system", check_design_system),
    ("recipe-admin", check_recipe_admin),
    ("wall-camera-box", check_wall_camera_box),
    ("openclaw-vision", check_openclaw_vision),
    ("shop-tags", check_shop_tags),
    ("cooking-mode", check_cooking_mode),
    ("cook-ambience", check_cook_ambience),
    ("cook-duck", check_cook_duck),
    ("cook-timers", check_cook_timers),
    ("cook-state", check_cook_state),
    ("cook-voice-cmds", check_cook_voice_cmds),
    ("cook-ru-match", check_cook_ru_match),
    ("cook-voice-extras", check_cook_voice_extras),
    ("cook-vision", check_cook_vision),
    ("cook-assistant", check_cook_assistant),
    ("scale-step-text", check_scale_step_text),
    ("staples-batches", check_staples_batches),
    ("stock-audit", check_stock_audit),
    ("routine-layer", check_routine_layer),
    ("anatomy-page", check_anatomy_page),
    ("voice-fast", check_voice_fast),
    ("recipe-idea", check_recipe_idea),
    ("voice-stock", check_voice_stock),
    ("wall-wake-word", check_wall_wake_word),
    ("stock-patch", check_stock_patch),
    ("stock-backfill", check_stock_backfill),
]



def main(argv: list[str]) -> int:
    if "--list" in argv:
        for name, _ in CHECKS:
            print(name)
        return 0
    failed = 0
    for name, fn in CHECKS:
        try:
            problems = fn()
        except Exception as exc:  # noqa: BLE001 - a crashing check is a failing check
            problems = [f"check crashed: {type(exc).__name__}: {exc}"]
        if problems:
            failed += len(problems)
            for problem in problems:
                print(f"FAIL {name}: {problem}")
        else:
            print(f"ok   {name}")
    if failed:
        print(f"\n{failed} problem(s)")
        return 1
    print("\nall checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

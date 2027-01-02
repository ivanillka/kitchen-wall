"""Minimal fake Home Assistant server for Playwright layout tests (static www files + JSON fixtures)."""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

RECIPES = [
    {"k": "bliny", "t": "Блины на сыворотке", "s": "4", "tm": {"total": "35 min"},
     "tg": ["russian", "quick"], "cu": "Russian",
     "i": [["сыворотка", "500", "ml", 0], ["мука", "200", "g", 0]], "st": ["шаг 1", "шаг 2", "шаг 3"]},
    {"k": "panir", "t": "Панир", "s": "2", "tm": {"total": "30 min"},
     "tg": ["indian", "cheese"], "cu": "Indian",
     "i": [["молоко", "2", "l", 0]], "st": ["шаг 1", "шаг 2", "шаг 3"]},
]
# extra filler recipes so the list scrolls like the real 100+ library
for _i in range(1, 29):
    RECIPES.append({
        "k": f"dish-{_i}", "t": f"Тестовое блюдо {_i}", "s": "2", "tm": {"total": "20 min"},
        "tg": ["test"], "cu": "Test", "i": [["вода", "1", "l", 0]], "st": ["шаг 1", "шаг 2", "шаг 3"],
    })

MATCH = {
    "ts": "2026-12-30T12:00:00", "stock_entries": 48, "in_stock_products": 48,
    "recipes": {"bliny": {"h": 1, "t": 7, "p": 14}, "panir": {"h": 2, "t": 3, "p": 66}},
}


def wall_recipes(recipes):
    return [{"k": r.get("k"), "t": r.get("t"), "tm": r.get("tm"), "i": r.get("i")} for r in recipes]


def default_routes(wall_version: str) -> dict:
    return {
        "recipes.json": RECIPES,
        "recipes_wall.json": wall_recipes(RECIPES),
        "match.json": MATCH,
        "stock.json": [],
        "products.json": [],
        "version.json": {"v": wall_version, "wall": wall_version, "scan": wall_version, "cook": wall_version},
        "product_img.json": {},
        "week_menu.json": {"days": {}},
        "last_add.json": {}, "cooking.json": {}, "cook_timers.json": {}, "shopping_meta.json": {},
        "recipe_idea.json": {}, "audit.json": {}, "baby.json": {}, "wall_card.json": {},
        "announce.json": {}, "cook_state.json": {}, "cook_cmd.json": {}, "vision.json": {},
        "stats.json": {}, "fridge.json": {}, "product_fix.json": {}, "scan_history.json": {},
        "nutrition.json": {}, "kitchen.json": {}, "map.json": {"viewBox": "0 0 1080 1353", "items": [], "devices": [],
                    "rooms": [{"id": "living", "name": "Гостиная", "color": "#8fb7ff", "m2": 20,
                               "poly": [[0, 0], [300, 0], [300, 300], [0, 300]], "label": [150, 150]}]},
    }


class FakeServer:
    def __init__(self, www_dir, routes: dict):
        self.www_dir = www_dir
        self.routes = routes
        self.requests: list[tuple[str, str]] = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _send(self, status: int, body: bytes, ctype: str):
                self.send_response(status)
                self.send_header("Content-Type", ctype)
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):  # noqa: N802
                outer.requests.append(("GET", self.path))
                path = self.path.split("?")[0]
                name = path.rsplit("/", 1)[-1]
                if path.startswith(("/local/kitchen/img/", "/local/kitchen/cook_steps/", "/local/kitchen/icons/")):
                    return self._send(204, b"", "image/jpeg")
                if path == "/local/kitchen/zxing.min.js":
                    return self._send(200, b"", "application/javascript")
                if name == "wall-token.txt":
                    return self._send(200, b"test-token", "text/plain")
                if path.startswith("/local/kitchen/") or path.startswith("/kitchen/"):
                    if name in outer.routes:
                        return self._send(200, json.dumps(outer.routes[name], ensure_ascii=False).encode("utf-8"),
                                          "application/json; charset=utf-8")
                if path in ("/api/", "/api/states"):
                    return self._send(200, b"{}", "application/json")
                if path == "/favicon.ico":
                    return self._send(204, b"", "image/x-icon")
                if path.startswith("/kitchen/"):
                    rel = path[len("/kitchen/"):]
                else:
                    rel = path.lstrip("/")
                if rel == "":
                    rel = "wall.html"
                target = (outer.www_dir / rel).resolve()
                if not str(target).startswith(str(outer.www_dir.resolve())) or not target.is_file():
                    return self._send(404, b"not found", "text/plain")
                ctype = "text/html; charset=utf-8"
                if target.suffix == ".json":
                    ctype = "application/json; charset=utf-8"
                elif target.suffix == ".css":
                    ctype = "text/css; charset=utf-8"
                elif target.suffix == ".js":
                    ctype = "application/javascript; charset=utf-8"
                elif target.suffix == ".svg":
                    ctype = "image/svg+xml"
                return self._send(200, target.read_bytes(), ctype)

            def do_POST(self):  # noqa: N802
                outer.requests.append(("POST", self.path))
                length = int(self.headers.get("Content-Length") or 0)
                if length:
                    self.rfile.read(length)
                return self._send(200, json.dumps({"ok": True}).encode("utf-8"), "application/json")

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    def start(self):
        self.thread.start()
        return self

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()

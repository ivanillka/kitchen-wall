"""Unit tests for scripts/ha_health.py against a local stub HTTP server."""
import contextlib
import io
import json
import pathlib
import sys
import threading
import unittest
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import ha_health as hh  # noqa: E402


class Handler(BaseHTTPRequestHandler):
    files: dict = {}
    log: list = []

    def log_message(self, *args):  # silence
        pass

    def do_GET(self):  # noqa: N802
        Handler.log.append(self.path)
        path = self.path.split("?")[0]
        if path == "/api/":
            if self.headers.get("Authorization") == "Bearer good-token":
                self.send_response(200); self.end_headers(); self.wfile.write(b"{}")
            else:
                self.send_response(401); self.end_headers()
            return
        if path == "/api/system/info":
            self.send_response(401); self.end_headers(); self.wfile.write(b"{}")
            return
        body = Handler.files.get(path)
        if body is None:
            self.send_response(404); self.end_headers(); return
        self.send_response(200)
        self.send_header("Content-Type", "application/json" if path.endswith(".json") else "text/html")
        self.end_headers()
        self.wfile.write(body if isinstance(body, bytes) else body.encode("utf-8"))


class HaHealthTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.port = cls.httpd.server_address[1]
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()
        cls.url = f"http://127.0.0.1:{cls.port}"

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def setUp(self):
        self.now = datetime(2026, 12, 30, 12, 0, 0)
        self.fresh_ts = self.now.strftime("%Y-%m-%dT%H:%M:%S")
        Handler.files = self.good_files()
        Handler.log = []

    def good_files(self):
        return {
            "/local/kitchen/wall.html": '<script>const WALL_VER = "2026-12-28-p";</script>',
            "/local/kitchen/cook.html": "<html>cook</html>",
            "/local/kitchen/scan.html": "<html>scan</html>",
            "/local/kitchen/recipes.json": json.dumps([
                {"k": "bliny", "t": "Блины на сыворотке", "i": [["мука", "1", "g", 0]], "st": ["a", "b", "c"]},
                {"k": "panir", "t": "Панир", "i": [], "st": ["a", "b", "c"]},
            ]),
            "/local/kitchen/match.json": json.dumps({
                "ts": self.fresh_ts, "stock_entries": 10, "in_stock_products": 10,
                "recipes": {"bliny": {"h": 1, "t": 3, "p": 33}, "panir": {"h": 2, "t": 1, "p": 66}},
            }),
            "/local/kitchen/version.json": json.dumps({"v": "2026-12-28-p"}),
        }

    def test_healthy_deployment_has_no_problems(self):
        problems, metrics = hh.collect(self.url, now=self.now)
        self.assertEqual(problems, [])
        self.assertEqual(metrics["recipes"], 2)
        self.assertEqual(metrics["matched"], 2)
        self.assertIn("recipes.json", " ".join(Handler.log))
        self.assertIn("match.json", " ".join(Handler.log))

    def test_evaluate_local_flags_version_mismatch(self):
        files = self.good_files()
        files["/local/kitchen/version.json"] = json.dumps({"v": "2026-12-27-a"})
        Handler.files = files
        problems, _ = hh.collect(self.url, now=self.now)
        self.assertTrue(any("does not match" in p for p in problems), problems)

    def test_per_page_version_schema_accepts_scan_cook_bumps(self):
        files = self.good_files()
        files["/local/kitchen/version.json"] = json.dumps({
            "v": "2099-01-01-a", "wall": "2026-12-28-p",
            "scan": "2099-01-02-b", "cook": "2099-01-03-c",
        })
        Handler.files = files
        problems, _ = hh.collect(self.url, now=self.now)
        self.assertEqual(problems, [])

    def test_per_page_schema_flags_wall_mismatch_even_if_legacy_v_matches(self):
        files = self.good_files()
        files["/local/kitchen/version.json"] = json.dumps({
            "v": "2026-12-28-p", "wall": "2026-12-27-a",
            "scan": "2099-01-02-b", "cook": "2099-01-03-c",
        })
        Handler.files = files
        problems, _ = hh.collect(self.url, now=self.now)
        self.assertTrue(any("wall='2026-12-27-a'" in p for p in problems), problems)

    def test_evaluate_local_flags_stale_match(self):
        files = self.good_files()
        old = (self.now - timedelta(minutes=200)).strftime("%Y-%m-%dT%H:%M:%S")
        files["/local/kitchen/match.json"] = json.dumps({"ts": old, "recipes": {"bliny": {"p": 1}, "panir": {"p": 1}}})
        Handler.files = files
        problems, _ = hh.collect(self.url, now=self.now)
        self.assertTrue(any("stale" in p for p in problems), problems)

    def test_evaluate_local_flags_missing_and_duplicate_recipes(self):
        files = self.good_files()
        files["/local/kitchen/recipes.json"] = json.dumps([
            {"k": "bliny"}, {"k": "bliny"}, {"k": "novyy"},
        ])
        Handler.files = files
        problems, _ = hh.collect(self.url, now=self.now)
        self.assertTrue(any("duplicate keys" in p for p in problems), problems)
        self.assertTrue(any("misses 1 recipes" in p for p in problems), problems)

    def test_evaluate_local_flags_stale_match_ts_format(self):
        errs = hh.evaluate_local(
            'const WALL_VER = "x-y";',
            [{"k": "a"}],
            {"ts": "bad", "recipes": {"a": {"p": 1}}},
            {"v": "x-y"},
            now=self.now,
        )
        self.assertTrue(any("ts missing or unreadable" in e for e in errs), errs)

    def test_http_errors_are_reported(self):
        files = self.good_files()
        files.pop("/local/kitchen/cook.html")
        files["/local/kitchen/recipes.json"] = "not json"
        Handler.files = files
        problems, _ = hh.collect(self.url, now=self.now)
        self.assertTrue(any("cook.html: HTTP 404" in p for p in problems), problems)
        self.assertTrue(any("recipes.json: not valid JSON" in p for p in problems), problems)

    def test_token_ping_and_grocy_401_are_ok(self):
        tokfile = pathlib.Path(self.id().replace(".", "_") + "_token.txt")
        tokfile = pathlib.Path("/tmp") / tokfile
        tokfile.write_text("good-token\n", encoding="utf-8")
        try:
            problems, metrics = hh.collect(self.url, token_file=str(tokfile),
                                           grocy_url=self.url, now=self.now)
            self.assertEqual(problems, [])
            self.assertEqual(metrics["ha_api"], 200)
            self.assertEqual(metrics["grocy"], 401)
        finally:
            tokfile.unlink(missing_ok=True)

    def test_bad_token_is_reported(self):
        tokfile = pathlib.Path("/tmp/kw_bad_token.txt")
        tokfile.write_text("wrong-token\n", encoding="utf-8")
        try:
            problems, _ = hh.collect(self.url, token_file=str(tokfile), now=self.now)
            self.assertTrue(any("auth failed" in p for p in problems), problems)
        finally:
            tokfile.unlink(missing_ok=True)

    def test_main_quiet_prints_nothing_when_healthy(self):
        Handler.files = self.good_files()
        live_ts = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
        files = Handler.files
        files["/local/kitchen/match.json"] = json.dumps({"ts": live_ts, "recipes": {"bliny": {"p": 1}, "panir": {"p": 1}}})
        Handler.files = files
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = hh.main(["ha_health.py", "--url", self.url, "--quiet", "--grocy-url", self.url])
        self.assertEqual(rc, 0)
        self.assertEqual(buf.getvalue(), "")

    def test_main_prints_problems_and_exits_one(self):
        files = self.good_files()
        files.pop("/local/kitchen/wall.html")
        Handler.files = files
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = hh.main(["ha_health.py", "--url", self.url, "--grocy-url", self.url])
        self.assertEqual(rc, 1)
        self.assertIn("PROBLEMS", buf.getvalue())
        self.assertIn("wall.html: HTTP 404", buf.getvalue())

    def test_disk_usage_parser_handles_failure(self):
        self.assertIsNone(hh.disk_usage_percent("no-such-ssh-alias-xyz", "/"))

    def test_parse_match_ts_handles_z_and_naive(self):
        self.assertEqual(hh.parse_match_ts("2026-12-30T00:30:09"), datetime(2026, 12, 30, 0, 30, 9))
        self.assertIsNotNone(hh.parse_match_ts("2026-12-30T00:30:09Z"))
        self.assertIsNone(hh.parse_match_ts(""))


if __name__ == "__main__":
    unittest.main()

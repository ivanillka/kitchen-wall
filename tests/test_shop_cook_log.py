"""Unit tests for shopping_meta.py sidecar storage and cook_log.py helpers."""
import base64
import json
import os
import pathlib
import shutil
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
TMP = tempfile.mkdtemp(prefix="kw_shop_meta_")
os.environ["COOK_LOG_OUT"] = os.path.join(TMP, "cook_log.jsonl")

import shopping_meta as sm  # noqa: E402
import cook_log as cl  # noqa: E402


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


class ShoppingMetaTest(unittest.TestCase):
    def setUp(self):
        self.meta = pathlib.Path(TMP) / "shopping_meta.json"
        self.lock = self.meta.with_suffix(self.meta.suffix + ".lock")
        sm.META = self.meta
        sm.LOCK = self.lock

    def test_set_and_delete_uid(self):
        self.assertEqual(sm.set_uid("u1", "owner", "Блины")["ok"], True)
        data = json.loads(self.meta.read_text(encoding="utf-8"))
        self.assertEqual(data["by_uid"]["u1"]["by"], "owner")
        self.assertEqual(data["by_uid"]["u1"]["recipe"], "Блины")
        self.assertEqual(sm.del_uid("u1")["ok"], True)
        data = json.loads(self.meta.read_text(encoding="utf-8"))
        self.assertNotIn("u1", data["by_uid"])

    def test_empty_uid_is_rejected(self):
        self.assertEqual(sm.set_uid("", "x", "y"), {"ok": False, "error": "uid required"})
        self.assertEqual(sm.del_uid("")["ok"], False)

    def test_prune_keeps_only_live_uids(self):
        sm.set_uid("u1", "owner", "A")
        sm.set_uid("u2", "owner", "B")
        sm.prune_uids("u2")
        data = json.loads(self.meta.read_text(encoding="utf-8"))
        self.assertIn("u2", data["by_uid"])
        self.assertNotIn("u1", data["by_uid"])

    def test_text_tag(self):
        sm.set_text("Хлеб", "owner", "")
        data = json.loads(self.meta.read_text(encoding="utf-8"))
        self.assertEqual(data["by_text"]["хлеб"]["by"], "owner")


class CookLogHelpersTest(unittest.TestCase):
    def test_d64_decodes_base64_text(self):
        enc = base64.b64encode("Блины на сыворотке".encode("utf-8")).decode()
        self.assertEqual(cl.d64(enc), "Блины на сыворотке")
        self.assertEqual(cl.d64(""), "")

    def test_to_int_parses_floats_and_falls_back(self):
        self.assertEqual(cl.to_int("12"), 12)
        self.assertEqual(cl.to_int("12.9"), 12)
        self.assertEqual(cl.to_int("abc", 5), 5)
        self.assertEqual(cl.to_int("", 3), 3)

    def test_slugify_keeps_cyrillic_and_clips(self):
        self.assertEqual(cl.slugify("Блины на сыворотке!"), "блины-на-сыворотке")
        self.assertEqual(cl.slugify(""), "dish")
        self.assertLessEqual(len(cl.slugify("а" * 100)), 48)

    def test_read_entries_missing_file_is_empty(self):
        self.assertEqual(cl.read_entries(pathlib.Path(TMP) / "nope.jsonl"), [])


if __name__ == "__main__":
    unittest.main()

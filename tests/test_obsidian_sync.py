"""Unit tests for Obsidian recipe parsing and the sync_recipes merge rules."""
import os
import pathlib
import shutil
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
os.environ.setdefault("KITCHEN_WWW", tempfile.mkdtemp(prefix="kw_obs_"))

import obsidian_recipes as ob  # noqa: E402
import sync_recipes as sr  # noqa: E402

NOTE = """---
type: recipe
servings: "4"
prep_time: 10 min
cook_time: 20 min
total_time: 30 min
tags:
  - Food/Recipes/Russian
  - quick
---
# Блины на сыворотке

## Ингредиенты
- Сыворотка - 500 мл
- Мука - 200 г
- Яйцо - 1 шт (по желанию)
- Соль по вкусу

## Приготовление
1. Смешать всё венчиком.
2. Жарить на сковороде с двух сторон.
3. Подать горячими.
"""


class ParseTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = pathlib.Path(tempfile.mkdtemp(prefix="kw_obs_note_"))
        p = cls.tmp / "Bliny.md"
        p.write_text(NOTE, encoding="utf-8")
        cls.rec = ob.parse_recipe_file(p)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_slugify_transliterates_and_strips(self):
        self.assertEqual(ob.slugify("Блины на сыворотке"), "bliny-na-syvorotke")
        self.assertEqual(ob.slugify("Хлеб с лососем - по-Лазерсону"), "hleb-s-lososem-po-lazersonu")

    def test_front_matter_and_title(self):
        r = self.rec
        self.assertEqual(r["k"], "bliny-na-syvorotke")
        self.assertEqual(r["t"], "Блины на сыворотке")
        self.assertEqual(r["s"], "4")
        self.assertEqual(r["tm"], {"prep": "10 min", "cook": "20 min", "total": "30 min"})
        self.assertEqual(r["tg"], ["russian", "quick"])
        self.assertEqual(r["cu"], "Russian")

    def test_ingredients_amounts_units_and_optional_flag(self):
        i = self.rec["i"]
        self.assertEqual(i[0], ["сыворотка", "500", "ml", 0])
        self.assertEqual(i[1], ["мука", "200", "g", 0])
        self.assertEqual(i[2], ["яйцо", "1", "pcs", 1])
        self.assertEqual(i[3][3], 1)

    def test_steps_parsed_in_order(self):
        self.assertEqual(len(self.rec["st"]), 3)
        self.assertTrue(self.rec["st"][0].startswith("Смешать"))
        self.assertTrue(self.rec["st"][-1].startswith("Подать"))

    def test_schema_contract(self):
        r = self.rec
        for field in ("k", "t", "s", "tm", "tg", "i", "st"):
            self.assertIn(field, r)
        self.assertTrue(all(isinstance(row, list) and len(row) >= 3 for row in r["i"]))
        self.assertTrue(r["st"] and all(isinstance(s, str) and s for s in r["st"]))


class MergeTest(unittest.TestCase):
    def parsed(self, **over):
        base = {
            "k": "bliny-na-syvorotke", "t": "Блины на сыворотке", "s": "4",
            "tm": {"prep": "10 min", "cook": "20 min", "total": "30 min"},
            "tg": ["russian"], "cu": "Russian",
            "i": [["сыворотка", "500", "ml", 0]], "st": ["1", "2", "3"],
        }
        base.update(over)
        return base

    def test_existing_key_and_order_kept_and_metadata_filled(self):
        existing = [{"k": "stable-key", "t": "Блины на сыворотке", "s": "", "tm": {}, "tg": [],
                     "i": [["old", "1", "pcs", 0]], "st": ["old1", "old2", "old3", "old4"]}]
        out, stats = sr.merge([self.parsed()], existing)
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["k"], "stable-key")
        self.assertEqual(out[0]["s"], "4")
        self.assertEqual(out[0]["tg"], ["russian"])
        self.assertEqual(out[0]["tm"]["total"], "30 min")
        self.assertEqual(out[0]["st"], ["old1", "old2", "old3", "old4"])
        self.assertEqual(stats["updated"], ["Блины на сыворотке"])

    def test_renamed_note_does_not_drop_the_old_recipe(self):
        existing = [{"k": "old-key", "t": "Старое название", "s": "2", "tm": {}, "tg": [], "i": [], "st": ["1", "2", "3", "4"]}]
        out, stats = sr.merge([self.parsed(t="Новое название", k="novoe-nazvanie")], existing)
        self.assertEqual([r["k"] for r in out], ["old-key", "novoe-nazvanie"])
        self.assertEqual(out[0]["t"], "Старое название")
        self.assertIn("Новое название", stats["added"])

    def test_slug_collision_gets_numeric_suffix(self):
        existing = [{"k": "bliny-na-syvorotke", "t": "Блины на сыворотке", "s": "4", "tm": {}, "tg": [], "i": [], "st": ["1", "2", "3", "4"]}]
        out, stats = sr.merge([self.parsed(t="Совсем другое блюдо")], existing)
        self.assertEqual([r["k"] for r in out], ["bliny-na-syvorotke", "bliny-na-syvorotke-2"])
        self.assertEqual(stats["added"], ["Совсем другое блюдо"])

    def test_identical_note_is_unchanged(self):
        out, stats = sr.merge([self.parsed()], [self.parsed(k="same")])
        self.assertEqual(stats["unchanged"], 1)
        self.assertEqual(stats["updated"], [])
        self.assertEqual(out[0]["k"], "same")


if __name__ == "__main__":
    unittest.main()

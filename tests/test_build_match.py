"""Unit tests for scripts/build_match.py (ingredient normalisation and substitution families)."""
import os
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
os.environ.setdefault("GROCY_API_KEY", "test-key")
os.environ.setdefault("GROCY_URL", "http://127.0.0.1:9")
os.environ.setdefault("GROCERY_ALIASES", "/nonexistent")

import build_match as bm  # noqa: E402


class KeyAndNormTest(unittest.TestCase):
    def test_norm_lowercases_collapses_spaces_and_yo(self):
        self.assertEqual(bm.norm("  Яйцо   Куриное "), "яйцо куриное")
        self.assertEqual(bm.norm("Мёд"), "мед")

    def test_key_transliterates_and_strips_punctuation(self):
        self.assertEqual(bm.key("Молоко 3,2%"), "moloko 3 2")
        self.assertEqual(bm.key("Ёжик в тумане"), "ezhik v tumane")
        self.assertEqual(bm.key("Сыр  Моцарелла!"), "syr motsarella")
        self.assertEqual(bm.key("Молоко 3,2%"), "moloko 3 2")

    def test_canon_applies_synonyms(self):
        self.assertEqual(bm.canon("Яйцо"), "яйца")
        self.assertEqual(bm.canon("Мука пшеничная"), "мука")
        self.assertEqual(bm.canon("Лук"), "лук репчатый")
        self.assertEqual(bm.canon("Неизвестный продукт"), "неизвестный продукт")


class FamilyTest(unittest.TestCase):
    def test_family_of_resolves_kinds(self):
        self.assertEqual(bm.family_of(bm.key("Оливковое масло extra virgin")), "olive_oil")
        self.assertEqual(bm.family_of(bm.key("Масло сливочное")), "butter")
        self.assertEqual(bm.family_of(bm.key("Сыр Гауда")), "hard_cheese")
        self.assertEqual(bm.family_of(bm.key("Сыр Моцарелла")), "soft_cheese")
        self.assertEqual(bm.family_of(bm.key("Куриная грудка")), "chicken")
        self.assertEqual(bm.family_of(bm.key("Молоко 3,2%")), "milk")

    def test_family_of_unknown_is_none(self):
        self.assertIsNone(bm.family_of(bm.key("Нечто непонятное")))


class RowsTest(unittest.TestCase):
    def test_equipment_row_needs_no_amount_and_no_unit(self):
        self.assertTrue(bm.is_equipment_row(["Духовка", "", ""]))
        self.assertFalse(bm.is_equipment_row(["Мука", "200", "г"]))
        self.assertFalse(bm.is_equipment_row(["Мука", "", "г"]))

    def test_tap_water_is_always_have(self):
        self.assertTrue(bm.is_always_have("Вода"))
        self.assertFalse(bm.is_always_have("Молоко"))


if __name__ == "__main__":
    unittest.main()

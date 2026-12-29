"""Unit tests for scripts/recipe_idea.py (validation, units, matching, history cap)."""
import os
import pathlib
import shutil
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
WWW_TMP = tempfile.mkdtemp(prefix="kw_recipe_idea_")
os.environ["KITCHEN_WWW"] = WWW_TMP
os.environ["KITCHEN_SECRETS"] = "/nonexistent"

import recipe_idea as ri  # noqa: E402


def tearDownModule():
    shutil.rmtree(WWW_TMP, ignore_errors=True)


GOOD = {
    "title": "Творожная запеканка с яблоком",
    "servings": 2,
    "prep_time": "10 min",
    "cook_time": "30 min",
    "tags": ["breakfast"],
    "ingredients": [
        {"name": "Творог", "amount": "200", "unit": "г"},
        {"name": "Яблоко", "amount": "1", "unit": "шт"},
    ],
    "steps": [
        "Смешать творог с яйцом.",
        "Добавить нарезанное яблоко.",
        "Запекать 30 минут при 180 градусах.",
    ],
}


class UnitsAndTimesTest(unittest.TestCase):
    def test_fix_unit_maps_known_units(self):
        self.assertEqual(ri.fix_unit("г"), "г")
        self.assertEqual(ri.fix_unit("g"), "г")
        self.assertEqual(ri.fix_unit("ml"), "мл")
        self.assertEqual(ri.fix_unit("ст.л."), "ст. л.")
        self.assertEqual(ri.fix_unit("столовая ложка"), "ст. л.")
        self.assertEqual(ri.fix_unit(""), "шт")
        self.assertEqual(ri.fix_unit("неведомая единица"), "шт")

    def test_fix_amount_normalises_numbers(self):
        self.assertEqual(ri.fix_amount("2,5"), "2.5")
        self.assertEqual(ri.fix_amount("2.0"), "2")
        self.assertEqual(ri.fix_amount("по вкусу"), "")
        self.assertEqual(ri.fix_amount("1/2"), "1/2")

    def test_parse_times_sums_prep_and_cook(self):
        self.assertEqual(
            ri.parse_times({"prep_time": "15 min", "cook_time": "30"}),
            {"prep_time": "15 min", "cook_time": "30 min", "total_time": "45 min"},
        )
        self.assertEqual(ri.parse_times({"total_time": "40 мин"}), {"total_time": "40 min"})


class MatchingTest(unittest.TestCase):
    STOCK = [
        {"name": "Сыворотка", "a": 1, "d": 5},
        {"name": "Мука пшеничная", "a": 1, "d": 100},
        {"name": "Соль", "a": 1, "d": 400},
    ]
    RECIPE = {
        "k": "bliny", "t": "Блины на сыворотке",
        "i": [["сыворотка", "500", "ml", 0], ["мука", "200", "г", 0], ["соль", "1", "г", 0], ["яйцо", "1", "шт", 1]],
        "st": ["a", "b", "c"], "tm": {"total": "30 min"},
    }

    def test_stock_has_matches_ingredient_and_pantry(self):
        self.assertEqual(ri.stock_has("мука", self.STOCK), "Мука пшеничная")
        self.assertEqual(ri.stock_has("соль", self.STOCK), "базовое")
        self.assertEqual(ri.stock_has("сыворотка", self.STOCK), "Сыворотка")

    def test_score_recipe_full_coverage_ignores_optional(self):
        scored = ri.score_recipe(self.RECIPE, self.STOCK)
        self.assertEqual(scored["coverage"], 1.0)
        self.assertEqual(scored["missing"], [])
        self.assertEqual(sorted(scored["need"]), ["мука", "соль", "сыворотка"])

    def test_score_recipe_reports_missing_main_ingredient(self):
        scored = ri.score_recipe(self.RECIPE, [{"name": "Мука", "a": 1, "d": 10}])
        self.assertLess(scored["coverage"], 1.0)
        self.assertIn("сыворотка", str(scored["missing"]))

    def test_wish_matching(self):
        self.assertTrue(ri.wish_matches(self.RECIPE, "блины"))
        self.assertFalse(ri.wish_matches(self.RECIPE, "паста"))
        self.assertTrue(ri.wish_matches_loose(self.RECIPE, "сыворотк"))


class ValidationTest(unittest.TestCase):
    def test_validate_generated_accepts_good_payload(self):
        out, err = ri.validate_generated(GOOD, [])
        self.assertEqual(err, "")
        self.assertEqual(out["title"], GOOD["title"])
        self.assertEqual(out["total_time"], "40 min")
        self.assertEqual(len(out["steps"]), 3)

    def test_validate_generated_rejects_duplicate_title(self):
        out, err = ri.validate_generated(dict(GOOD, title="Блины на сыворотке"), [{"t": "Блины на сыворотке"}])
        self.assertIsNone(out)
        self.assertIn("similar", err)

    def test_validate_generated_rejects_short_steps(self):
        out, err = ri.validate_generated(dict(GOOD, steps=["один"]), [])
        self.assertIsNone(out)
        self.assertEqual(err, "fewer than 3 steps")

    def test_extract_json_reads_fenced_block(self):
        text = 'вот рецепт:\n```json\n{"a": 1, "b": [2]}\n```\nготово'
        self.assertEqual(ri.extract_json(text), {"a": 1, "b": [2]})


class HistoryTest(unittest.TestCase):
    def test_history_is_capped_at_50_titles(self):
        ri.save_history([f"Блюдо {i}" for i in range(60)])
        hist = ri.load_history()
        self.assertEqual(len(hist), 50)
        self.assertEqual(hist[0], "Блюдо 10")
        self.assertEqual(hist[-1], "Блюдо 59")


if __name__ == "__main__":
    unittest.main()

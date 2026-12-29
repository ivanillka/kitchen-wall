"""Unit tests for scripts/week_menu.py (candidate filter, repeat avoidance, history, baby calendar)."""
import os
import pathlib
import random
import sys
import unittest
from datetime import date

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
os.environ.setdefault("KITCHEN_WWW", "/nonexistent")

import week_menu as wm  # noqa: E402

STEPS = ["1", "2", "3", "4"]


class CandidatesTest(unittest.TestCase):
    def test_filters_short_and_non_dinner(self):
        recipes = [
            {"k": "short", "t": "Суп", "st": ["1"]},
            {"k": "ok", "t": "Суп овощной", "st": STEPS},
            {"k": "broth", "t": "Бульон куриный", "st": STEPS},
            {"k": "pasta", "t": "Паста с грибами", "st": STEPS},
        ]
        self.assertEqual([r["k"] for r in wm.candidates(recipes)], ["ok", "pasta"])


class PickMenuTest(unittest.TestCase):
    def test_picks_unique_dates_and_avoids_recent_keys(self):
        pool = [{"k": k, "t": f"Блюдо {k}", "st": STEPS} for k in ("a", "b", "c")]
        history = [["2027-01-02", "a", "Блюдо a"]]
        days, hist = wm.pick_menu(pool, history, date(2027, 1, 4), 2, random.Random(0))
        self.assertEqual([d["date"] for d in days], ["2027-01-04", "2027-01-05"])
        self.assertEqual([d["wd"] for d in days], ["Пн", "Вт"])
        keys = [d["k"] for d in days]
        self.assertEqual(len(set(keys)), 2)
        self.assertNotIn("a", keys)
        self.assertEqual(len(hist), 2)
        self.assertEqual(hist[0], ["2027-01-04", keys[0], f"Блюдо {keys[0]}"])

    def test_falls_back_when_no_choice_left(self):
        pool = [{"k": "a", "t": "Блюдо a", "st": STEPS}]
        days, _ = wm.pick_menu(pool, [["2027-01-02", "a", "Блюдо a"]], date(2027, 1, 4), 3, random.Random(1))
        self.assertEqual([d["k"] for d in days], ["a", "a", "a"])


class HistoryTest(unittest.TestCase):
    def test_prune_keeps_recent_valid_rows(self):
        hist = [["2026-11-01", "a", "A"], ["2027-01-01", "b", "B"], "junk", ["bad-date", "c", "C"]]
        self.assertEqual(wm.prune_history(hist, date(2027, 1, 10)), [["2027-01-01", "b", "B"]])

    def test_recent_keys_ignores_today_and_future(self):
        hist = [["2027-01-05", "z", "Z"], ["2027-01-02", "a", "A"], ["2026-12-01", "old", "Old"]]
        self.assertEqual(wm.recent_keys(hist, date(2027, 1, 5)), {"a"})


class BabyCalendarTest(unittest.TestCase):
    def test_parses_table_rows(self):
        text = "\n".join([
            "| День | Возраст | Блюдо | Порция | Заметка | Статус |",
            "| --- | --- | --- | --- | --- | --- |",
            "| Пн 05.01 | 9м | Каша овсяная | 150 г | утро | **ок** |",
        ])
        cal = wm.parse_baby_calendar(text)
        self.assertEqual(list(cal.keys()), ["05.01"])
        row = cal["05.01"]
        self.assertEqual(row["wd"], "Пн")
        self.assertEqual(row["dish"], "Каша овсяная")
        self.assertEqual(row["amt"], "150 г")
        self.assertEqual(row["flag"], "ок")


if __name__ == "__main__":
    unittest.main()

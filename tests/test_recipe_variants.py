"""Recipe variations: vault parser, sync merge, voice find, cook journal/state payloads."""
import contextlib
import io
import json
import os
import pathlib
import shutil
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
os.environ.setdefault("KITCHEN_WWW", tempfile.mkdtemp(prefix="kw_var_www_"))

import obsidian_recipes as ob  # noqa: E402
import sync_recipes as sr  # noqa: E402
import recipe_find as rf  # noqa: E402
import recipe_idea as ri  # noqa: E402

NOTE = """---
type: recipe
servings: "4"
total_time: 100 min
tags:
  - culinary/beef
---
# Пиканья целиком

## Ингредиенты
- пиканья - 1 кг
- соль - 2 ст. л.

## Технология
1. Разогреть духовку.
2. Запекать при 120 градусах.
3. Дать отдохнуть.

## Вариации

- **Бразильская на шампуре**: идея без шагов.
- **В фраере:** только короткая идея одним пунктом.

### Вариант: в эйр фраере
Эйр фраер годится только для стейков.

**Время:** 25 мин

#### Ингредиенты
- пиканья - 1 кг
- масло - 1 ч. л.

1. Нарезать стейки поперёк волокон.
2. Прогреть корзину до 200 °C.
3. Готовить 12 минут.

### Соус с хреном
1. Смешать сметану.
2. Добавить хрен по вкусу.

### Просто заметка
Текст без нумерованных шагов.
"""


class VariantParserTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = pathlib.Path(tempfile.mkdtemp(prefix="kw_var_note_"))
        p = cls.tmp / "Picanha.md"
        p.write_text(NOTE, encoding="utf-8")
        cls.rec = ob.parse_recipe_file(p)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_base_recipe_is_untouched(self):
        r = self.rec
        self.assertEqual(len(r["st"]), 3)
        self.assertTrue(r["st"][0].startswith("Разогреть"))
        self.assertNotIn("в эйр фраере", json.dumps(r["st"], ensure_ascii=False))

    def test_explicit_variant_keeps_steps_ingredients_and_time(self):
        vs = self.rec["variants"]
        self.assertEqual([v["name"] for v in vs], ["в эйр фраере", "Соус с хреном"])
        self.assertEqual(vs[0]["id"], "v-eyr-fraere")
        self.assertEqual(len(vs[0]["st"]), 3)
        self.assertTrue(vs[0]["st"][0].startswith("Нарезать стейки"))
        self.assertEqual(vs[0]["tm"], {"total": "25 мин"})
        self.assertEqual([row[0] for row in vs[0]["i"]], ["пиканья", "масло"])
        self.assertEqual(vs[0]["i"][1][1:3], ["1", "tsp"])

    def test_bare_h3_with_numbered_steps_is_a_variant_but_plain_headings_are_not(self):
        vs = self.rec["variants"]
        self.assertEqual(len(vs), 2)
        self.assertEqual(vs[1]["id"], "sous-s-hrenom")
        self.assertEqual(len(vs[1]["st"]), 2)
        self.assertNotIn("i", vs[1])
        self.assertNotIn("tm", vs[1])

    def test_recipe_without_variants_has_no_variants_key(self):
        p = self.tmp / "Plain.md"
        p.write_text("---\ntype: recipe\n---\n# Простое\n\n## Ингредиенты\n- мука - 1 кг\n\n"
                     "## Технология\n1. Смешать.\n2. Испечь.\n", encoding="utf-8")
        r = ob.parse_recipe_file(p)
        self.assertNotIn("variants", r)


class VariantMergeTest(unittest.TestCase):
    def parsed(self, **over):
        base = {
            "k": "pikanya", "t": "Пиканья", "s": "4", "tm": {"total": "100 min"}, "tg": ["beef"],
            "i": [["пиканья", "1", "kg", 0]], "st": ["1", "2", "3"],
            "variants": [{"id": "v-eyr-fraere", "name": "в эйр фраере", "st": ["a", "b"]}],
        }
        base.update(over)
        return base

    def test_variants_follow_the_vault_even_when_steps_stay_the_same(self):
        existing = [{"k": "pikanya", "t": "Пиканья", "s": "4", "tm": {}, "tg": [],
                     "i": [["пиканья", "1", "kg", 0]], "st": ["1", "2", "3"]}]
        out, stats = sr.merge([self.parsed()], existing)
        self.assertEqual(out[0]["variants"][0]["id"], "v-eyr-fraere")
        self.assertIn("Пиканья", stats["updated"])

    def test_removing_variants_from_the_note_clears_them(self):
        existing = [self.parsed()]
        parsed = self.parsed()
        parsed.pop("variants")
        out, _ = sr.merge([parsed], existing)
        self.assertNotIn("variants", out[0])


class VariantFindTest(unittest.TestCase):
    def setUp(self):
        self.tmp = pathlib.Path(tempfile.mkdtemp(prefix="kw_var_find_"))
        self.old = (rf.PATH, rf.OUT)
        rec = {"k": "pikanya", "t": "Пиканья целиком", "tm": {"total": "100 min"},
               "tg": ["beef"], "i": [["пиканья", "1", "kg", 0]], "st": ["1"],
               "variants": [{"id": "v-eyr-fraere", "name": "в эйр фраере", "st": ["a", "b"]}]}
        other = {"k": "bliny", "t": "Блины", "tm": {"total": "30 min"}, "tg": ["russian"],
                 "i": [["мука", "200", "g", 0]], "st": ["1"]}
        couch = {"k": "airfryer-chicken", "t": "Куриные ножки в эир фраере", "tm": {"total": "40 min"},
                 "tg": ["chicken"], "i": [["курица", "1", "kg", 0]], "st": ["1"]}
        (self.tmp / "recipes.json").write_text(json.dumps([couch, rec, other], ensure_ascii=False), encoding="utf-8")
        rf.PATH = str(self.tmp / "recipes.json")
        rf.OUT = str(self.tmp / "recipe_find.json")

    def tearDown(self):
        rf.PATH, rf.OUT = self.old
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_find(self, *words):
        argv = sys.argv
        out = io.StringIO()
        sys.argv = ["recipe_find.py", *words]
        try:
            with contextlib.redirect_stdout(out):
                rf.main()
        finally:
            sys.argv = argv
        data = json.loads((self.tmp / "recipe_find.json").read_text(encoding="utf-8"))
        return out.getvalue(), data

    def test_variant_name_finds_the_recipe_and_auto_opens_it(self):
        for words in (("найди", "рецепт", "пиканья", "в", "эйр", "фраере"), ("фраере",), ("в", "фраере")):
            text, data = self.run_find(*words)
            self.assertEqual(data["auto"], "1", (words, data))
            self.assertEqual(data["matches"][0]["k"], "pikanya")
            self.assertEqual(data["matches"][0]["variant"], "в эйр фраере")
            self.assertIn("вариант: в эйр фраере", text)
            self.assertIn("Пиканья", text)

    def test_unrelated_query_still_misses(self):
        text, data = self.run_find("нетакого")
        self.assertEqual(data["auto"], "")
        self.assertIn("не нашла", text)

    def test_library_wish_matching_sees_variant_names(self):
        rec = {"t": "Пиканья целиком", "i": [["пиканья", "1", "kg", 0]], "tg": ["beef"],
               "variants": [{"id": "v-eyr-fraere", "name": "в эйр фраере", "st": ["a"]}]}
        self.assertTrue(ri.wish_matches(rec, "в эйр фраере"))
        self.assertTrue(ri.wish_matches_loose(rec, "фраере"))
        self.assertFalse(ri.wish_matches(rec, "блины"))


class VariantPayloadScriptsTest(unittest.TestCase):
    def test_cook_log_records_variant(self):
        import base64
        import subprocess
        tmp = pathlib.Path(tempfile.mkdtemp(prefix="kw_var_log_"))
        env = dict(os.environ, COOK_LOG_OUT=str(tmp / "log.jsonl"), COOK_LOG_PHOTOS=str(tmp / "photos"),
                   COOK_LOG_IMG=str(tmp / "img"))
        b64 = lambda x: base64.b64encode(x.encode()).decode()
        args = ["555", "pikanya", b64("Пиканья"), "1797950000", "30", "3", "1", "5", b64(""), b64(""), "0", "", "0",
                b64("в эйр фраере")]
        r = subprocess.run([sys.executable, str(ROOT / "scripts" / "cook_log.py"), *args],
                           env=env, capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        entry = json.loads((tmp / "log.jsonl").read_text(encoding="utf-8").strip())
        self.assertEqual(entry["variant"], "в эйр фраере")
        shutil.rmtree(tmp, ignore_errors=True)

    def test_cooking_and_cook_state_carry_variant(self):
        import base64
        import subprocess
        tmp = pathlib.Path(tempfile.mkdtemp(prefix="kw_var_state_"))
        b64 = lambda x: base64.b64encode(x.encode()).decode()
        # cook_state.py optional 7th arg
        out = tmp / "cook_state.json"
        env = dict(os.environ, COOK_STATE_OUT=str(out))
        r = subprocess.run([sys.executable, str(ROOT / "scripts" / "cook_state.py"), "pikanya", b64("Пиканья"),
                            "1", "3", "1", b64(""), b64("в эйр фраере")], env=env, capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        data = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(data["variant"], "в эйр фраере")
        self.assertEqual(data["total"], 3)
        # cooking.py optional 4th arg; done preserves the variant when not passed again
        script = str(ROOT / "scripts" / "cooking.py")
        cook_out = tmp / "cooking.json"
        env = dict(os.environ)
        import importlib
        import cooking as ck
        importlib.reload(ck)
        ck.OUT = cook_out
        ck.LOCK = tmp / "cooking.json.lock"
        old = sys.argv
        try:
            sys.argv = ["cooking.py", "start", "pikanya", b64("Пиканья"), b64("в эйр фраере")]
            with contextlib.redirect_stdout(io.StringIO()):
                ck.main()
            d = json.loads(cook_out.read_text(encoding="utf-8"))
            self.assertEqual(d["state"], "cooking")
            self.assertEqual(d["variant"], "в эйр фраере")
            sys.argv = ["cooking.py", "done", "pikanya", b64("Пиканья"), ""]
            with contextlib.redirect_stdout(io.StringIO()):
                ck.main()
            d = json.loads(cook_out.read_text(encoding="utf-8"))
            self.assertEqual(d["state"], "review")
            self.assertEqual(d["variant"], "в эйр фраере")
        finally:
            sys.argv = old
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()


class WallRecipeIndexTest(unittest.TestCase):
    def test_wall_index_keeps_only_fields_the_wall_uses(self):
        recipes = [
            {"k": "bliny", "t": "Блины", "s": "4", "tm": {"total": "35 min"},
             "tg": ["russian"], "cu": "Russian", "src": "vault",
             "i": [["мука", "200", "g", 0]], "st": ["шаг 1", "шаг 2"], "variants": []},
            {"k": "empty", "t": "Пусто"},
        ]
        lite = sr.wall_index(recipes)
        self.assertEqual(lite[0], {"k": "bliny", "t": "Блины", "tm": {"total": "35 min"},
                                   "i": [["мука", "200", "g", 0]]})
        self.assertEqual(lite[1], {"k": "empty", "t": "Пусто"})
        self.assertNotIn("st", lite[0])

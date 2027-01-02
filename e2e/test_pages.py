"""Real-browser (Playwright Chromium) layout tests for the Kitchen Wall pages on a 1007x602 tablet viewport.

Run: python -m unittest discover -s e2e -v   (needs `pip install playwright && playwright install chromium`)
"""
from __future__ import annotations

import pathlib
import re
import shutil
import sys
import unittest

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "scripts"))

import server as fake  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

WALL_VERSION = re.search(r'const WALL_VER = "([^"]+)"',
                         (ROOT / "www" / "wall.html").read_text(encoding="utf-8")).group(1)


def launch_browser(pw):
    """Prefer Playwright's bundled Chromium; fall back to a system Chrome/Chromium when offline."""
    try:
        return pw.chromium.launch()
    except Exception:  # noqa: BLE001
        for name in ("chromium", "chromium-browser", "google-chrome"):
            exe = shutil.which(name)
            if exe:
                return pw.chromium.launch(executable_path=exe)
        raise


class E2EBase(unittest.TestCase):
    @classmethod
    def route_overrides(cls):
        return {}

    @classmethod
    def setUpClass(cls):
        cls.routes = fake.default_routes(WALL_VERSION)
        cls.routes.update(cls.route_overrides())
        cls.srv = fake.FakeServer(ROOT / "www", cls.routes).start()
        cls.pw = sync_playwright().start()
        cls.browser = launch_browser(cls.pw)

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()
        cls.srv.stop()

    def open_page(self, path: str):
        ctx = self.browser.new_context(viewport={"width": 1007, "height": 602}, locale="ru-RU")
        self.addCleanup(ctx.close)
        ctx.add_init_script("window.WebSocket = function(){ return { send(){}, close(){} }; };")
        page = ctx.new_page()
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
        def _on_console(m):
            if m.type != "error":
                return
            # Chromium blocks navigator.vibrate until the first user gesture; not an app error
            if "Blocked call to navigator.vibrate" in m.text:
                return
            errors.append(f"console: {m.text}")
        page.on("console", _on_console)
        page.goto(f"{self.srv.url}/kitchen/{path}", wait_until="load")
        page.wait_for_timeout(500)
        return page, errors


class CookLayoutTest(E2EBase):
    def test_recipe_list_starts_high_and_search_results_stay_visible(self):
        page, errors = self.open_page("cook.html")
        self.assertEqual(errors, [])
        self.assertEqual(page.locator("#rows .card").count(), 30)
        rows_top = page.locator("#rows").bounding_box()["y"]
        self.assertLess(rows_top, 240, f"recipe list starts too low: {rows_top}px")
        first_card = page.locator("#rows .card").first.bounding_box()
        self.assertLess(first_card["y"] + first_card["height"], 602,
                        "first recipe card is below the fold")
        # no horizontal scrolling on the tablet viewport
        overflow = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
        self.assertLessEqual(overflow, 1, f"horizontal overflow: {overflow}px")
        # the filter button row is a single compact line (no chip wall)
        self.assertEqual(page.locator("#view .chip").count(), 0)

        page.fill("#q", "молоко")
        page.wait_for_timeout(100)
        self.assertEqual(page.locator("#rows .card").count(), 1)
        self.assertEqual(page.locator("#fltN").inner_text(), "1 из 30")
        card = page.locator("#rows .card").first.bounding_box()
        self.assertLess(card["y"] + card["height"], 602, "search result hidden below the fold")
        self.assertIn("Панир", page.locator("#rows .card").first.inner_text())
        self.assertEqual(errors, [])

    def test_filter_sheet_flow_in_real_browser(self):
        page, errors = self.open_page("cook.html")
        page.click("#fltOpen")
        self.assertTrue(page.locator("#fltsheet").is_visible())
        page.click('#chips .chip[data-tag="quick"]')
        self.assertEqual(page.locator("#rows .card").count(), 1)
        self.assertIn("· 1", page.locator("#fltOpen").inner_text())
        page.click("#fltDone")
        self.assertFalse(page.locator("#fltsheet").is_visible())
        self.assertIn("quick", page.locator("#fltActive").inner_text())
        page.click("#fltActive .chip")
        self.assertEqual(page.locator("#rows .card").count(), 30)
        self.assertEqual(page.locator("#fltN").inner_text(), "30 из 30")
        self.assertEqual(errors, [])

    def test_live_refresh_adds_recipe_without_reload(self):
        page, errors = self.open_page("cook.html")
        self.assertEqual(page.locator("#rows .card").count(), 30)
        fresh = dict(fake.RECIPES[0], k="novyy-sup", t="Новый суп", tg=["test"], cu="Test")
        self.routes["recipes.json"] = fake.RECIPES + [fresh]
        try:
            page.evaluate("refreshRecipes()")
            page.wait_for_timeout(300)
            self.assertEqual(page.locator("#rows .card").count(), 31)
            self.assertIn("31 из 31", page.locator("#fltN").inner_text())
        finally:
            self.routes["recipes.json"] = fake.RECIPES
        self.assertEqual(errors, [])


class WallLayoutTest(E2EBase):
    def test_wall_boots_and_multi_select_works_with_real_clicks(self):
        page, errors = self.open_page("wall.html")
        self.assertEqual(errors, [])
        self.assertIn(WALL_VERSION, page.title())
        page.wait_for_selector("#smartList", state="attached")
        page.evaluate("""() => {
            SNAP.stock = [{ id: 1, name: 'Молоко', a: 1, d: 1 }];
            SNAP.shopping = [{ t: 'Хлеб', done: false, uid: 'u1' }];
            renderSmartList();
        }""")
        rows = page.locator("#smartList .srow")
        self.assertEqual(rows.count(), 2)
        self.assertTrue(page.locator("#selBar").is_hidden())
        page.locator("#smartList .srow", has_text="Молоко").locator(".srow-tick").click()
        page.locator("#smartList .srow", has_text="Хлеб").locator(".srow-tick").click()
        self.assertTrue(page.locator("#selBar").is_visible())
        self.assertEqual(page.locator("#selN").inner_text(), "Выбрано: 2")
        self.assertTrue(page.locator("#selShop").is_visible())
        page.evaluate("document.getElementById('selShop').click()")
        page.wait_for_timeout(150)
        shop = page.evaluate("SNAP.shopping.map(s => s.t)")
        self.assertEqual(shop, ["Хлеб", "Молоко"])
        # bulk shopping clears the expired rows; a selected shopping row stays selected
        self.assertEqual(page.locator("#selN").inner_text(), "Выбрано: 1")
        self.assertTrue(page.locator("#selShop").is_hidden())
        page.evaluate("document.getElementById('selClear').click()")
        self.assertTrue(page.locator("#selBar").is_hidden())
        # the tick target is big enough to tap on the tablet
        box = page.locator("#smartList .srow .srow-tick").first.bounding_box()
        self.assertGreaterEqual(round(box["width"]), 40)
        self.assertGreaterEqual(round(box["height"]), 40)
        self.assertEqual(errors, [])


class ScanSheetLayoutTest(E2EBase):
    @classmethod
    def route_overrides(cls):
        return {
            "products.json": [{"id": 1, "name": "Яйца", "u": "шт", "g": "Молочное и яйца",
                               "d": 28, "ao": 21, "k": 143}],
            "stock.json": [{"id": 1, "name": "Яйца", "a": 2, "u": "шт", "due": "2027-01-26", "d": 27,
                            "batches": [{"a": 2, "due": "2027-01-26"}]}],
            "scan_history.json": {"products": {"1": {"shelf": 28, "open": 21, "life": 4}}},
        }

    def test_scanned_product_sheet_is_compact_and_shows_status_first(self):
        page, errors = self.open_page("scan.html")
        page.wait_for_selector("#tiles .tile")
        page.locator("#tiles .tile", has_text="Яйца").first.click()
        page.wait_for_timeout(400)
        self.assertEqual(errors, [])
        status = page.locator("#sheetState")
        self.assertTrue(status.is_visible())
        text = status.inner_text()
        self.assertIn("в запасе: 2 шт", text)
        self.assertIn("до 26.01", text)
        self.assertGreaterEqual(float(page.evaluate("getComputedStyle(document.getElementById('sheetState')).fontSize").rstrip("px")), 15)
        self.assertLess(status.bounding_box()["y"], page.locator("#sheetName").bounding_box()["y"],
                        "status line must come before the product name")
        self.assertNotIn("в запасе", page.locator("#sheetFacts").inner_text())
        sheet = page.locator("#stock").bounding_box()
        self.assertLessEqual(sheet["height"], 450, f"sheet too tall: {sheet}")
        scroll = page.evaluate("(() => { const s = document.getElementById('stock'); return s.scrollHeight - s.clientHeight; })()")
        self.assertLessEqual(scroll, 1, "sheet needs scrolling")
        self.assertLessEqual(page.locator("#sheetHero").bounding_box()["width"], 48)
        self.assertLessEqual(page.locator("#sqty").bounding_box()["width"], 140)
        # 2027-01-02 live design: primary action is full width and 64px tall, secondary row 52px below both columns
        primary = page.locator("#actAddPrimary").bounding_box()
        self.assertGreaterEqual(primary["height"], 56)
        self.assertLessEqual(primary["height"], 70)
        self.assertGreaterEqual(primary["width"], 900)
        self.assertLessEqual(page.locator("#actEat").bounding_box()["height"], 56)
        self.assertGreaterEqual(page.locator("#actEat").bounding_box()["height"], 46)
        cols = page.evaluate("getComputedStyle(document.querySelector('#stock .shCols')).gridTemplateColumns")
        self.assertEqual(len(cols.split()), 2, f"expected two columns, got {cols}")
        qty_bottom = page.locator("#qtyMain").bounding_box()["y"] + page.locator("#qtyMain").bounding_box()["height"]
        self.assertGreater(primary["y"], qty_bottom, "action zone must sit below the quantity block, full width")
        self.assertTrue(page.locator("#newHint").is_hidden())
        self.assertTrue(page.locator("#newHintTitle").count() == 1)


VAR_RECIPE = {
    "k": "pikanya-test", "t": "Пиканья целиком", "s": "4", "tm": {"total": "100 min"},
    "tg": ["beef"], "cu": "Brazilian",
    "i": [["пиканья", "1", "kg", 0], ["соль", "2", "tbsp", 0]],
    "st": ["Базовый шаг один", "Базовый шаг два"],
    "variants": [{
        "id": "v-eyr-fraere", "name": "в эйр фраере",
        "st": ["Фраер шаг один", "Фраер шаг два", "Фраер шаг три"],
        "i": [["пиканья", "1", "kg", 0], ["соль", "2", "tbsp", 0], ["масло", "1", "tsp", 0]],
        "tm": {"total": "25 min"},
    }],
}


class VariantCookTest(E2EBase):
    @classmethod
    def route_overrides(cls):
        return {"recipes.json": [VAR_RECIPE], "match.json": {"ts": "m1", "in_stock_products": 0, "recipes": {}}}

    def test_variant_is_picked_before_cooking_and_drives_the_overlay(self):
        page, errors = self.open_page("cook.html")
        page.locator("#rows .card .row").first.click()
        page.wait_for_selector("#rcpVars")
        self.assertEqual(page.locator("#rcpVars .chip").count(), 2)
        self.assertEqual(page.locator(".steplist li").count(), 2)
        page.locator("#rcpVars .chip", has_text="в эйр фраере").click()
        page.wait_for_timeout(150)
        self.assertEqual(page.locator(".steplist li").count(), 3)
        self.assertEqual(page.locator("#ings li").count(), 3)
        page.click("#startCook")
        self.assertTrue(page.locator("#precook").is_visible())
        self.assertTrue(page.locator("#pcVar").is_visible())
        self.assertEqual(page.locator("#pcVarChips .chip").count(), 2)
        self.assertEqual(page.locator("#pcVarChips .chip.on").inner_text(), "в эйр фраере")
        self.assertEqual(page.locator("#pcIng li").count(), 3)
        self.assertFalse(page.locator("#cook").is_visible())
        page.click("#pcGo")
        page.wait_for_timeout(200)
        self.assertTrue(page.locator("#cook").is_visible())
        self.assertEqual(page.locator("#cookPos").inner_text(), "1 / 3")
        self.assertIn("в эйр фраере", page.locator("#cookTitle").inner_text())
        self.assertIn("Фраер шаг один", page.locator("#cookText").inner_text())
        self.assertEqual(page.evaluate("document.documentElement.scrollWidth - window.innerWidth <= 1"), True)
        self.assertEqual(errors, [])

    def test_wall_style_cook_link_opens_the_picker_instead_of_cooking(self):
        page, errors = self.open_page("cook.html")
        page.goto(f"{self.srv.url}/kitchen/cook.html?cook=1#pikanya-test", wait_until="load")
        page.wait_for_timeout(600)
        self.assertTrue(page.locator("#precook").is_visible())
        self.assertFalse(page.locator("#cook").is_visible())
        self.assertEqual(page.locator("#pcVarChips .chip").count(), 2)
        self.assertEqual(errors, [])


class VersionContractTest(E2EBase):
    @classmethod
    def route_overrides(cls):
        return {}

    def test_scan_or_cook_version_bump_does_not_reload_wall(self):
        # a fresh scan/cook version, a legacy global v bump, while wall matches WALL_VERSION
        self.routes["version.json"] = {
            "v": "2099-01-01-a", "wall": WALL_VERSION,
            "scan": "2099-01-02-b", "cook": "2099-01-03-c",
        }
        page, errors = self.open_page("wall.html")
        navs = []
        page.on("framenavigated", lambda f: navs.append(f.url) if f == page.main_frame else None)
        page.wait_for_timeout(1500)
        self.assertEqual(errors, [])
        self.assertEqual(navs, [], "wall reloaded because of scan/cook/legacy version keys")
        self.assertIn(WALL_VERSION, page.title())
        hrefs = page.eval_on_selector_all('a[href^="scan.html?v="]', "els => els.map(e => e.getAttribute('href'))")
        self.assertTrue(hrefs, "no versioned scan links found")
        self.assertTrue(all("v=2099-01-02-b" in h for h in hrefs), hrefs)
        self.assertEqual(page.evaluate('pageVer("scan")'), "2099-01-02-b")
        self.assertEqual(page.evaluate('pageVer("cook")'), "2099-01-03-c")


if __name__ == "__main__":
    unittest.main()

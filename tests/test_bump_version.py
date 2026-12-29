"""Unit tests for scripts/bump_version.py (single source of truth for WALL_VER)."""
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import bump_version as bv  # noqa: E402

WALL = 'const WALL_VER = "2026-12-28-p";\n<link href="ui.css?v=2026-12-28-p">\n'
CHECK = (
    '("wall.html", "icons.js?v=2026-12-28-p"),\n'
    '("cook.html", "icons.js?v=2026-12-24-f"),\n'
    'if \'const WALL_VER = "2026-12-28-p"\' not in wall:\n'
    '    errors.append("www/wall.html: WALL_VER must be 2026-12-28-p")\n'
)


class VersionSyncTest(unittest.TestCase):
    def test_current_version(self):
        self.assertEqual(bv.current_version(WALL), "2026-12-28-p")
        self.assertIsNone(bv.current_version("no version here"))

    def test_synced_fixtures_pass(self):
        self.assertEqual(bv.check_sync(WALL, CHECK), [])

    def test_stale_wall_token_fails(self):
        broken = WALL + '<script src="icons.js?v=2026-12-27-a"></script>\n'
        errs = bv.check_sync(broken, CHECK)
        self.assertTrue(any("stale version tokens" in e for e in errs), errs)

    def test_stale_check_needle_fails(self):
        broken = CHECK + 'errors.append("WALL_VER must be 2026-12-27-a")\n'
        errs = bv.check_sync(WALL, broken)
        self.assertTrue(any("needles disagree" in e for e in errs), errs)

    def test_other_page_asset_token_is_not_a_wall_version(self):
        # cook.html icons keep their own asset version and must not trip the wall gate
        self.assertEqual(bv.check_wall_tokens(CHECK), {"2026-12-28-p"})

    def test_bump_replaces_wall_version_only(self):
        wall2, check2 = bv.bump_texts(WALL, CHECK, "2026-12-28-p", "2026-12-29-a")
        self.assertIn('const WALL_VER = "2026-12-29-a"', wall2)
        self.assertNotIn("2026-12-28-p", wall2)
        self.assertIn("2026-12-29-a", check2)
        self.assertIn("2026-12-24-f", check2)
        self.assertEqual(bv.check_sync(wall2, check2), [])

    def test_bump_to_same_version_is_noop(self):
        self.assertEqual(bv.bump_texts(WALL, CHECK, "2026-12-28-p", "2026-12-28-p"), (WALL, CHECK))

    def test_repo_files_are_in_sync(self):
        wall = (ROOT / "www" / "wall.html").read_text(encoding="utf-8")
        check = (ROOT / "scripts" / "ci" / "check.py").read_text(encoding="utf-8")
        self.assertEqual(bv.check_sync(wall, check), [])


if __name__ == "__main__":
    unittest.main()

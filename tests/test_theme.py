"""Light, dark and auto on both pages, one constant design.

The shared Operator Notebook spec (design-tokens v1.1.0): a segmented
Light | Dark | Auto toggle, auto follows prefers-color-scheme, the choice
persists in a cookie on .yatintaluja.com with localStorage as fallback, and
an inline head script sets data-theme before CSS paints so there is no flash.
Light keeps the original design; dark is the operator console alternate.
"""

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PAGES = [ROOT / "web" / "index.html", ROOT / "web" / "analysis" / "index.html"]


class Theme(unittest.TestCase):
    def test_both_pages_carry_the_same_toggle(self):
        for page in PAGES:
            html = page.read_text()
            self.assertIn('<div class="theme-toggle" role="group" aria-label="Colour theme">', html, page)
            self.assertIn('aria-label="Colour theme"', html, page)
            for choice in ("light", "dark", "auto"):
                self.assertIn(f'data-theme-choice="{choice}"', html, page)
            self.assertIn("aria-pressed", html, page)

    def test_no_flash_head_script_runs_before_the_style(self):
        for page in PAGES:
            html = page.read_text()
            self.assertLess(html.index("prefers-color-scheme"), html.index("<style>"), page)
            self.assertIn("data-theme", html[: html.index("<style>")], page)

    def test_choice_persists_across_subdomains_with_a_fallback(self):
        for page in PAGES:
            html = page.read_text()
            self.assertIn("domain=.yatintaluja.com", html, page)
            self.assertIn("localStorage.setItem('theme'", html, page)
            # The per-site key stays as a legacy fallback for older visits.
            self.assertIn("nifty-theme", html, page)

    def test_dark_tokens_are_scoped_to_the_root(self):
        # An unscoped [data-theme="dark"] also matches the Dark button itself
        # and paints its label in dark-mode ink on the light surface.
        for page in PAGES:
            html = page.read_text()
            self.assertIn(':root[data-theme="dark"]{', html, page)
            self.assertIn("data-theme-choice", html[: html.index("<style>")], page)
            self.assertNotIn('\n  [data-theme="dark"]{', html, page)

    def test_shared_token_names_exist(self):
        for page in PAGES:
            html = page.read_text()
            for token in ("--bg", "--surface", "--ink", "--muted", "--accent",
                          "--clay", "--sage", "--line"):
                self.assertIn(token + ":", html, f"{page} missing {token}")


if __name__ == "__main__":
    unittest.main()

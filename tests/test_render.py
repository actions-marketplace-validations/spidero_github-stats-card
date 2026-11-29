"""Render every card in every theme from sample data and check the SVG output."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

from github_cards.cards import load_cards
from github_cards.themes import THEMES

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SAMPLE = os.path.join(ROOT, "samples", "spidero.json")
NS = "{http://www.w3.org/2000/svg}"


def texts(svg):
    return [t.text or "" for t in ET.fromstring(svg).iter(f"{NS}text")]


class TestRender(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(SAMPLE, encoding="utf-8") as f:
            cls.data = json.load(f)
        cls.cards = load_cards()

    def test_sample_has_every_card(self):
        self.assertEqual(set(self.cards), set(self.data))

    def test_every_card_every_theme_is_valid_svg(self):
        for name, mod in self.cards.items():
            for theme in THEMES:
                with self.subTest(card=name, theme=theme):
                    svg = mod.render(self.data[name], theme, {})
                    root = ET.fromstring(svg)  # well-formed XML
                    self.assertEqual(root.tag, f"{NS}svg")
                    self.assertTrue(any(texts(svg)), "card has no text")

    def test_content_visible_without_animation(self):
        # Regression: nothing may start hidden (opacity: 0 outside @keyframes)
        for name, mod in self.cards.items():
            svg = mod.render(self.data[name], "light", {})
            css = svg.split("<style>", 1)[1].split("</style>", 1)[0]
            outside_keyframes = css.split("@keyframes")[0]
            self.assertNotIn("opacity: 0", outside_keyframes, name)

    def test_title_option_and_escaping(self):
        svg = self.cards["stats"].render(self.data["stats"], "dark", {"title": "A & <B>"})
        self.assertIn("A & <B>", texts(svg))

    def test_hide_stats_rows(self):
        svg = self.cards["stats"].render(self.data["stats"], "light", {"hide": ["issues", "private"]})
        joined = " ".join(texts(svg))
        self.assertNotIn("Issues:", joined)
        self.assertNotIn("Private contributions", joined)
        self.assertIn("Pull requests:", joined)

    def test_hide_languages_recomputes(self):
        data = self.data["languages"]
        first = data["languages"][0]["name"]
        svg = self.cards["languages"].render(data, "light", {"hide": [first]})
        self.assertNotIn(first, texts(svg))

    def test_org_without_members(self):
        data = dict(self.data["org"], members=None)
        svg = self.cards["org"].render(data, "light", {})
        self.assertNotIn("Members:", " ".join(texts(svg)))

    def test_activity_styles(self):
        mod, data = self.cards["activity"], self.data["activity"]
        for style in ("line", "years"):
            for years in (0, 1, 3, 8):
                with self.subTest(style=style, years=years):
                    svg = mod.render(data, "dark", {"activity_style": style, "activity_years": years})
                    ET.fromstring(svg)
                    self.assertIn("<path", svg)
        joined = " ".join(texts(mod.render(data, "light", {"activity_style": "years", "activity_years": 2})))
        self.assertIn("Jan", joined)
        self.assertIn(f"{data['today'][:4]}:", joined)  # legend: newest year

    def test_activity_legend_wraps(self):
        mod, data = self.cards["activity"], self.data["activity"]
        short = ET.fromstring(mod.render(data, "light", {"activity_style": "years", "activity_years": 2}))
        long = ET.fromstring(mod.render(data, "light", {"activity_style": "years", "activity_years": 10}))
        self.assertGreater(int(long.get("height")), int(short.get("height")))

    def test_stars_edge_cases(self):
        mod = self.cards["stars"]
        cases = {
            "no stars": {"today": "2026-11-29", "repos": [{"name": "a/b", "total": 0, "points": []}]},
            "one day": {"today": "2026-11-29", "repos": [{"name": "a/b", "total": 1, "points": [["2026-11-29", 1]]}]},
            "five repos": {"today": "2026-11-29", "repos": [
                {"name": f"owner/repository-{i}", "total": 10 * i, "points": [["2024-01-01", 1], ["2026-01-01", 10 * i]]}
                for i in range(1, 6)]},
        }
        heights = {}
        for name, data in cases.items():
            with self.subTest(case=name):
                svg = mod.render(data, "dark", {})
                heights[name] = int(ET.fromstring(svg).get("height"))
                self.assertIn("a/b: " if name != "five repos" else "owner/repository-5: 50", " ".join(texts(svg)))
        self.assertGreater(heights["five repos"], heights["one day"])  # legend wraps

    def test_credit_toggle(self):
        from github_cards import svg as svgmod
        try:
            svgmod.SHOW_CREDIT = False
            svg = self.cards["stats"].render(self.data["stats"], "light", {})
            self.assertNotIn("spidero/github-stats-card", texts(svg))
        finally:
            svgmod.SHOW_CREDIT = True


class TestCLI(unittest.TestCase):
    def run_cli(self, *args):
        return subprocess.run([sys.executable, "-m", "github_cards", *args],
                              cwd=ROOT, capture_output=True, text=True)

    def test_data_mode_writes_files(self):
        with tempfile.TemporaryDirectory() as out:
            r = self.run_cli("--data", SAMPLE, "--cards", "all", "--org", "x", "--star-repos", "x",
                             "--themes", "light,dark,transparent", "x", out)
            self.assertEqual(r.returncode, 0, r.stderr)
            files = set(os.listdir(out))
            for card in load_cards():
                self.assertIn(f"github-{card}.svg", files)
                self.assertIn(f"github-{card}-dark.svg", files)
                self.assertIn(f"github-{card}-transparent.svg", files)

    def test_all_skips_org_without_org_option(self):
        with tempfile.TemporaryDirectory() as out:
            r = self.run_cli("--data", SAMPLE, "--cards", "all", "x", out)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertNotIn("github-org.svg", os.listdir(out))
            self.assertNotIn("github-stars.svg", os.listdir(out))

    def test_activity_both_writes_two_files(self):
        with tempfile.TemporaryDirectory() as out:
            r = self.run_cli("--data", SAMPLE, "--cards", "activity", "--activity-style", "both", "x", out)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(sorted(os.listdir(out)), ["github-activity-dark.svg", "github-activity-years-dark.svg",
                                                       "github-activity-years.svg", "github-activity.svg"])

    def test_errors(self):
        self.assertNotEqual(self.run_cli("--data", SAMPLE, "--cards", "nope", "x", "/tmp").returncode, 0)
        self.assertNotEqual(self.run_cli("--data", SAMPLE, "--themes", "nope", "x", "/tmp").returncode, 0)
        self.assertNotEqual(self.run_cli("--data", SAMPLE, "--colors", "accent=red", "x", "/tmp").returncode, 0)
        self.assertNotEqual(self.run_cli("--data", SAMPLE, "--activity-style", "bars", "x", "/tmp").returncode, 0)
        self.assertNotEqual(self.run_cli("--data", SAMPLE, "--activity-years", "-1", "x", "/tmp").returncode, 0)
        self.assertNotEqual(self.run_cli("--data", SAMPLE, "--cards", "stars", "--star-repos", "a,b,c,d,e,f",
                                         "x", "/tmp").returncode, 0)


if __name__ == "__main__":
    unittest.main()

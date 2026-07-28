"""Tests that the docs and the shipped website tell the truth about the code.

CLAUDE.md requires the vendored copy under docs/assets/py to match code_decoder/
byte for byte, and docs/assets/demos.js to hold what the translators produce
today. Those invariants used to rely on someone remembering; these tests check.
"""

import filecmp
import json
import re
import unittest
from pathlib import Path

from code_decoder.core import available_languages, get_translator, translate

ROOT = Path(__file__).resolve().parent.parent
README = ROOT / "README.md"
PKG = ROOT / "code_decoder"
VENDOR = ROOT / "docs" / "assets" / "py" / "code_decoder"
MANIFEST = ROOT / "docs" / "assets" / "py" / "manifest.txt"
DEMOS = ROOT / "docs" / "assets" / "demos.js"


def load_demos():
    raw = DEMOS.read_text()
    body = raw[raw.index("{") : raw.rstrip().rstrip(";").rindex("}") + 1]
    return json.loads(body)["demos"]


class TestVendoredCopy(unittest.TestCase):
    """docs/assets/py is what the in-browser decoder actually runs."""

    def test_vendored_tree_matches_the_package(self):
        ours = sorted(p.relative_to(PKG) for p in PKG.rglob("*.py"))
        theirs = sorted(p.relative_to(VENDOR) for p in VENDOR.rglob("*.py"))
        self.assertEqual(
            ours, theirs, "vendored file list differs — re-vendor docs/assets/py"
        )
        for rel in ours:
            with self.subTest(file=str(rel)):
                self.assertTrue(
                    filecmp.cmp(PKG / rel, VENDOR / rel, shallow=False),
                    f"{rel} differs from the vendored copy — re-vendor docs/assets/py",
                )

    def test_manifest_lists_every_vendored_file(self):
        listed = [l.strip() for l in MANIFEST.read_text().splitlines() if l.strip()]
        actual = sorted(
            str(p.relative_to(VENDOR.parent)) for p in VENDOR.rglob("*.py")
        )
        self.assertEqual(sorted(listed), actual, "manifest.txt is out of date")


class TestPreRenderedDemos(unittest.TestCase):
    """demos.js is shown to every visitor before the runtime even loads."""

    def test_every_demo_matches_what_the_translator_produces(self):
        for key, entry in load_demos().items():
            with self.subTest(language=key):
                path = ROOT / "examples" / entry["file"]
                code = path.read_text()
                self.assertEqual(
                    entry["code"], code, f"demos.js code for {key} is stale"
                )
                self.assertEqual(
                    entry["english"],
                    translate(code, language=key, filename=entry["file"]),
                    f"demos.js translation for {key} is stale — regenerate it",
                )

    def test_demos_cover_every_registered_language(self):
        self.assertEqual(sorted(load_demos()), sorted(available_languages()))


class TestSiteHero(unittest.TestCase):
    """The hero panel hardcodes a translation — the first thing a visitor reads."""

    def hero_entries(self):
        src = (ROOT / "docs" / "assets" / "app.js").read_text()
        start = src.index("var HERO = [")
        block = src[start : src.index("];", start)]
        pattern = (
            r"\{\s*code:\s*(?P<q>['\"])(?P<code>.*?)(?P=q),\s*\n?\s*depth:\s*\d+,"
            r"\s*marker:\s*\".*?\",\s*\n?\s*english:\s*(?P<q2>['\"])(?P<eng>.*?)(?P=q2)\s*\}"
        )
        entries = []
        for m in re.finditer(pattern, block, re.S):
            code = re.sub(r"<[^>]+>", "", m.group("code"))
            code = code.replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")
            unescape = lambda s: s.replace("\\'", "'").replace('\\"', '"')  # noqa: E731
            entries.append((unescape(code), unescape(m.group("eng"))))
        return entries

    def test_hero_english_is_what_the_decoder_really_says(self):
        entries = self.hero_entries()
        self.assertTrue(entries, "could not parse the HERO array out of app.js")
        source = "\n".join(code for code, _ in entries) + "\n"
        produced = [
            re.sub(r"^(\d+\.|[a-z]+\)|[-–])\s*", "", line.strip())
            for line in translate(source, language="python").splitlines()[2:]
            if line.strip()
        ]
        self.assertEqual(
            len(produced), len(entries),
            "the hero's code and its steps are no longer one-to-one",
        )
        for (code, english), real in zip(entries, produced):
            with self.subTest(code=code.strip()[:40]):
                self.assertEqual(
                    english, real,
                    "the hero panel on the site quotes English the decoder no "
                    "longer produces — update docs/assets/app.js",
                )


class TestReadme(unittest.TestCase):
    def setUp(self):
        self.text = README.read_text()

    def test_quoted_example_source_matches_the_real_file(self):
        shown = re.search(r"```js\n(.*?)```", self.text, re.S).group(1)
        self.assertEqual(
            shown, (ROOT / "examples" / "cart.js").read_text(),
            "the cart.js listing in README.md no longer matches the real file",
        )

    def test_quoted_output_matches_the_real_output(self):
        shown = re.search(r"```text\n(.*?)```", self.text, re.S).group(1)
        real = translate(
            (ROOT / "examples" / "cart.js").read_text(), filename="cart.js"
        )
        for line in shown.splitlines():
            if not line.strip() or line.strip() == "...":
                continue  # the README deliberately elides the middle
            with self.subTest(line=line[:60]):
                self.assertIn(
                    line, real, "README.md quotes output the tool no longer produces"
                )

    def test_language_table_matches_the_registry(self):
        rows = []
        for line in self.text.splitlines():
            cells = [c.strip() for c in line.split("|")[1:-1]]
            if len(cells) != 4 or cells[0] in ("Language", "") or "---" in cells[0]:
                continue
            rows.append(tuple(c.strip("`") for c in cells))
        self.assertEqual(len(rows), len(available_languages()))
        self.assertEqual(
            sorted(name for _, name, _, _ in rows),
            sorted(available_languages()),
            "the README language table does not list exactly the registered languages",
        )
        for display, name, extensions, example in rows:
            with self.subTest(language=name):
                translator = get_translator(name)
                shown = {e.strip(" `") for e in extensions.split(",")}
                self.assertEqual(
                    shown, set(translator.extensions),
                    f"README extensions for {name} do not match the translator",
                )
                self.assertTrue((ROOT / example).exists(), f"{example} does not exist")


if __name__ == "__main__":
    unittest.main()

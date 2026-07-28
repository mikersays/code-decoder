"""Cross-language invariants: translate() must never raise, never crawl, and
never return nothing — whatever it is fed, in whatever language.

These run every registered translator against the same nasty inputs, so a new
language is covered the moment it is registered.
"""

import time
import unittest

from code_decoder.core import available_languages, translate

LANGUAGES = available_languages()

# Kept modest so the whole suite still finishes in seconds. The failures these
# guard against were 13-23 seconds, so the budget does not need to be tight.
BUDGET_SECONDS = 2.0

NASTY_INPUTS = {
    "empty": "",
    "only blank lines": "\n" * 200,
    "one very long line": "x = " + "a" * 6_000,
    "nested parens": "x = " + "(" * 3_000 + "1" + ")" * 3_000,
    "nested brackets": "x = " + "[" * 3_000 + "1" + "]" * 3_000,
    "nested braces": "{" * 3_000 + "}" * 3_000,
    "unterminated text": 'x = "' + "a" * 6_000,
    "unterminated block comment": "/*" + "*" * 3_000,
    "closed run of stars": "/*" + "*" * 3_000 + "*/",
    "many comment openers": "/*" * 3_000,
    "unterminated backtick": "x = `" + "a" * 3_000,
    "long addition chain": "x = " + " + ".join(["a"] * 3_000),
    "wrapped call that never closes": "f(\n" * 3_000,
    "brace on its own line, repeated": "int f()\n{\n" * 500,
    "stacked redirects": "cmd " + "> f.log " * 1_500,
    "high bytes": bytes(range(256)).decode("latin-1") * 20,
    "null bytes": "\x00" * 4_000,
    "windows line endings": "if x:\r\n\tprint(1)\r\n" * 200,
    "tabs and unicode": "\t\U0001f642 = \xfcn\xefc\xf6d\xe9 # \u2603\n" * 200,
}


class TestNeverRaises(unittest.TestCase):
    def test_every_language_survives_every_nasty_input(self):
        # One pass checks all three promises at once: no exception, some text
        # back, and no pathological slowdown. (Timing here rather than in a
        # second pass keeps the whole suite quick.)
        for label, code in NASTY_INPUTS.items():
            for language in LANGUAGES:
                with self.subTest(language=language, input=label):
                    start = time.perf_counter()
                    try:
                        out = translate(code, language=language)
                    except Exception as exc:  # noqa: BLE001 - that is the point
                        self.fail(f"{language} raised {type(exc).__name__}: {exc}")
                    elapsed = time.perf_counter() - start
                    self.assertIsInstance(out, str)
                    self.assertTrue(out.strip(), "produced no text at all")
                    self.assertLess(
                        elapsed,
                        BUDGET_SECONDS,
                        f"{language} took {elapsed:.1f}s on {label!r}",
                    )

    def test_detection_never_raises_on_junk(self):
        for label, code in NASTY_INPUTS.items():
            with self.subTest(input=label):
                try:
                    translate(code)
                except Exception as exc:  # noqa: BLE001
                    if type(exc).__name__ != "UnknownLanguageError":
                        self.fail(f"detection raised {type(exc).__name__}: {exc}")


if __name__ == "__main__":
    unittest.main()

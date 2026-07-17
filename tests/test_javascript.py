"""Tests for the JavaScript plain-English translator."""

import unittest

import code_decoder  # noqa: F401  (importing registers every language)
from code_decoder.core import detect_language, translate


def js(code):
    return translate(code, language="javascript")


class TestJavaScriptTranslator(unittest.TestCase):
    def test_console_log_displays_message(self):
        out = js('console.log("Hello there");').lower()
        self.assertIn("display", out)
        self.assertIn("hello there", out)
        self.assertIn("screen", out)

    def test_const_and_let_declarations(self):
        out = js("const price = 10;\nlet count = 3;").lower()
        self.assertIn("a value called 'price'", out)
        self.assertIn("a value called 'count'", out)
        self.assertIn("10", out)
        self.assertIn("3", out)

    def test_function_declaration(self):
        out = js("function greet(name) {\n  return name;\n}").lower()
        self.assertIn("set of instructions called 'greet'", out)
        self.assertIn("'name'", out)
        self.assertIn("hand back", out)

    def test_arrow_function_one_line(self):
        out = js("const double = (n) => n * 2;").lower()
        self.assertIn("set of instructions called 'double'", out)
        self.assertIn("hands back", out)
        self.assertIn("'n' times 2", out)

    def test_if_else_condition_in_words(self):
        out = js(
            'if (age >= 18) {\n  console.log("adult");\n} else {\n'
            '  console.log("minor");\n}'
        ).lower()
        self.assertIn("if 'age' is at least 18", out)
        self.assertIn("otherwise", out)

    def test_classic_for_loop_repeats_n_times(self):
        out = js("for (let i = 0; i < 5; i++) {\n  console.log(i);\n}").lower()
        self.assertIn("repeat", out)
        self.assertIn("5 times", out)

    def test_for_of_loop(self):
        out = js("for (const item of basket) {\n  console.log(item);\n}").lower()
        self.assertIn("for each item in", out)
        self.assertIn("'basket'", out)
        self.assertIn("'item'", out)

    def test_while_loop(self):
        out = js("while (count > 0) {\n  count--;\n}").lower()
        self.assertIn("as long as 'count' is more than 0", out)
        self.assertIn("repeat", out)
        self.assertIn("decrease 'count' by 1", out)

    def test_array_and_push(self):
        out = js('const fruits = ["apple", "pear"];\nfruits.push("plum");').lower()
        self.assertIn("a list called 'fruits'", out)
        self.assertIn('"apple"', out)
        self.assertIn("add", out)
        self.assertIn("end of the list 'fruits'", out)

    def test_foreach_map_and_filter(self):
        out = js(
            "nums.forEach(n => console.log(n));\n"
            "const doubled = nums.map(n => n * 2);\n"
            "const small = nums.filter(n => n < 10);"
        ).lower()
        self.assertIn("for each item in the list 'nums'", out)
        self.assertIn("new list called 'doubled'", out)
        self.assertIn("turning it into", out)
        self.assertIn("only the items", out)
        self.assertIn("'n' is less than 10", out)

    def test_template_literal_filled_in(self):
        out = js("console.log(`Total: ${total}`);").lower()
        self.assertIn("total:", out)
        self.assertIn("filled in", out)
        self.assertIn("'total'", out)

    def test_class_with_constructor_and_method(self):
        code = (
            "class Dog {\n"
            "  constructor(name) {\n"
            "    this.name = name;\n"
            "  }\n"
            "  bark() {\n"
            "    return this.name;\n"
            "  }\n"
            "}"
        )
        out = js(code).lower()
        self.assertIn("blueprint called 'dog'", out)
        self.assertIn("making dogs", out)
        self.assertIn("new one is created", out)
        self.assertIn("ability called 'bark'", out)

    def test_async_await_fetch(self):
        code = (
            "async function load(url) {\n"
            "  const res = await fetch(url);\n"
            "  return res;\n"
            "}"
        )
        out = js(code).lower()
        self.assertIn("wait", out)
        self.assertIn("request data from", out)

    def test_try_catch(self):
        code = (
            "try {\n"
            "  risky();\n"
            "} catch (err) {\n"
            '  console.error("oops");\n'
            "}"
        )
        out = js(code).lower()
        self.assertIn("try", out)
        self.assertIn("wrong", out)
        self.assertIn("'err'", out)

    def test_import_and_export(self):
        out = js(
            "import { add } from './math.js';\nexport default add;"
        ).lower()
        self.assertIn("bring in", out)
        self.assertIn("'add'", out)
        self.assertIn("./math.js", out)
        self.assertIn("available to other programs", out)

    def test_ternary_and_strict_equality(self):
        out = js('const label = size === 10 ? "big" : "small";').lower()
        self.assertIn("if 'size' is exactly equal to 10", out)
        self.assertIn('"big"', out)
        self.assertIn("otherwise", out)
        self.assertIn('"small"', out)

    def test_increment_and_plus_equals(self):
        out = js("score++;\nscore += 5;").lower()
        self.assertIn("increase 'score' by 1", out)
        self.assertIn("increase 'score' by 5", out)

    def test_comments_become_notes(self):
        out = js("// add tax next\nconst tax = 2; // in dollars")
        self.assertIn('Note from the programmer: "add tax next"', out)
        self.assertIn('Note from the programmer: "in dollars"', out)

    def test_garbage_input_does_not_crash(self):
        garbage = "@@@ ~~ ??!! ((((( \x00\x01 }}}} `unterminated\nwat wat wat ["
        out = js(garbage)
        self.assertIsInstance(out, str)
        self.assertTrue(out.strip())
        # Unknown lines are quoted back rather than mistranslated.
        self.assertIn("wat wat wat", out)

    def test_no_jargon_in_typical_output(self):
        code = (
            "let n = 0;\n"
            "for (let i = 0; i < 3; i++) {\n"
            "  n += i;\n"
            "}\n"
            "console.log(`sum is ${n}`);"
        )
        out = js(code).lower()
        for banned in (
            "instantiate", "iterate", "boolean", "increment", "decrement",
            "invoke", "parameter", "concatenate",
        ):
            self.assertNotIn(banned, out)

    def test_nesting_is_indented_deeper(self):
        code = (
            "function check(x) {\n"
            "  if (x > 1) {\n"
            '    console.log("big");\n'
            "  }\n"
            "}"
        )
        out = js(code)
        lines = out.splitlines()
        fn_line = next(l for l in lines if "instructions called 'check'" in l)
        if_line = next(l for l in lines if "is more than 1" in l)
        log_line = next(l for l in lines if '"big"' in l)
        indent = lambda l: len(l) - len(l.lstrip())
        self.assertGreater(indent(if_line), indent(fn_line))
        self.assertGreater(indent(log_line), indent(if_line))

    def test_autodetection_picks_javascript(self):
        code = (
            "const items = [];\n"
            "let total = 0;\n"
            "function addItem(name) {\n"
            "  items.push(name);\n"
            "  total += 1;\n"
            "}\n"
            "items.forEach(i => console.log(i));\n"
            "if (total !== 0) {\n"
            "  console.log(`we have ${total}`);\n"
            "}"
        )
        self.assertEqual(detect_language(code), "javascript")

    def test_filename_extension_detection(self):
        self.assertEqual(detect_language("anything", filename="app.mjs"), "javascript")
        self.assertEqual(detect_language("anything", filename="widget.jsx"), "javascript")


if __name__ == "__main__":
    unittest.main()

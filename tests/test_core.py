"""Tests for the shared core: outline rendering and the line-joining pre-passes."""

import unittest

from code_decoder.core import (
    Explanation,
    join_multiline_strings,
    join_wrapped_lines,
    translate,
)


class TestExplanationRendering(unittest.TestCase):
    def test_markers_nest_by_depth(self):
        exp = Explanation("Intro:")
        exp.add(0, "top")
        exp.add(1, "middle")
        exp.add(2, "deep")
        rendered = exp.render()
        self.assertIn("1. top", rendered)
        self.assertIn("a) middle", rendered)
        self.assertIn("- deep", rendered)

    def test_letters_do_not_repeat_past_twenty_six(self):
        exp = Explanation()
        exp.add(0, "parent")
        for n in range(1, 29):
            exp.add(1, f"child {n}")
        lines = exp.render().splitlines()
        markers = [line.strip().split(")")[0] for line in lines if ")" in line]
        self.assertEqual(len(markers), len(set(markers)), "a marker was reused")
        self.assertIn("z", markers)
        self.assertIn("aa", markers)
        self.assertIn("ab", markers)

    def test_empty_explanation_says_so(self):
        self.assertIn("empty", Explanation().render())

    def test_sentence_spacing_is_tidied(self):
        exp = Explanation()
        exp.add(0, "  Display   the   message  ")
        self.assertIn("1. Display the message", exp.render())

    def test_spaces_inside_quoted_text_are_kept(self):
        # The spacing belongs to the program being explained, not to us.
        exp = Explanation()
        exp.add(0, 'Display the message "a     b" on the screen.')
        self.assertIn('"a     b"', exp.render())

    def test_spaces_inside_backticks_are_kept(self):
        exp = Explanation()
        exp.add(0, "Run this instruction: `x  =  1`.")
        self.assertIn("`x  =  1`", exp.render())

    def test_line_breaks_inside_quotes_do_not_break_the_outline(self):
        exp = Explanation()
        exp.add(0, 'Display "one\ntwo" on the screen.')
        self.assertEqual(len(exp.render().strip().splitlines()), 1)


class TestJoinWrappedLines(unittest.TestCase):
    def test_lone_opening_brace_joins_its_header(self):
        joined = join_wrapped_lines("int add(int a)\n{\n    return a;\n}\n")
        self.assertEqual(joined.splitlines()[0], "int add(int a) {")

    def test_wrapped_bracket_list_becomes_one_line(self):
        joined = join_wrapped_lines("go(String a,\n   int b) {\n  use(a);\n}\n")
        self.assertEqual(joined.splitlines()[0], "go(String a, int b) {")

    def test_body_carrying_brackets_are_left_alone(self):
        # Joining here would bury real steps inside a single sentence.
        code = "const p = new Promise((ok, no) => {\n  work();\n  ok(1);\n});\n"
        self.assertEqual(join_wrapped_lines(code), code.rstrip("\n"))

    def test_never_balanced_input_is_untouched(self):
        code = "f(a,\nb,\nc\n"
        self.assertEqual(join_wrapped_lines(code), code.rstrip("\n"))

    def test_statement_before_a_bare_block_is_not_joined(self):
        code = "int x = 1;\n{\n    use(x);\n}\n"
        self.assertEqual(join_wrapped_lines(code).splitlines()[0], "int x = 1;")

    def test_brackets_inside_text_do_not_trigger_joining(self):
        code = 'say("a ( b");\nsay("done");\n'
        self.assertEqual(len(join_wrapped_lines(code).splitlines()), 2)

    def test_chain_continued_on_later_lines_is_folded(self):
        joined = join_wrapped_lines('const out = names\n  .map(f)\n  .join(", ");\n')
        self.assertEqual(joined, 'const out = names.map(f).join(", ");')

    def test_arrow_chain_is_folded(self):
        joined = join_wrapped_lines('$r = $q\n  ->where("a")\n  ->get();\n')
        self.assertEqual(joined, '$r = $q->where("a")->get();')

    def test_chain_with_a_block_body_is_left_alone(self):
        code = "getUser()\n  .then(u => {\n    log(u);\n  })\n"
        self.assertEqual(join_wrapped_lines(code).splitlines()[0], "getUser()")

    def test_a_finished_statement_never_absorbs_the_next_line(self):
        code = "total = 1;\n.5 is not a continuation\n"
        self.assertEqual(join_wrapped_lines(code).splitlines()[0], "total = 1;")

    def test_huge_unclosed_bracket_run_is_fast_and_safe(self):
        code = "f(\n" * 5000
        self.assertEqual(len(join_wrapped_lines(code).splitlines()), 5000)


class TestJoinMultilineStrings(unittest.TestCase):
    def test_backtick_block_folds_onto_one_line(self):
        joined = join_multiline_strings("const t = `one\ntwo`;\n")
        self.assertEqual(joined, "const t = `one [new line] two`;")

    def test_unclosed_block_is_left_alone(self):
        code = "const t = `one\ntwo\n"
        self.assertEqual(join_multiline_strings(code), code.rstrip("\n"))

    def test_code_without_backticks_is_returned_unchanged(self):
        code = "const t = 'one';\n"
        self.assertIs(join_multiline_strings(code), code)


class TestEndToEnd(unittest.TestCase):
    def test_allman_braced_c_function_is_a_definition_not_a_promise(self):
        out = translate("int add(int a, int b)\n{\n    return a + b;\n}\n", language="c")
        self.assertIn("Define a set of instructions called 'add'", out)
        self.assertNotIn("written elsewhere", out)

    def test_real_c_prototype_still_reads_as_a_declaration(self):
        out = translate("int add(int a, int b);\n", language="c")
        self.assertIn("written elsewhere", out)

    def test_allman_braced_javascript_function_is_recognised(self):
        out = translate(
            "function report(t, c)\n{\n  console.log(t);\n}\n", language="javascript"
        )
        self.assertIn("Define a set of instructions called 'report'", out)
        self.assertNotIn("Run this instruction", out)

    def test_wrapped_java_signature_is_recognised(self):
        out = translate(
            "public class S {\n"
            "    public void go(String a,\n"
            "                   int b) {\n"
            "        System.out.println(a);\n"
            "    }\n"
            "}\n",
            language="java",
        )
        self.assertIn("ability called 'go'", out)
        self.assertIn("'a' (some text)", out)
        self.assertIn("'b' (a whole number)", out)

    def test_multiline_template_literal_keeps_all_of_its_text(self):
        out = translate(
            "const t = `Dear ${name},\nThanks for shopping.`;\n", language="javascript"
        )
        self.assertIn("Dear [name], [new line] Thanks for shopping.", out)
        self.assertNotIn("Run this instruction", out)


if __name__ == "__main__":
    unittest.main()

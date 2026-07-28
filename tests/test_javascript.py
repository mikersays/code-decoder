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
        self.assertIn("go through 'basket' one item at a time", out)
        self.assertIn("call each one 'item' and do the following:", out)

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
        self.assertIn("go through the list 'nums' one item at a time", out)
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

    def test_promise_chain_single_line_is_not_dropped(self):
        out = js(
            "fetchUser().then(u => console.log(u)).catch(e => console.error(e));"
        ).lower()
        self.assertIn("'fetchuser'", out)
        self.assertIn("when that finishes", out)
        self.assertIn("take what came back (calling it 'u')", out)
        self.assertIn("if anything goes wrong along the way", out)

    def test_promise_chain_multi_line_blocks(self):
        code = (
            "getUser()\n"
            "  .then(user => {\n"
            "    console.log(user.name);\n"
            "  })\n"
            "  .catch(err => {\n"
            "    console.error(err);\n"
            "  })\n"
            "  .finally(() => {\n"
            "    done();\n"
            "  });"
        )
        out = js(code).lower()
        self.assertIn("when the step above finishes", out)
        self.assertIn("(calling it 'user')", out)
        self.assertIn("if any of the steps above failed", out)
        self.assertIn("calling the problem 'err'", out)
        self.assertIn("whether the steps above worked or failed", out)

    def test_then_continuation_line(self):
        out = js("fetchUser()\n  .then(res => res.json());").lower()
        self.assertIn("when that finishes", out)
        self.assertIn("'json'", out)

    def test_method_chain_keeps_every_step(self):
        out = js(
            'document.getElementById("btn").addEventListener("click", handler);'
        ).lower()
        self.assertIn("'getelementbyid'", out)
        self.assertIn("'addeventlistener'", out)

    def test_arrow_callback_argument_is_not_chopped(self):
        out = js("items.sort((a, b) => a - b);").lower()
        self.assertIn("a small set of instructions", out)
        self.assertIn("'a' minus 'b'", out)
        self.assertNotIn("`(a, b) => a`", out)

    def test_reduce_with_starting_value(self):
        out = js("const total = prices.reduce((sum, p) => sum + p, 0);").lower()
        self.assertIn("combine all the items of 'prices'", out)
        self.assertIn("running total", out)
        self.assertIn("'sum' plus 'p'", out)

    def test_arrow_with_block_body_and_empty_body(self):
        out = js(
            "const noop = () => {};\nconst show = (x) => { console.log(x); };"
        ).lower()
        self.assertIn("does nothing", out)
        self.assertNotIn("empty collection of named details", out)
        self.assertIn("display the value of 'x' on the screen", out)

    def test_object_spread_and_shorthand(self):
        out = js(
            'const merged = { ...defaults, mode: "fast" };\nconst point = { x, y };'
        ).lower()
        self.assertIn("everything copied in from 'defaults'", out)
        self.assertIn("its 'x' is the current value of 'x'", out)

    def test_optional_chaining_and_nullish(self):
        out = js(
            "const city = user?.address?.city;\nconst port = config.port ?? 8080;"
        ).lower()
        self.assertIn("the 'city' of the 'address' of 'user'", out)
        self.assertIn("if any part along the way is missing", out)
        self.assertIn("or 8080 if that is missing", out)

    def test_class_fields_getters_setters_and_static(self):
        code = (
            "class Counter {\n"
            "  static zero = 0;\n"
            "  count = 0;\n"
            "  get value() {\n"
            "    return this.count;\n"
            "  }\n"
            "  set value(v) {\n"
            "    this.count = v;\n"
            "  }\n"
            "  static make() {\n"
            "    return new Counter();\n"
            "  }\n"
            "}"
        )
        out = js(code).lower()
        self.assertIn("the blueprint itself keeps a value called 'zero'", out)
        self.assertIn("each new one starts with a value called 'count'", out)
        self.assertIn("worked out fresh each time someone looks at it", out)
        self.assertIn("whenever someone changes its 'value'", out)
        self.assertIn("give the blueprint itself an ability called 'make'", out)

    def test_rest_parameters_are_described(self):
        out = js("function g(a, ...rest) {\n  return a;\n}").lower()
        self.assertIn("'rest' (gathering up all the values handed in)", out)
        self.assertNotIn("'`...rest`'", out)

    def test_typeof_and_instanceof_conditions(self):
        out = js(
            'if (typeof x === "string") {\n  ok();\n}\n'
            "if (e instanceof Error) {\n  d();\n}"
        ).lower()
        self.assertIn("'x' is some text", out)
        self.assertIn("'e' was made from the 'error' blueprint", out)

    def test_delete_statement(self):
        out = js("delete obj.key;").lower()
        self.assertIn("remove the entry called 'key' from 'obj'", out)

    def test_settimeout_and_setinterval(self):
        out = js(
            'setTimeout(() => console.log("done"), 1000);\n'
            "setInterval(tick, 250);"
        ).lower()
        self.assertIn("after waiting 1 second", out)
        self.assertIn('display the text "done" on the screen', out)
        self.assertIn("every 250 thousandths of a second", out)
        self.assertIn("'tick'", out)

    def test_one_line_while_and_function_blocks(self):
        out = js(
            "while (count > 0) { count--; }\n"
            "function id(x) { return x; }"
        ).lower()
        self.assertIn("as long as 'count' is more than 0", out)
        self.assertIn("decrease 'count' by 1", out)
        self.assertIn("instructions called 'id'", out)
        self.assertIn("hand back the value of 'x'", out)

    def test_while_true_reads_as_forever(self):
        out = js("while (true) {\n  spin();\n}").lower()
        self.assertIn("keep repeating the following over and over", out)
        self.assertNotIn("'true' is true", out)

    def test_new_promise_with_callback_header(self):
        code = (
            "const p = new Promise((resolve, reject) => {\n"
            "  resolve(42);\n"
            "});"
        )
        out = js(code).lower()
        self.assertIn("from the 'promise' blueprint", out)
        self.assertIn("'resolve' and 'reject'", out)
        self.assertIn("smaller set of instructions", out)

    def test_for_of_with_destructuring_and_object_entries(self):
        out = js(
            "for (const [k, v] of Object.entries(map)) {\n  console.log(k);\n}"
        ).lower()
        self.assertIn("name-and-value pairs in 'map'", out)
        self.assertIn("'k' and 'v'", out)


class TestJavaScriptRegressions(unittest.TestCase):
    def test_switch_fallthrough_labels_are_merged(self):
        out = js(
            'switch (day) {\n'
            '  case "sat":\n'
            '  case "sun":\n'
            '    console.log("weekend");\n'
            '    break;\n'
            '  default:\n'
            '    console.log("weekday");\n'
            '}'
        )
        self.assertIn('If it is the text "sat" or the text "sun":', out)
        # no lone, apparently-empty case remains
        self.assertNotIn('If it is the text "sat":', out)

    def test_separate_cases_are_not_merged(self):
        out = js(
            'switch (n) {\n'
            '  case 1:\n'
            '    console.log("one");\n'
            '    break;\n'
            '  case 2:\n'
            '    console.log("two");\n'
            '    break;\n'
            '}'
        )
        self.assertIn("If it is 1:", out)
        self.assertIn("If it is 2:", out)

    def test_break_avoids_loop_jargon(self):
        out = js("while (true) {\n  break;\n}")
        self.assertIn(
            "Stop repeating right here and move on to whatever comes after "
            "this repeating block.",
            out,
        )
        self.assertNotIn("this loop", out)

    def test_plain_class_file_is_detected_as_javascript(self):
        code = (
            "class Timer {\n"
            "  constructor() {\n"
            "    this.count = 0;\n"
            "  }\n"
            "  tick() {\n"
            "    this.count += 1;\n"
            "  }\n"
            "}\n"
        )
        self.assertEqual(detect_language(code), "javascript")
        out = translate(code)
        self.assertIn("This is a JavaScript program", out)
        self.assertIn("blueprint called 'Timer'", out)
        self.assertIn("Whenever a new one is created", out)

    def test_class_with_method_parameters_is_detected(self):
        code = (
            "class Point {\n"
            "  constructor(x, y) {\n"
            "    this.x = x;\n"
            "  }\n"
            "  move(dx, dy) {\n"
            "    this.x += dx;\n"
            "  }\n"
            "}\n"
        )
        self.assertEqual(detect_language(code), "javascript")

    def test_break_inside_a_loop_in_a_case_leaves_the_loop_not_the_case(self):
        out = js(
            'switch (mode) {\n'
            '  case "scan":\n'
            "    for (const x of items) {\n"
            "      if (x.bad) {\n"
            "        break;\n"
            "      }\n"
            "      use(x);\n"
            "    }\n"
            "    break;\n"
            "}\n"
        )
        self.assertIn(
            "Stop repeating right here and move on to whatever comes after "
            "this repeating block.",
            out,
        )
        # the case-level break still reads as leaving the cases
        self.assertIn("Stop here and leave this set of cases.", out)

    def test_break_directly_in_a_case_still_leaves_the_cases(self):
        out = js('switch (n) {\n  case 1:\n    go();\n    break;\n}\n')
        self.assertIn("Stop here and leave this set of cases.", out)
        self.assertNotIn("repeating block", out)

    def test_chained_map_filter_is_not_mangled(self):
        out = js("const names = users.map(u => u.name).filter(Boolean);")
        self.assertIn("taking 'users' and running these steps on it", out)
        self.assertIn("`map(u => u.name)`, then `filter(Boolean)`", out)
        self.assertNotIn("u.name).filter(Boolean`", out)

    def test_chained_filter_map_is_not_mangled(self):
        out = js("const x = nums.filter(n => n > 1).map(n => n * 2);")
        self.assertIn("taking 'nums' and running these steps on it", out)
        self.assertIn("`filter(n => n > 1)`, then `map(n => n * 2)`", out)
        self.assertNotIn("keeps only the items", out)

    def test_chained_map_reduce_is_not_described_as_a_list(self):
        out = js("const t = items.map(i => i.price).reduce((a, b) => a + b, 0);")
        self.assertIn("taking 'items' and running these steps on it", out)
        self.assertIn(
            "`map(i => i.price)`, then `reduce((a, b) => a + b, 0)`", out
        )
        self.assertNotIn("Make a new list", out)

    def test_unchained_map_filter_reduce_still_read_plainly(self):
        out = js(
            "const z = nums.map(n => n * 2);\n"
            "const w = nums.filter(n => n > 1);\n"
            "const s = items.reduce((sum, it) => sum + it.price, 0);\n"
        )
        self.assertIn("Make a new list called 'z'", out)
        self.assertIn("turning it into 'n' times 2", out)
        self.assertIn("keeps only the items in 'nums'", out)
        self.assertIn("Combine all the items of 'items'", out)

    def test_regex_literal_with_slashes_is_not_read_as_a_comment(self):
        out = js("const isUrl = /^https?:\\/\\//.test(link);")
        self.assertNotIn("Note from the programmer", out)
        self.assertIn("`/^https?:\\/\\//.test(link)`", out)

    def test_regex_literal_argument_keeps_the_rest_of_the_line(self):
        out = js('const clean = path.replace(/\\/\\//g, "/");')
        self.assertNotIn("Note from the programmer", out)
        self.assertIn("'replace' ability of 'path'", out)
        self.assertIn('the text "/"', out)

    def test_division_is_still_division(self):
        out = js("const half = total / 2 / n;\nconst r = a / b;")
        self.assertIn("'total' divided by 2 divided by 'n'", out)
        self.assertIn("'a' divided by 'b'", out)

    def test_object_literal_method_is_defined_not_called(self):
        out = js(
            "const api = {\n"
            '  base: "/v1",\n'
            "  get(path) {\n"
            "    return this.base;\n"
            "  },\n"
            "};\n"
        )
        self.assertIn("Give it an ability called 'get'.", out)
        self.assertIn("To use it, you give it 'path'.", out)
        self.assertNotIn("Run the set of instructions called 'get'", out)

    def test_returned_object_literal_defines_its_methods(self):
        out = js(
            "function makeApi() {\n"
            "  return {\n"
            '    name: "x",\n'
            "    load(id) {\n"
            "      return id;\n"
            "    },\n"
            "  };\n"
            "}\n"
        )
        self.assertIn("Hand back a collection of named details", out)
        self.assertIn("Give it an ability called 'load'.", out)
        self.assertNotIn("Run the set of instructions called 'load'", out)

    def test_a_real_call_opening_a_block_is_still_a_call(self):
        out = js("function outer() {\n  doThing(x);\n}\n")
        self.assertIn("Run the set of instructions called 'doThing'", out)
        self.assertNotIn("ability called 'doThing'", out)

    def test_foreach_with_a_position_names_both_values(self):
        out = js("items.forEach((item, i) => console.log(i, item));")
        self.assertIn("call each one 'item' (with its position called 'i')", out)
        self.assertNotIn("'item, i'", out)

    def test_map_with_a_position_names_both_values(self):
        out = js("const p = items.map((x, i) => x * i);")
        self.assertIn("calling it 'x', and its position called 'i'", out)
        self.assertNotIn("'x, i'", out)

    def test_single_name_callbacks_are_unchanged(self):
        out = js("items.forEach(item => console.log(item));")
        self.assertIn("call each one 'item'", out)

    def test_optional_inputs_are_not_called_required(self):
        out = js(
            'function greet(name, greeting = "Hello", loud = false) {\n'
            "  console.log(greeting);\n"
            "}\n"
        )
        self.assertIn("To use it, you give it 'name'.", out)
        self.assertIn(
            "You can also give it 'greeting' (if left out, the text \"Hello\" "
            "is used) and 'loud' (if left out, false is used).",
            out,
        )
        self.assertNotIn("given 'name', 'greeting' and 'loud'", out)

    def test_method_and_constructor_show_their_fallback_values(self):
        out = js(
            "class TodoList {\n"
            "  constructor(tasks = []) {\n"
            "    this.tasks = tasks;\n"
            "  }\n"
            '  add(title, priority = "normal") {\n'
            "    this.tasks.push(title);\n"
            "  }\n"
            "}\n"
        )
        self.assertIn("it is given 'tasks' (if left out, an empty list is used)", out)
        self.assertIn("To use it, you give it 'title'.", out)
        self.assertIn(
            "You can also give it 'priority' (if left out, the text \"normal\" "
            "is used).",
            out,
        )

    def test_only_an_input_with_a_fallback_reads_as_optional(self):
        out = js("function opts(o = {}) {\n  return o;\n}\n")
        self.assertIn("To use it, you can give it 'o' (if left out,", out)
        self.assertNotIn("you give it 'o'", out)

    def test_includes_does_not_call_a_piece_of_text_a_list(self):
        out = js('const line = "a=b";\nif (line.includes("=")) {\n  f();\n}\n')
        self.assertIn("If 'line' contains the text \"=\"", out)
        self.assertNotIn("the list 'line'", out)

    def test_includes_still_says_list_for_a_known_list(self):
        out = js(
            'const SCALES = ["c", "f"];\n'
            "if (!SCALES.includes(scale)) {\n"
            "  f();\n"
            "}\n"
        )
        self.assertIn("the list 'SCALES' does not contain the value of 'scale'", out)

    def test_length_only_claims_a_list_when_one_was_seen(self):
        out = js(
            "const items = [];\n"
            "if (items.length) {\n  a();\n}\n"
            "if (name.length) {\n  b();\n}\n"
        )
        self.assertIn("the list 'items' is not empty", out)
        self.assertIn("'name' is not empty", out)
        self.assertNotIn("the list 'name'", out)

    def test_not_length_reads_as_empty_without_a_double_negative(self):
        out = js("const items = [];\nif (!items.length) {\n  f();\n}\n")
        self.assertIn("the list 'items' is empty", out)
        self.assertNotIn("NOT the case", out)

    def test_not_a_plain_name_asks_whether_there_is_a_value(self):
        out = js(
            'if (!title || title.trim() === "") {\n  f();\n}\n'
            "if (!user.name) {\n  g();\n}\n"
        )
        self.assertIn("'title' is missing or empty", out)
        self.assertIn("the 'name' of 'user' is missing or empty", out)
        self.assertNotIn("is not true", out)

    def test_mixed_arithmetic_is_spelled_out_as_steps(self):
        out = js(
            "function f(value) {\n  return (value - 32) * 5 / 9;\n}\n"
            "function g(celsius) {\n  return celsius * 9 / 5 + 32;\n}\n"
        )
        self.assertIn(
            "taking 'value', subtracting 32, multiplying by 5, then dividing by 9",
            out,
        )
        self.assertIn(
            "taking 'celsius', multiplying by 9, dividing by 5, then adding 32",
            out,
        )
        self.assertNotIn("`(value - 32) * 5 / 9`", out)

    def test_arithmetic_worked_out_in_another_order_stays_quoted(self):
        # `a + b * c` multiplies first, so a left-to-right retelling would be
        # a confident wrong answer; an honest quote is better.
        out = js("function k(a, b, c) {\n  return a + b * c;\n}\n")
        self.assertIn("`a + b * c`", out)
        self.assertNotIn("taking 'a', adding 'b'", out)

    def test_single_operator_arithmetic_keeps_its_plain_wording(self):
        out = js("function h(value) {\n  return value - 273.15;\n}\n")
        self.assertIn("'value' minus 273.15", out)
        self.assertNotIn("the result of taking", out)

    def test_class_method_names_the_thing_it_belongs_to(self):
        out = js("class Cart {\n  label() {\n    return 1;\n  }\n}\n")
        self.assertIn("Give every cart an ability called 'label'.", out)
        for jargon in ("an action called", "a behavior called"):
            self.assertNotIn(jargon, out)
        self.assertNotIn("set of instructions called 'label'", out)

    def test_deeply_nested_brackets_finish_quickly(self):
        import time

        code = "const x = " + "[" * 20000 + "]" * 20000 + ";"
        started = time.monotonic()
        out = js(code)
        self.assertLess(time.monotonic() - started, 2.0)
        self.assertIn("'x'", out)


class TestSharedGlossary(unittest.TestCase):
    """The wording every language in the project shares, pinned down here.

    Each of these sentences reads the same in all ten translators, so a
    reader who learns it once never has to learn it again. Rewording any of
    them for JavaScript alone would quietly break that promise.
    """

    def test_standalone_function_reads_the_shared_way(self):
        out = js("function greet(name) {\n  return 42;\n}\n")
        self.assertIn("Define a set of instructions called 'greet'.", out)
        self.assertIn("To use it, you give it 'name'.", out)
        self.assertIn("Here is what it does:", out)
        self.assertNotIn("It needs to be given", out)
        self.assertNotIn("When used, it does the following", out)

    def test_two_and_three_inputs_are_listed_the_shared_way(self):
        out = js("function f(a, b) {\n  return a;\n}\n")
        self.assertIn("To use it, you give it 'a' and 'b'.", out)
        out = js("function g(a, b, c) {\n  return a;\n}\n")
        self.assertIn("To use it, you give it 'a', 'b' and 'c'.", out)

    def test_no_inputs_reads_the_shared_way(self):
        out = js("function tick() {\n  return 1;\n}\n")
        self.assertIn("It needs nothing to start.", out)

    def test_method_reads_the_shared_way(self):
        out = js(
            "class Cart {\n"
            "  addItem(item, qty) {\n"
            "    this.items.push(item);\n"
            "  }\n"
            "}\n"
        )
        self.assertIn("Give every cart an ability called 'addItem'.", out)
        self.assertIn("To use it, you give it 'item' and 'qty'.", out)
        self.assertIn("Here is what it does:", out)
        self.assertNotIn("When someone uses it, it does the following", out)

    def test_object_literal_method_has_no_thing_to_name(self):
        # No blueprint coined a noun, so the ability belongs to plain 'it'.
        out = js("const api = {\n  load(id) {\n    return id;\n  },\n};\n")
        self.assertIn("Give it an ability called 'load'.", out)
        self.assertNotIn("Give every", out)

    def test_record_blueprint_says_what_each_one_keeps_track_of(self):
        out = js("class Point {\n  x = 0;\n  y = 0;\n}\n")
        self.assertIn(
            "Define a blueprint called 'Point' for making points. "
            "Each one keeps track of:",
            out,
        )
        self.assertNotIn("bundle of related values", out)

    def test_blueprint_with_abilities_keeps_the_neutral_lead_in(self):
        # Abilities are not things the blueprint "keeps track of".
        out = js("class Cart {\n  label() {\n    return 1;\n  }\n}\n")
        self.assertIn(
            "Define a blueprint called 'Cart' for making carts. "
            "It works like this:",
            out,
        )
        self.assertNotIn("keeps track of", out)

    def test_looping_over_a_collection_reads_the_shared_way(self):
        out = js("for (const item of items) {\n  use(item);\n}\n")
        self.assertIn(
            "Go through 'items' one item at a time; call each one 'item' "
            "and do the following:",
            out,
        )
        self.assertNotIn("For each item in", out)

    def test_callback_loop_keeps_the_shared_skeleton(self):
        out = js("items.forEach((item) => {\n  use(item);\n});\n")
        self.assertIn("Go through the list 'items' one item at a time;", out)
        self.assertIn("call each one 'item' and do the following:", out)

    def test_destructuring_loop_keeps_the_shared_skeleton(self):
        out = js("for (const [k, v] of Object.entries(map)) {\n  use(k);\n}\n")
        self.assertIn("one item at a time; split each one into 'k' and 'v'", out)
        self.assertIn("and do the following:", out)

    def test_accumulating_into_itself_reads_the_shared_way(self):
        out = js(
            "total = total + price;\ntotal += price;\ntotal -= price;\n"
            "total = total - price;\n"
        )
        self.assertEqual(out.count("Increase 'total' by the value of 'price'."), 2)
        self.assertEqual(out.count("Decrease 'total' by the value of 'price'."), 2)
        self.assertNotIn("Change 'total' to", out)

    def test_scaling_into_itself_reads_the_shared_way(self):
        out = js(
            "total = total * 3;\ntotal *= 3;\ntotal /= 3;\ntotal = total / 3;\n"
        )
        self.assertEqual(out.count("Multiply 'total' by 3."), 2)
        self.assertEqual(out.count("Divide 'total' by 3."), 2)
        self.assertNotIn("Change 'total' to", out)
        self.assertNotIn("'total' times 3", out)
        self.assertNotIn("'total' divided by 3", out)

    def test_multiply_and_divide_reach_properties(self):
        out = js("this.total = this.total * 3;\ncart.total = cart.total / 2;\n")
        self.assertIn("Multiply this object's 'total' by 3.", out)
        self.assertIn("Divide the 'total' of 'cart' by 2.", out)

    def test_a_longer_product_is_not_folded_into_multiply(self):
        # `total * 3 + 5` multiplies before it adds, and `total / a / b` divides
        # by both — neither is "by 3 + 5" or "by 'a' divided by 'b'".
        out = js("total = total * 3 + 5;\nn = n / a / b;\n")
        self.assertNotIn("Multiply 'total'", out)
        self.assertNotIn("Divide 'n'", out)
        self.assertIn("'n' divided by 'a' divided by 'b'", out)

    def test_scaling_something_else_keeps_the_ordinary_wording(self):
        out = js("total = other * 3;\nn = 3 * n;\n")
        self.assertNotIn("Multiply", out)
        self.assertIn("Change 'total' to 'other' times 3.", out)
        self.assertIn("Change 'n' to 3 times 'n'.", out)

    def test_a_longer_subtraction_is_not_folded_into_decrease(self):
        # `total - a - b` takes both away; it is no decrease by "a minus b".
        out = js("total = total - a - b;")
        self.assertNotIn("Decrease", out)
        self.assertIn("Change 'total' to 'total' minus 'a' minus 'b'.", out)

    def test_text_accumulation_adds_onto_the_end(self):
        out = js('note += "!";\nnote = note + "?";\n')
        self.assertIn('Add the text "!" onto the end of \'note\'.', out)
        self.assertIn('Add the text "?" onto the end of \'note\'.', out)
        self.assertNotIn("Increase 'note'", out)

    def test_leaving_a_loop_reads_the_shared_way(self):
        out = js("for (const x of items) {\n  break;\n}\n")
        self.assertIn(
            "Stop repeating right here and move on to whatever comes after "
            "this repeating block.",
            out,
        )

    def test_leaving_a_one_line_loop_still_reads_as_leaving_the_loop(self):
        out = js("for (const x of a) { if (x) break; }\n")
        self.assertIn(
            "stop repeating right here and move on to whatever comes after "
            "this repeating block.",
            out,
        )

    def test_a_break_with_nothing_around_it_claims_neither(self):
        # Nothing said whether this leaves a loop or a set of cases, so the
        # sentence must not pick one; guessing would be a confident lie.
        out = js("break;\n")
        self.assertIn("repeating block (or this set of cases)", out)

    def test_leaving_a_set_of_cases_reads_the_shared_way(self):
        out = js('switch (n) {\n  case 1:\n    go();\n    break;\n}\n')
        self.assertIn("Stop here and leave this set of cases.", out)

    def test_skipping_to_the_next_round_reads_the_shared_way(self):
        out = js("for (const x of items) {\n  continue;\n}\n")
        self.assertIn("Skip the rest of this round and start the next round.", out)
        self.assertNotIn("start the next one", out)

    def test_handing_a_value_back_reads_the_shared_way(self):
        out = js("function answer() {\n  return 42;\n}\n")
        self.assertIn("Hand back 42 as the answer.", out)

    def test_text_is_always_called_some_text(self):
        out = js('if (typeof x === "string") {\n  ok();\n}\n')
        self.assertIn("'x' is some text", out)
        self.assertNotIn("a piece of text", out)


class TestCallsInsideCalls(unittest.TestCase):
    """A call handed to another call used to stack "giving it ..." clauses, so
    the reader could not tell which call was handed what."""

    def assertNoStackedGiving(self, out):
        for stacked in (
            "giving it the result of using",
            "giving it the answer from running",
            "giving it the result of taking",
        ):
            self.assertNotIn(stacked, out)

    def test_call_handed_to_a_call_is_quoted_not_stacked(self):
        out = js("const r = Math.max(Math.min(a, b), c);")
        self.assertIn("the result of using the 'max' ability of 'Math'", out)
        self.assertIn("giving it `Math.min(a, b)` and the value of 'c'", out)
        self.assertNoStackedGiving(out)

    def test_calls_nested_four_deep_still_read_as_one_sentence(self):
        out = js("const e = foo(bar(baz(qux(1))));")
        self.assertIn("the answer from running the instructions called 'foo'", out)
        self.assertIn("giving it `bar(baz(qux(1)))`", out)
        self.assertEqual(out.count("giving it"), 1)
        self.assertNoStackedGiving(out)

    def test_statement_that_hands_a_call_to_a_call_is_not_stacked(self):
        out = js("a.b(c.d(1));\nsave(load(1));\n")
        self.assertIn("Use the 'b' ability of 'a', giving it `c.d(1)`.", out)
        self.assertIn(
            "Run the set of instructions called 'save', giving it `load(1)`.", out
        )
        self.assertNoStackedGiving(out)

    def test_one_call_on_its_own_still_reads_in_full(self):
        out = js('const v = names.join(", ");\nconst n = f(a, b);\n')
        self.assertIn(
            "the result of using the 'join' ability of 'names', giving it "
            'the text ", "',
            out,
        )
        self.assertIn(
            "the answer from running the instructions called 'f', giving it "
            "the value of 'a' and the value of 'b'",
            out,
        )

    def test_a_call_in_a_list_of_things_keeps_the_items_apart(self):
        out = js("const arr = [f(1), g(2)];\nel.setAttribute('t', names.join(''));")
        self.assertIn("containing `f(1)` and `g(2)`", out)
        self.assertIn("giving it the text \"t\" and `names.join('')`", out)
        self.assertNoStackedGiving(out)

    def test_a_two_way_choice_handed_to_a_call_is_bracketed(self):
        out = js("report(a > b ? f(1) : g(2), 3);")
        self.assertIn(
            "giving it (`f(1)` if 'a' is more than 'b', otherwise `g(2)`) and 3",
            out,
        )

    def test_a_small_set_of_instructions_is_still_spelled_out(self):
        # its wording is fenced off by brackets of its own, so nesting is fine
        out = js("items.map(x => f(x, 1));")
        self.assertIn(
            "a small set of instructions (given 'x', it works out and hands "
            "back the answer from running the instructions called 'f', giving "
            "it the value of 'x' and 1)",
            out,
        )


class TestChainsReadAsSteps(unittest.TestCase):
    """One call after another on the same starting value is told as a sequence,
    the way the Java translator tells it — never as nested "the result of ...
    of the result of ..." wording."""

    def test_chain_reads_as_steps_one_after_another(self):
        out = js('const b = items.map(x => x.n).join(", ");')
        self.assertIn(
            "the result of taking 'items' and running these steps on it, "
            'one after another: `map(x => x.n)`, then `join(", ")`',
            out,
        )
        self.assertNotIn("the result of using the 'join' ability", out)

    def test_every_step_of_a_long_chain_survives(self):
        out = js('const x = items.filter(isActive).map(toName).join(", ");')
        self.assertIn(
            '`filter(isActive)`, then `map(toName)`, then `join(", ")`', out
        )

    def test_a_chain_on_something_named_in_two_parts_keeps_the_owner(self):
        out = js("const names = data.items.map(i => i.name).sort();")
        self.assertIn("taking the 'items' of 'data' and running these steps", out)
        self.assertIn("`map(i => i.name)`, then `sort()`", out)

    def test_a_chain_inside_a_test_stays_quoted(self):
        # mid-sentence the step list would run on into "is exactly equal to"
        out = js('if (str.trim().toLowerCase() === "yes") {\n  go();\n}\n')
        self.assertIn("`str.trim().toLowerCase()` is exactly equal to", out)
        self.assertNotIn("one after another", out)

    def test_a_chain_handed_to_a_call_stays_quoted(self):
        out = js('el.setAttribute("title", names.map(f).join(", "));')
        self.assertIn('giving it the text "title" and `names.map(f).join(", ")`', out)
        self.assertNotIn("one after another", out)

    def test_a_chain_that_is_rounded_off_keeps_the_rounding_plain(self):
        out = js("const g = cart.getItems().count().toFixed(2);")
        self.assertIn("`cart.getItems().count()`, rounded to 2 decimal places", out)

    def test_a_single_call_is_not_dressed_up_as_a_sequence(self):
        out = js("const y = cart.getItems();")
        self.assertIn("the result of using the 'getItems' ability of 'cart'", out)
        self.assertNotIn("one after another", out)

    def test_a_safe_chain_with_question_marks_stays_verbatim(self):
        # `?.` can stop part-way through; a step list would not say that
        out = js("const x = obj?.b(1).c(2);")
        self.assertIn("`obj?.b(1).c(2)`", out)
        self.assertNotIn("one after another", out)

    def test_a_chain_thousands_of_calls_long_finishes_quickly(self):
        import time

        code = "const x = a" + ".b(1)" * 20000 + ";"
        started = time.monotonic()
        out = js(code)
        self.assertLess(time.monotonic() - started, 2.0)
        self.assertIn("'x'", out)


if __name__ == "__main__":
    unittest.main()

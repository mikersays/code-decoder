"""Tests for the Rust translator (stdlib unittest only)."""

import textwrap
import time
import unittest

import code_decoder  # noqa: F401  (imports register every language)
from code_decoder.core import detect_language, translate


def rust(code: str) -> str:
    return translate(textwrap.dedent(code), language="rust")


class TestRustBasics(unittest.TestCase):
    def test_hello_world_fn_main_and_println(self):
        out = rust(
            """
            fn main() {
                println!("Hello, world");
            }
            """
        )
        low = out.lower()
        self.assertIn("rust program", low)
        self.assertIn("starting point", low)  # fn main
        self.assertIn('display the message "hello, world" on the screen', low)

    def test_let_and_let_mut(self):
        out = rust("fn main() {\n    let count = 10;\n    let mut score = 0;\n}")
        low = out.lower()
        self.assertIn("create a value called 'count'", low)
        self.assertIn("set it to 10", low)
        self.assertIn("create a value called 'score' (it is allowed to change later)", low)

    def test_let_with_type_annotation(self):
        out = rust('fn main() {\n    let city: String = String::from("Oslo");\n}')
        low = out.lower()
        self.assertIn("create a value called 'city'", low)
        self.assertIn("some text", low)
        self.assertIn('"oslo"', low)

    def test_shadowing_creates_a_fresh_value(self):
        out = rust("fn main() {\n    let x = 5;\n    let x = x * 2;\n}")
        low = out.lower()
        self.assertIn("create a value called 'x'", low)
        self.assertIn("create a fresh value called 'x'", low)
        self.assertIn("means this new one", low)

    def test_if_else_if_else(self):
        out = rust(
            """
            fn check(age: u32) {
                if age >= 18 {
                    println!("adult");
                } else if age >= 13 {
                    println!("teen");
                } else {
                    println!("child");
                }
            }
            """
        )
        low = out.lower()
        self.assertIn("if 'age' is at least 18", low)
        self.assertIn("otherwise, if 'age' is at least 13", low)
        self.assertIn("otherwise, do the following instead", low)
        self.assertNotIn("boolean", low)

    def test_function_with_typed_args_and_return(self):
        out = rust("fn add(a: i32, b: i32) -> i32 {\n    a + b\n}")
        low = out.lower()
        self.assertIn("set of instructions called 'add'", low)
        self.assertIn("needs 2 inputs", low)
        self.assertIn("'a' (a whole number)", low)
        self.assertIn("hands back a whole number", low)
        self.assertIn("'a' plus 'b'", low)

    def test_println_placeholders_positional_and_named(self):
        out = rust('fn main() {\n    println!("Day {}: {}", day, temp);\n}')
        low = out.lower()
        self.assertIn('display the message "day [day]: [temp]"', low)
        self.assertIn("filled in with that value", low)
        out2 = rust('fn main() {\n    println!("Total: {total}");\n}')
        self.assertIn('display the message "total: [total]"', out2.lower())

    def test_format_macro_builds_text(self):
        out = rust('fn main() {\n    let msg = format!("Hi {}", name);\n}')
        low = out.lower()
        self.assertIn("create a value called 'msg'", low)
        self.assertIn('a piece of text that reads "hi [name]"', low)

    def test_for_over_collection(self):
        out = rust(
            """
            fn main() {
                for guest in guests {
                    println!("{guest}");
                }
            }
            """
        )
        low = out.lower()
        self.assertIn("go through 'guests' one item at a time", low)
        self.assertIn("calling each item 'guest'", low)

    def test_for_over_exclusive_range(self):
        out = rust("fn main() {\n    for i in 0..5 {\n        println!(\"{i}\");\n    }\n}")
        low = out.lower()
        self.assertIn("repeat the following 5 times", low)
        self.assertIn("counting 'i' up from 0", low)

    def test_for_over_inclusive_range(self):
        out = rust("fn main() {\n    for i in 1..=3 {\n        println!(\"{i}\");\n    }\n}")
        low = out.lower()
        self.assertIn("counting 'i' from 1 up to 3", low)
        self.assertIn("including 3 itself", low)

    def test_while_loop(self):
        out = rust("fn main() {\n    while lives > 0 {\n        lives -= 1;\n    }\n}")
        low = out.lower()
        self.assertIn("keep repeating", low)
        self.assertIn("as long as 'lives' is more than 0", low)
        self.assertIn("decrease 'lives' by 1", low)

    def test_loop_break_continue(self):
        out = rust(
            """
            fn main() {
                loop {
                    if done {
                        break;
                    }
                    continue;
                }
            }
            """
        )
        low = out.lower()
        self.assertIn("repeat the following forever, until told to stop", low)
        self.assertIn("stop this repetition right here", low)
        self.assertIn("skip the rest of this round", low)

    def test_comments_become_programmer_notes(self):
        out = rust("// pick the warmest day\nfn main() {\n    let temp = 31; // in Celsius\n}")
        low = out.lower()
        self.assertIn('note from the programmer: "pick the warmest day"', low)
        self.assertIn('note from the programmer: "in celsius"', low)

    def test_doc_comments_are_notes_too(self):
        out = rust("/// Adds two numbers together.\nfn add(a: i32, b: i32) -> i32 {\n    a + b\n}")
        self.assertIn('note from the programmer: "adds two numbers together."', out.lower())


class TestRustTypesAndData(unittest.TestCase):
    def test_struct_definition(self):
        out = rust(
            """
            struct User {
                name: String,
                age: u32,
            }
            """
        )
        low = out.lower()
        self.assertIn("blueprint called 'user' for making users", low)
        self.assertIn("'name' — some text", low)
        self.assertIn("'age' — a whole number", low)

    def test_impl_block_and_method_with_self(self):
        out = rust(
            """
            struct Circle {
                radius: f64,
            }

            impl Circle {
                fn area(&self) -> f64 {
                    self.radius * self.radius * 3.14
                }
            }
            """
        )
        low = out.lower()
        self.assertIn("every 'circle' knows how to do", low)
        self.assertIn("give every 'circle' a behavior called 'area'", low)
        self.assertIn("'self' means the particular circle", low)
        self.assertIn("hands back a decimal number", low)

    def test_associated_function_without_self(self):
        out = rust(
            """
            impl Circle {
                fn new(radius: f64) -> Circle {
                    Circle { radius: radius }
                }
            }
            """
        )
        low = out.lower()
        self.assertIn("set of instructions called 'new' that belongs to 'circle'", low)
        self.assertNotIn("run this instruction", low)

    def test_enum_definition_is_graceful(self):
        out = rust(
            """
            enum Coin {
                Penny,
                Quarter(u32),
            }
            """
        )
        low = out.lower()
        self.assertIn("kind of value called 'coin'", low)
        self.assertIn("exactly one of the following choices", low)
        self.assertIn("'penny'", low)
        self.assertIn("'quarter' — this choice also carries a whole number", low)

    def test_vec_new_push_len(self):
        out = rust(
            """
            fn main() {
                let mut names = Vec::new();
                names.push("Ada");
                let n = names.len();
            }
            """
        )
        low = out.lower()
        self.assertIn("a new, empty list", low)
        self.assertIn('add "ada" to the end of the list \'names\'', low)
        self.assertIn("the length of 'names'", low)

    def test_vec_macro_literal(self):
        out = rust("fn main() {\n    let days = vec![\"Mon\", \"Tue\"];\n}")
        low = out.lower()
        self.assertIn('a list containing "mon" and "tue"', low)

    def test_string_and_str_are_both_just_text(self):
        out = rust("fn greet(name: &str) -> String {\n    format!(\"Hi {}\", name)\n}")
        low = out.lower()
        self.assertIn("'name' (some text)", low)
        self.assertIn("hands back some text", low)
        self.assertNotIn("string", low.replace("rust program", ""))

    def test_tuples_read_as_pairs(self):
        out = rust("fn main() {\n    let point = (3, 4);\n}")
        low = out.lower()
        self.assertIn("a pair holding 3 and 4", low)

    def test_const_declaration(self):
        out = rust("const MAX_SEATS: u32 = 100;")
        low = out.lower()
        self.assertIn("fixed value called 'max_seats'", low)
        self.assertIn("whole number", low)
        self.assertIn("never changes", low)

    def test_use_statement(self):
        out = rust("use std::collections::HashMap;")
        low = out.lower()
        self.assertIn("bring in", low)
        self.assertIn("lookup table", low)

    def test_references_stay_invisible_to_the_reader(self):
        out = rust("fn main() {\n    let total = tally(&orders);\n}")
        low = out.lower()
        self.assertIn("running 'tally' with 'orders'", low)
        self.assertNotIn("&", low.split("running", 1)[1].split("\n", 1)[0])


class TestRustMatchAndErrors(unittest.TestCase):
    def test_match_with_literals_underscore_and_range(self):
        out = rust(
            """
            fn describe(n: u32) {
                match n {
                    0 => println!("zero"),
                    1..=9 => println!("small"),
                    _ => println!("big"),
                }
            }
            """
        )
        low = out.lower()
        self.assertIn("look at the value of 'n' and pick whichever", low)
        self.assertIn("if it is 0", low)
        self.assertIn("anywhere from 1 up to 9 (counting both ends)", low)
        self.assertIn("if it is anything else", low)
        self.assertNotIn("run this instruction", low)

    def test_match_on_option_and_braced_arm(self):
        out = rust(
            """
            fn main() {
                match seat {
                    Some(row) => {
                        println!("row {row}");
                    }
                    None => println!("no seat"),
                }
            }
            """
        )
        low = out.lower()
        self.assertIn("if the value is actually there (calling it 'row')", low)
        self.assertIn("if the value is missing", low)

    def test_option_some_none_wording(self):
        out = rust("fn main() {\n    let seat = Some(12);\n    let empty = None;\n}")
        low = out.lower()
        self.assertIn("12 (a value that is actually there)", low)
        self.assertIn("nothing (the value is missing)", low)
        self.assertNotIn("null", low)

    def test_result_ok_err_wording(self):
        out = rust(
            """
            fn check(n: i32) -> Result<i32, String> {
                if n < 0 {
                    return Err(String::from("negative"));
                }
                Ok(n)
            }
            """
        )
        low = out.lower()
        self.assertIn("an answer that is either a success", low)
        self.assertIn("or an error", low)
        self.assertIn("give up here", low)
        self.assertIn("a success answer holding 'n'", low)

    def test_unwrap_and_expect(self):
        out = rust(
            """
            fn main() {
                let n = maybe_number().unwrap();
                let m = maybe_number().expect("no number found");
            }
            """
        )
        low = out.lower()
        self.assertIn("stop the program with an error message if it is missing or failed", low)
        self.assertIn('stop the program with the message "no number found"', low)

    def test_question_mark_operator_is_graceful(self):
        out = rust(
            """
            fn read() -> Result<String, Error> {
                let text = load_file()?;
                Ok(text)
            }
            """
        )
        low = out.lower()
        self.assertIn("if this step fails, stop here and pass the error back", low)

    def test_if_let_some(self):
        out = rust(
            """
            fn main() {
                if let Some(prize) = biggest {
                    println!("{prize}");
                }
            }
            """
        )
        low = out.lower()
        self.assertIn("if the value of 'biggest' actually has a value", low)
        self.assertIn("call it 'prize'", low)

    def test_derive_attribute_is_explained_gently(self):
        out = rust("#[derive(Debug, Clone)]\nstruct Point {\n    x: i32,\n}")
        low = out.lower()
        self.assertIn("automatically give the next definition some standard built-in abilities", low)

    def test_panic_macro(self):
        out = rust('fn main() {\n    panic!("out of coffee");\n}')
        low = out.lower()
        self.assertIn("stop the whole program immediately, complaining", low)
        self.assertIn("out of coffee", low)


class TestRustRobustnessAndDetection(unittest.TestCase):
    def test_garbage_input_does_not_crash(self):
        garbage = "@@@ ??? }{ ((( fn fn fn ::= =>=>=> \x00 ~~~!!! let let 'a {{{"
        out = translate(garbage, language="rust")
        self.assertTrue(out.strip())
        out2 = translate("", language="rust")
        self.assertIn("empty", out2.lower())
        out3 = translate(bytes(range(256)).decode("latin-1"), language="rust")
        self.assertTrue(out3.strip())

    def test_unmatched_structure_does_not_crash(self):
        out = translate("fn broken( {\n  match {\n    => , => {\n}", language="rust")
        self.assertTrue(out.strip())

    def test_nesting_produces_deeper_indentation(self):
        out = rust(
            """
            fn main() {
                for i in 0..3 {
                    if i > 1 {
                        println!("{i}");
                    }
                }
            }
            """
        )
        lines = out.splitlines()
        loop_line = next(l for l in lines if "Repeat" in l)
        if_line = next(l for l in lines if "is more than 1" in l)
        display_line = next(l for l in lines if "Display" in l)
        indent = lambda l: len(l) - len(l.lstrip())
        self.assertLess(indent(loop_line), indent(if_line))
        self.assertLess(indent(if_line), indent(display_line))

    def test_autodetection_picks_rust(self):
        snippet = textwrap.dedent(
            """
            fn main() {
                let mut total = 0;
                for i in 0..10 {
                    total += i;
                }
                println!("total = {}", total);
            }
            """
        )
        self.assertEqual(detect_language(snippet), "rust")

    def test_rs_alias_and_extension(self):
        out = translate("let x = 1;", language="rs")
        self.assertIn("create a value called 'x'", out.lower())
        self.assertEqual(detect_language("let x = 1;", filename="orders.rs"), "rust")

    def test_no_banned_jargon_in_typical_output(self):
        out = rust(
            """
            fn tally(prices: &Vec<f64>) -> f64 {
                let mut total = 0.0;
                for p in prices {
                    total += p;
                }
                total
            }
            """
        ).lower()
        for word in (
            "instantiate", "iterate", "boolean", "integer", "increment",
            "invoke", "parameter", "concatenate", "null", "variable",
        ):
            self.assertNotIn(word, out)


class TestRustRegressions(unittest.TestCase):
    def test_iterator_chain_with_closure_reads_cleanly(self):
        out = rust(
            """
            fn main() {
                let nums = vec![1, 2, 3];
                let doubled: Vec<i32> = nums.iter().map(|n| n * 2).collect();
            }
            """
        )
        self.assertIn("a new list gathered up from the items of 'nums'", out)
        self.assertIn("each one (called 'n') changed into 'n' times 2", out)
        self.assertNotIn("the answer from having the answer from having", out)
        self.assertNotIn("`|n| n` times 2", out)

    def test_filter_with_closure(self):
        out = rust(
            "fn main() {\n"
            "    let odd: Vec<i32> = nums.iter().filter(|n| n > 1).collect();\n"
            "}"
        )
        self.assertIn("keeping only the ones (each called 'n')", out)

    def test_closure_kept_as_a_value(self):
        out = rust("fn main() {\n    let double = |n| n * 2;\n}")
        self.assertIn("takes 'n' and gives back 'n' times 2", out)

    def test_len_covers_text_and_lists(self):
        out = rust(
            'fn main() {\n    let s = String::from("Hi");\n'
            '    println!("{}", s.len());\n}'
        )
        self.assertIn("the length of 's' (how many items or characters it holds)", out)

    def test_iterator_steps_are_not_dropped_before_count(self):
        out = rust(
            "fn main() {\n"
            "    let big = scores.iter().filter(|s| *s > 5).count();\n"
            "}"
        )
        low = out.lower()
        # The filter must survive: this is NOT simply "how many items are in scores".
        self.assertIn("keeping only the ones (each called 's')", low)
        self.assertNotIn("how many items are in 'scores'", low)

    def test_iterator_steps_are_not_dropped_before_sum(self):
        out = rust(
            "fn main() {\n"
            "    let t: i32 = scores.iter().map(|s| s * 2).sum();\n"
            "}"
        )
        low = out.lower()
        self.assertIn("the total you get by adding up", low)
        self.assertIn("changed into 's' times 2", low)
        self.assertNotIn("adding up every item in 'scores'", low)

    def test_plain_iter_sum_and_count_keep_the_short_wording(self):
        out = rust(
            "fn main() {\n"
            "    let t: i32 = scores.iter().sum();\n"
            "    let c = scores.iter().count();\n"
            "}"
        )
        low = out.lower()
        self.assertIn("the total you get by adding up every item in 'scores'", low)
        self.assertIn("how many items are in 'scores'", low)

    def test_vec_macro_followed_by_a_method_is_not_garbled(self):
        out = rust("fn main() {\n    let n = vec![1, 2, 3].len();\n}")
        low = out.lower()
        self.assertIn("a list containing 1, 2 and 3", low)
        self.assertNotIn("3].len(", low)

    def test_vec_macro_followed_by_a_position_is_not_garbled(self):
        out = rust("fn main() {\n    let z = vec![1, 2][0];\n}")
        low = out.lower()
        self.assertIn("create a value called 'z'", low)
        # Honest verbatim fallback, not a bogus "list containing 1 and `2][0`".
        self.assertIn("`vec![1, 2][0]`", low)
        self.assertNotIn("a list containing 1 and", low)

    def test_bare_vec_macro_still_reads_as_a_list(self):
        out = rust(
            "fn main() {\n"
            "    let a = vec![1, 2, 3];\n"
            "    let b = vec![];\n"
            "    let c = vec![0; 5];\n"
            "}"
        )
        low = out.lower()
        self.assertIn("a list containing 1, 2 and 3", low)
        self.assertIn("a new, empty list", low)
        self.assertIn("a list holding 5 copies of 0", low)

    def test_some_with_a_literal_tests_the_value_instead_of_naming_it(self):
        out = rust(
            "fn f(v: Option<i32>) -> i32 {\n"
            "    match v {\n"
            "        Some(0) => 100,\n"
            "        Some(n) => n,\n"
            "        None => -1,\n"
            "    }\n"
            "}"
        )
        low = out.lower()
        self.assertIn("the value is actually there and it is 0", low)
        self.assertNotIn("calling it '0'", low)
        self.assertIn("the value is actually there (calling it 'n')", low)

    def test_ok_and_err_with_literals_test_the_value(self):
        out = rust(
            "fn g(r: Result<i32, u32>) {\n"
            "    match r {\n"
            "        Ok(0) => a(),\n"
            "        Err(404) => c(),\n"
            "        Err(e) => d(e),\n"
            "    }\n"
            "}"
        )
        low = out.lower()
        self.assertIn("it succeeded and the answer is 0", low)
        self.assertIn("it failed with the error 404", low)
        self.assertNotIn("calling the answer '0'", low)
        self.assertNotIn("calling the error '404'", low)
        self.assertIn("it failed (calling the error 'e')", low)

    def test_writing_to_a_list_position_reads_as_a_position(self):
        out = rust(
            "fn main() {\n"
            "    grid[i] = 7;\n"
            "    let a = grid[i];\n"
            "}"
        )
        low = out.lower()
        self.assertIn("change the item at position 'i' in 'grid' to 7", low)
        self.assertNotIn("store 7 under the entry", low)

    def test_tail_format_macro_hands_back_the_text(self):
        out = rust(
            "impl Robot {\n"
            "    fn greet(&self) -> String {\n"
            '        format!("Hi, I am {}", self.name)\n'
            "    }\n"
            "}"
        )
        low = out.lower()
        self.assertIn("hand back a piece of text that reads", low)
        self.assertIn("hi, i am [self.name]", low)
        self.assertNotIn("ready-made shortcut called 'format!'", low)

    def test_unterminated_block_comment_with_many_stars_finishes_fast(self):
        code = "/*" + "*" * 5000 + "\nfn main() {}"
        start = time.perf_counter()
        out = translate(code, language="rust")
        self.assertLess(time.perf_counter() - start, 3.0)
        self.assertTrue(out.strip())

    def test_block_comments_still_become_programmer_notes(self):
        out = rust(
            "/* first note */\n"
            "fn main() {\n"
            "    /**\n"
            "     * second note\n"
            "     */\n"
            "    let x = 1;\n"
            "}"
        )
        low = out.lower()
        self.assertIn('note from the programmer: "first note"', low)
        self.assertIn('note from the programmer: "second note"', low)

    def test_deeply_nested_parens_finish_fast(self):
        code = "(" * 10000 + "1" + ")" * 10000
        start = time.perf_counter()
        out = translate(code, language="rust")
        self.assertLess(time.perf_counter() - start, 3.0)
        self.assertTrue(out.strip())


if __name__ == "__main__":
    unittest.main()

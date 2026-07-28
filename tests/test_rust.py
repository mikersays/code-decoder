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
        self.assertIn("to use it, you give it 'a' (a whole number) and 'b' (a whole number)", low)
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
        self.assertIn('some text that reads "hi [name]"', low)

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
        self.assertIn("call each one 'guest' and do the following:", low)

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
        self.assertIn(
            "stop repeating right here and move on to whatever comes after "
            "this repeating block",
            low,
        )
        self.assertIn("skip the rest of this round and start the next round", low)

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
        self.assertIn("give every circle an ability called 'area'", low)
        self.assertNotIn("behavior", low)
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
        self.assertIn("(each called 's')", low)
        self.assertIn("'s' is more than 5", low)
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
        self.assertIn("hand back some text that reads", low)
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


class TestRustReadabilityRound2(unittest.TestCase):
    """Findings from reading whole Rust programs as a non-programmer."""

    def test_one_line_function_bodies_are_not_swallowed(self):
        out = rust(
            """
            impl Counter {
                fn new() -> Counter { Counter { hits: 0 } }
                fn get(&self) -> u32 { self.hits }
                fn bump(&mut self) { self.hits += 1; }
            }
            """
        )
        low = out.lower()
        # The body must appear, and must not have been read as a return type.
        self.assertNotIn("hands back a `u32 { self.hits }`", low)
        self.assertNotIn("`counter { counter { hits: 0 } }`", low)
        self.assertIn("hands back a whole number", low)
        self.assertIn("hand back a new 'counter' with 'hits' set to 0", low)
        self.assertIn("hand back the value of 'self.hits'", low)
        self.assertIn("increase 'self.hits' by 1", low)

    def test_one_line_struct_definition_lists_its_fields(self):
        out = rust("struct Counter { hits: u32 }")
        low = out.lower()
        self.assertNotIn("run this instruction", low)
        self.assertIn("define a blueprint called 'counter'", low)
        self.assertIn("'hits' — a whole number", low)

    def test_one_line_if_else_becomes_two_blocks(self):
        out = rust(
            'fn main() {\n'
            '    if x > 0 { println!("right"); } else { println!("left"); }\n'
            "}"
        )
        low = out.lower()
        self.assertNotIn("run this instruction", low)
        self.assertIn("if 'x' is more than 0, then do the following", low)
        self.assertIn('display the message "right"', low)
        self.assertIn("otherwise, do the following instead", low)
        self.assertIn('display the message "left"', low)

    def test_empty_function_says_it_does_nothing(self):
        out = rust("fn ping() {}\nfn main() {}")
        low = out.lower()
        self.assertIn(
            "called 'ping'. it needs nothing to start. it does nothing at all.",
            low,
        )
        self.assertIn("starting point of the program — it does nothing at all", low)

    def test_struct_value_in_a_return_keeps_the_error_meaning(self):
        out = rust(
            """
            impl Account {
                fn withdraw(&mut self, amount: f64) -> Result<f64, BankError> {
                    if amount > self.balance {
                        return Err(BankError::InsufficientFunds {
                            needed: amount,
                            available: self.balance,
                        });
                    }
                    Ok(self.balance)
                }
            }
            """
        )
        low = out.lower()
        self.assertIn("give up here and hand back an error answer", low)
        self.assertIn("'needed' set to 'amount'", low)
        self.assertIn("'available' set to 'self.balance'", low)
        self.assertNotIn("run this instruction: `needed: amount,`", low)
        self.assertNotIn("hand back the result of `err(", low)

    def test_struct_value_as_a_call_argument_stays_one_step(self):
        out = rust(
            """
            impl TaskList {
                fn add(&mut self, title: &str) {
                    self.tasks.push(Task {
                        id: 1,
                        title: title.to_string(),
                        done: false,
                    });
                }
            }
            """
        )
        low = out.lower()
        self.assertIn("add a new 'task' with", low)
        self.assertIn("'done' set to false", low)
        self.assertIn("to the end of the list 'self.tasks'", low)
        self.assertNotIn("run this instruction: `done: false,`", low)

    def test_bare_struct_value_written_over_several_lines(self):
        out = rust(
            """
            impl Default for Config {
                fn default() -> Self {
                    Config {
                        name: String::from("app"),
                        retries: 3,
                    }
                }
            }
            """
        )
        low = out.lower()
        self.assertIn("hand back a new 'config' with", low)
        self.assertIn("'retries' set to 3", low)
        self.assertNotIn("run this instruction: `config {`", low)

    def test_match_that_decides_a_value_does_not_read_as_a_return(self):
        out = rust(
            """
            fn parse_celsius(raw: &str) -> Result<f64, ConvertError> {
                let value: f64 = match raw.parse() {
                    Ok(v) => v,
                    Err(_) => return Err(ConvertError::NotANumber),
                };
                Ok(value)
            }
            """
        )
        low = out.lower()
        # The successful arm only decides 'value'; it does not end the function.
        self.assertIn("the value is 'v'", low)
        self.assertNotIn(
            "hand back the value of 'v' as the answer of these steps", low
        )
        # The failing arm really does end the function, and still says so.
        self.assertIn("give up here and hand back an error answer", low)

    def test_struct_value_as_a_match_answer_stays_one_step(self):
        out = rust(
            """
            fn pick(k: Kind) -> Shape {
                match k {
                    Kind::A => Shape {
                        w: 1.0,
                        h: 2.0,
                    },
                    _ => Shape::default(),
                }
            }
            """
        )
        low = out.lower()
        self.assertIn("hand back a new 'shape' with 'w' set to 1.0", low)
        self.assertNotIn("run this instruction: `w: 1.0,`", low)

    def test_struct_value_assigned_to_a_field_stays_one_step(self):
        out = rust(
            "fn set() {\n"
            "    self.cfg = Config {\n"
            "        retries: 2,\n"
            "    };\n"
            "}"
        )
        low = out.lower()
        self.assertIn("change 'self.cfg' to a new 'config' with 'retries' set to 2", low)

    def test_a_let_struct_value_keeps_its_step_by_step_wording(self):
        out = rust(
            "fn set() {\n"
            "    let keep = Config {\n"
            "        retries: 3,\n"
            "    };\n"
            "}"
        )
        low = out.lower()
        self.assertIn("create a new 'config' called 'keep', filled in like this", low)
        self.assertIn("its 'retries' is set to 3", low)

    def test_a_call_deciding_a_value_is_not_read_as_an_action(self):
        out = rust(
            "fn f() {\n"
            "    let s = match k {\n"
            "        Kind::A => Shape::default(),\n"
            "        _ => other(1),\n"
            "    };\n"
            "}"
        )
        low = out.lower()
        self.assertIn("the value is the answer from running 'shape::default'", low)
        self.assertNotIn(
            "run the set of instructions called 'shape::default'", low
        )

    def test_path_qualified_trait_impl_is_recognised(self):
        out = rust(
            'impl fmt::Display for Task {\n'
            "    fn fmt(&self, f: &mut fmt::Formatter) -> fmt::Result {\n"
            '        write!(f, "#{} {}", self.id, self.title)\n'
            "    }\n"
            "}"
        )
        low = out.lower()
        self.assertNotIn("run this instruction: `impl fmt::display for task {`", low)
        self.assertIn("here is how a 'task' turns itself into text", low)
        self.assertIn('write out the text "#[self.id] [self.title]"', low)

    def test_other_path_qualified_traits_keep_the_role_wording(self):
        out = rust("impl std::ops::Add for Money {\n    fn add(self) {}\n}")
        low = out.lower()
        self.assertIn("here is how every 'money' does the 'add' role", low)

    def test_chained_arithmetic_is_spelled_out(self):
        out = rust("fn c_to_f(c: f64) -> f64 {\n    c * 9.0 / 5.0 + 32.0\n}")
        low = out.lower()
        self.assertNotIn("run this instruction", low)
        self.assertIn(
            "hand back ('c' times 9.0 divided by 5.0) plus 32.0 as the answer",
            low,
        )

    def test_bracketed_arithmetic_keeps_its_grouping(self):
        out = rust("fn f_to_c(f: f64) -> f64 {\n    (f - 32.0) * 5.0 / 9.0\n}")
        low = out.lower()
        self.assertIn("('f' minus 32.0) times 5.0 divided by 9.0", low)

    def test_single_remainder_still_reads_as_a_remainder(self):
        out = rust("fn main() {\n    let r = n % 3;\n}")
        self.assertIn("the remainder of dividing 'n' by 3", out)

    def test_counting_filtered_items_reads_as_a_sentence(self):
        out = rust(
            """
            impl TaskList {
                fn pending(&self) -> usize {
                    self.tasks.iter().filter(|t| !t.done).count()
                }
            }
            """
        )
        low = out.lower()
        self.assertIn(
            "hand back the number of items in 'self.tasks' "
            "(each called 't') where 't.done' is not true",
            low,
        )
        self.assertNotIn("`!t.done`", low)
        self.assertNotIn("use its 'count' ability", low)

    def test_entry_or_insert_reads_as_a_lookup_table_slot(self):
        out = rust(
            "fn main() {\n"
            "    *counts.entry(key).or_insert(0) += 1;\n"
            "}"
        )
        low = out.lower()
        self.assertIn(
            "increase the entry for 'key' in 'counts' "
            "(starting it at 0 if it is not there yet) by 1",
            low,
        )
        self.assertNotIn("the answer from having the answer from having", low)

    def test_reading_lines_from_standard_input(self):
        out = rust(
            "fn main() {\n"
            "    for line in stdin.lock().lines() {\n"
            '        println!("{}", line);\n'
            "    }\n"
            "}"
        )
        low = out.lower()
        self.assertIn("go through the lines of 'stdin' one at a time", low)
        self.assertNotIn("the answer from having the answer from having", low)

    def test_adding_up_the_values_of_a_lookup_table(self):
        out = rust("fn main() {\n    let total: u32 = tally.values().sum();\n}")
        low = out.lower()
        self.assertIn("adding up the values in 'tally'", low)
        self.assertNotIn("the answer from having the answer from having", low)

    def test_unreadable_tail_expression_still_says_it_is_handed_back(self):
        out = rust("fn weird() -> i32 {\n    a[b][c] ^ d\n}")
        low = out.lower()
        self.assertIn("hand back whatever `a[b][c] ^ d` works out to", low)
        self.assertNotIn("run this instruction", low)

    def test_wrapped_call_arguments_are_joined_into_one_step(self):
        out = rust(
            "fn main() {\n"
            "    let total = compute(\n"
            "        x,\n"
            "        y,\n"
            "    );\n"
            "}"
        )
        low = out.lower()
        self.assertIn("running 'compute' with 'x' and 'y'", low)
        self.assertNotIn("`compute(`", low)

    def test_a_closure_body_is_still_kept_as_separate_steps(self):
        out = rust(
            "fn main() {\n"
            "    names.iter().for_each(|n| {\n"
            '        println!("{}", n);\n'
            '        println!("done");\n'
            "    });\n"
            "}"
        )
        low = out.lower()
        self.assertIn('display the message "[n]" on the screen', low)
        self.assertIn('display the message "done" on the screen', low)

    def test_one_line_blocks_finish_fast(self):
        code = "fn f() {" + "{" * 4000 + "}" * 4000 + "}"
        start = time.perf_counter()
        out = translate(code, language="rust")
        self.assertLess(time.perf_counter() - start, 3.0)
        self.assertTrue(out.strip())

    def test_many_one_line_functions_finish_fast(self):
        code = "\n".join(f"fn f{i}() -> i32 {{ {i} }}" for i in range(2000))
        start = time.perf_counter()
        out = translate(code, language="rust")
        self.assertLess(time.perf_counter() - start, 3.0)
        self.assertIn("hand back 0 as the answer of these steps", out.lower())


class TestRustSharedVoice(unittest.TestCase):
    """The project-wide glossary: every language words these ideas the same.

    These assertions exist to stop the Rust translator drifting back to its
    own private phrasings for ideas that all ten languages share.
    """

    def test_function_definition_says_what_you_give_it(self):
        out = rust(
            """
            fn greet(name: &str) {
                println!("{name}");
            }
            fn pay(a: u32, b: &str) -> u32 {
                a
            }
            fn mix(a: &str, b: u32, c: Thing) {
                println!("x");
            }
            """
        )
        low = out.lower()
        self.assertIn("define a set of instructions called 'greet'.", low)
        self.assertIn("to use it, you give it 'name' (some text).", low)
        self.assertIn(
            "to use it, you give it 'a' (a whole number) and 'b' (some text).",
            low,
        )
        self.assertIn(
            "to use it, you give it 'a' (some text), 'b' (a whole number) "
            "and 'c' (a 'thing').",
            low,
        )
        self.assertIn("when it finishes, it hands back a whole number.", low)
        self.assertIn("here is what it does:", low)
        # the old private wording must not come back
        self.assertNotIn("to work, it needs", low)

    def test_function_with_no_inputs_says_so(self):
        out = rust("fn tick() {\n    println!(\"t\");\n}")
        self.assertIn("It needs nothing to start.", out)

    def test_method_definition_is_an_ability_of_one_thing(self):
        out = rust(
            """
            struct Cart {
                total: f64,
            }

            impl Cart {
                fn label(&self, prefix: &str) -> String {
                    String::new()
                }
            }
            """
        )
        low = out.lower()
        # the noun matches the blueprint sentence's own noun ("carts")
        self.assertIn("blueprint called 'cart' for making carts.", low)
        self.assertIn("give every cart an ability called 'label'.", low)
        self.assertIn("to use it, you give it 'prefix' (some text).", low)
        self.assertIn(
            "inside these steps, 'self' means the particular cart being used.",
            low,
        )
        for banned in ("behavior", "action called", "instructions called 'label'"):
            self.assertNotIn(banned, low)

    def test_blueprint_sentence_lists_what_each_one_keeps(self):
        out = rust("struct Point {\n    x: i32,\n}")
        self.assertIn(
            "Define a blueprint called 'Point' for making points. "
            "Each one keeps track of:",
            out,
        )

    def test_loop_over_a_collection_keeps_the_shared_skeleton(self):
        out = rust(
            """
            fn main() {
                for item in items {
                    println!("{item}");
                }
                for (i, v) in items.iter().enumerate() {
                    println!("{i} {v}");
                }
            }
            """
        )
        self.assertIn(
            "Go through 'items' one item at a time; call each one 'item' "
            "and do the following:",
            out,
        )
        # the extra true clause is inserted, but the skeleton survives
        self.assertIn("Go through 'items' one item at a time; count each ", out)
        self.assertIn("call the item itself 'v', and do the following:", out)
        self.assertNotIn("and for each one do the following", out)

    def test_a_value_that_accumulates_into_itself(self):
        out = rust(
            """
            fn main() {
                total += price;
                total = total + price;
                total = total - price;
                total -= price;
                total = total + a + b;
            }
            """
        )
        self.assertEqual(out.count("Increase 'total' by 'price'."), 2)
        self.assertEqual(out.count("Decrease 'total' by 'price'."), 2)
        self.assertIn("Increase 'total' by 'a' plus 'b'.", out)
        self.assertNotIn("Change 'total' to 'total' plus", out)
        self.assertNotIn("Change 'total' to 'total' minus", out)

    def test_repeated_subtraction_is_not_claimed_to_be_one_decrease(self):
        # total - a - b is not "decrease by (a minus b)": stay literal instead.
        out = rust("fn main() {\n    total = total - a - b;\n}")
        self.assertIn("Change 'total' to 'total' minus 'a' minus 'b'.", out)
        self.assertNotIn("Decrease 'total' by 'a' minus 'b'.", out)

    def test_a_value_that_scales_into_itself(self):
        out = rust(
            """
            fn main() {
                total *= 3;
                total = total * 3;
                total = total / 3;
                total /= 3;
            }
            """
        )
        self.assertEqual(out.count("Multiply 'total' by 3."), 2)
        self.assertEqual(out.count("Divide 'total' by 3."), 2)
        self.assertNotIn("Change 'total' to 'total' times", out)
        self.assertNotIn("Change 'total' to 'total' divided by", out)

    def test_multiply_and_divide_reach_this_object_s_own_values(self):
        out = rust(
            "fn main() {\n    self.total = self.total * 3;\n"
            "    self.count = self.count / 2;\n}"
        )
        self.assertIn("Multiply 'self.total' by 3.", out)
        self.assertIn("Divide 'self.count' by 2.", out)

    def test_a_longer_product_is_not_claimed_to_be_one_multiply(self):
        # `total * 3 + 5` multiplies before it adds, and `total / a / b` divides
        # by both — neither may be folded into "Multiply/Divide … by …".
        out = rust("fn main() {\n    total = total * 3 + 5;\n    n = n / a / b;\n}")
        self.assertNotIn("Multiply 'total'", out)
        self.assertNotIn("Divide 'n'", out)
        self.assertIn("Change 'n' to 'n' divided by 'a' divided by 'b'.", out)

    def test_scaling_something_else_keeps_the_ordinary_wording(self):
        out = rust("fn main() {\n    total = other * 3;\n    n = 3 * n;\n}")
        self.assertNotIn("Multiply", out)
        self.assertIn("Change 'total' to 'other' times 3.", out)
        self.assertIn("Change 'n' to 3 times 'n'.", out)

    def test_text_accumulation_reads_as_adding_onto_the_end(self):
        out = rust(
            'fn main() {\n    name = name + "!";\n    name += "?";\n}'
        )
        self.assertIn('Add "!" onto the end of \'name\'.', out)
        self.assertIn('Add "?" onto the end of \'name\'.', out)

    def test_leaving_a_loop_early_and_skipping_a_round(self):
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
        self.assertIn(
            "Stop repeating right here and move on to whatever comes after "
            "this repeating block.",
            out,
        )
        self.assertIn("Skip the rest of this round and start the next round.", out)

    def test_handing_a_value_back(self):
        out = rust("fn answer() -> i32 {\n    return 42;\n}")
        self.assertIn("Hand back 42 as the answer.", out)


class TestRustValueDecidingBlocks(unittest.TestCase):
    """`if` and `match` used to *produce* a value, not to run a block."""

    def test_one_line_if_else_value_reads_as_one_sentence(self):
        out = rust(
            """
            fn main() {
                let label = if total > 3 { "big" } else { "small" };
            }
            """
        )
        self.assertIn(
            "Create a value called 'label'. If 'total' is more than 3, it is "
            '"big"; otherwise it is "small".',
            out,
        )
        self.assertNotIn("`if total > 3", out)

    def test_one_line_if_else_if_chain_keeps_every_branch(self):
        out = rust(
            """
            fn main() {
                let band = if n > 10 { "high" } else if n > 5 { "middle" } else { "low" };
            }
            """
        )
        self.assertIn(
            "Create a value called 'band'. If 'n' is more than 10, it is "
            '"high"; otherwise, if \'n\' is more than 5, it is "middle"; '
            'otherwise it is "low".',
            out,
        )

    def test_value_if_keeps_the_type_and_mutability_notes(self):
        out = rust(
            """
            fn main() {
                let mut score: i32 = if won { 3 } else { 0 };
            }
            """
        )
        self.assertIn(
            "Create a value called 'score' (a whole number) (it is allowed to "
            "change later). If 'won' is true, it is 3; otherwise it is 0.",
            out,
        )

    def test_one_line_match_value_becomes_one_step_per_case(self):
        out = rust(
            """
            fn main() {
                let kind = match code { 1 => "one", 2 => "two", _ => "other" };
            }
            """
        )
        self.assertIn(
            "Create a value called 'kind'. To decide what it holds, look at the "
            "value of 'code' and pick whichever of the following cases matches:",
            out,
        )
        self.assertIn('If it is 1: the value is "one".', out)
        self.assertIn('If it is 2: the value is "two".', out)
        self.assertIn('If it is anything else: the value is "other".', out)
        self.assertNotIn("`match code", out)

    def test_multi_line_value_if_nests_as_steps_that_name_the_value(self):
        out = rust(
            """
            fn main() {
                let fee = if express {
                    log("fast");
                    base * 2
                } else {
                    base
                };
            }
            """
        )
        self.assertIn(
            "Create a value called 'fee'. To decide what it holds: if 'express' "
            "is true, work it out like this:",
            out,
        )
        self.assertIn("The value is 'base' times 2.", out)
        self.assertIn("Otherwise, work the value out like this instead:", out)
        self.assertIn("The value is 'base'.", out)
        # it is not a return: nothing is handed back out of the function here
        self.assertNotIn("as the answer of these steps", out)

    def test_multi_line_value_if_else_if_says_otherwise_if(self):
        out = rust(
            """
            fn main() {
                let tier = if n > 10 {
                    3
                } else if n > 5 {
                    2
                } else {
                    1
                };
            }
            """
        )
        self.assertIn(
            "Otherwise, if 'n' is more than 5, work the value out like this:", out
        )
        self.assertIn("The value is 2.", out)
        self.assertIn("Otherwise, work the value out like this instead:", out)

    def test_a_plain_if_else_still_reads_as_things_to_do(self):
        out = rust(
            """
            fn main() {
                if ready {
                    go();
                } else {
                    wait();
                }
            }
            """
        )
        self.assertIn("If 'ready' is true, then do the following:", out)
        self.assertIn("Otherwise, do the following instead:", out)
        self.assertNotIn("work the value out", out)

    def test_value_match_arm_with_its_own_steps_names_the_value(self):
        out = rust(
            """
            fn f(x: Option<i32>) -> i32 {
                let out = match x {
                    Some(v) => {
                        log(v);
                        v * 2
                    }
                    None => 0,
                };
            }
            """
        )
        self.assertIn("The value is 'v' times 2.", out)
        self.assertNotIn("Hand back 'v' times 2", out)

    def test_a_match_arm_answering_with_an_if_else_is_spelled_out(self):
        out = rust(
            """
            fn f(x: i32) -> i32 {
                let v = match x {
                    1 => if wide { 10 } else { 20 },
                    _ => 0,
                };
            }
            """
        )
        self.assertIn("If it is 1: if 'wide' is true, it is 10; otherwise it is 20.", out)
        self.assertNotIn("run this instruction", out.lower())

    def test_a_match_arm_whose_branches_are_steps_keeps_the_fallback(self):
        out = rust(
            """
            fn f(x: i32) {
                match x {
                    1 => if wide { go(); } else { stop(); },
                    _ => {}
                }
            }
            """
        )
        self.assertIn("`if wide { go(); } else { stop(); }`", out)

    def test_returning_a_value_if_spells_out_both_answers(self):
        out = rust(
            """
            fn f() -> i32 {
                return if ready { 1 } else { 0 };
            }
            """
        )
        self.assertIn(
            "Hand back an answer worked out like this: if 'ready' is true, it "
            "is 1; otherwise it is 0.",
            out,
        )

    def test_assigning_a_value_if_to_an_existing_value(self):
        out = rust(
            """
            fn main() {
                total = if ready { 1 } else { 0 };
            }
            """
        )
        self.assertIn(
            "Change 'total' to a value worked out like this: if 'ready' is "
            "true, it is 1; otherwise it is 0.",
            out,
        )

    def test_a_long_if_chain_becomes_steps_instead_of_one_breath(self):
        out = rust(
            """
            fn main() {
                let g = if a { 1 } else if b { 2 } else if c { 3 } else if d { 4 } else if e { 5 } else { 6 };
            }
            """
        )
        self.assertIn("To decide what it holds: if 'a' is true", out)
        self.assertIn("Otherwise, if 'e' is true, work the value out like this:", out)
        self.assertIn("The value is 6.", out)

    def test_an_if_let_value_keeps_the_honest_fallback(self):
        # `if let` in value position is deliberately left quoted verbatim
        out = rust(
            """
            fn main() {
                let n = if let Some(v) = found { v } else { 0 };
            }
            """
        )
        self.assertIn("Create a value called 'n'", out)
        self.assertIn("`if let Some(v) = found { v } else { 0 }`", out)

    def test_a_match_value_with_block_arms_keeps_the_honest_fallback(self):
        out = rust(
            """
            fn main() {
                let n = match x { Some(v) => { log(v); v }, None => 0 };
            }
            """
        )
        self.assertIn("Create a value called 'n'", out)
        self.assertIn("`match x {", out)

    def test_a_value_branch_we_cannot_word_says_so_honestly(self):
        out = rust(
            """
            fn main() {
                let d = if a { x ^ y } else { 0 };
            }
            """
        )
        self.assertIn(
            "Create a value called 'd'. If 'a' is true, it is whatever `x ^ y` "
            "works out to; otherwise it is 0.",
            out,
        )

    def test_value_deciding_blocks_finish_fast(self):
        code = "fn f() {\n    let x = " + "if a { 1 } else " * 4000 + "{ 0 };\n}"
        start = time.time()
        translate(code, language="rust")
        self.assertLess(time.time() - start, 3.0)


class TestRustEmptyImplBlocks(unittest.TestCase):
    def test_empty_impl_on_one_line_gets_a_plain_sentence(self):
        out = rust("impl Counter { }")
        self.assertIn(
            "Set aside a place for the things every 'Counter' knows how to do — "
            "for now there is nothing in it.",
            out,
        )
        self.assertNotIn("Run this instruction", out)

    def test_empty_impl_with_no_gap_between_the_braces(self):
        out = rust("impl Counter {}")
        self.assertIn("Set aside a place for the things every 'Counter'", out)
        self.assertNotIn("Run this instruction", out)

    def test_empty_impl_written_over_two_lines(self):
        out = rust("impl Counter {\n}")
        self.assertIn("Set aside a place for the things every 'Counter'", out)
        # it must not promise a list of abilities that never arrives
        self.assertNotIn("Here are the things every 'Counter' knows how to do:", out)

    def test_empty_trait_impl_says_the_role_is_taken_on_as_is(self):
        out = rust("impl Greet for Counter {}")
        self.assertIn(
            "Every 'Counter' takes on the 'Greet' role exactly as it comes, "
            "with nothing of its own to add.",
            out,
        )

    def test_empty_impl_with_generics_still_names_the_blueprint(self):
        out = rust("impl<T> Holder<T> {\n}")
        self.assertIn("Set aside a place for the things every 'Holder'", out)

    def test_a_non_empty_impl_still_lists_its_abilities(self):
        out = rust(
            """
            impl Counter {
                fn bump(&mut self) {
                    self.hits += 1;
                }
            }
            """
        )
        self.assertIn("Here are the things every 'Counter' knows how to do:", out)
        self.assertNotIn("Set aside a place", out)


if __name__ == "__main__":
    unittest.main()

"""Tests for the Go translator (stdlib unittest only)."""

import textwrap
import unittest

import code_decoder  # noqa: F401  (imports register every language)
from code_decoder.core import detect_language, translate


def go(code: str) -> str:
    return translate(textwrap.dedent(code), language="go")


class TestGoBasics(unittest.TestCase):
    def test_hello_world_package_main_and_println(self):
        out = go(
            '''
            package main

            import "fmt"

            func main() {
                fmt.Println("Hello, world")
            }
            '''
        )
        low = out.lower()
        self.assertIn("go program", low)
        self.assertIn("run directly", low)          # package main
        self.assertIn("toolbox called 'fmt'", low)  # import
        self.assertIn("starting point", low)        # func main
        self.assertIn('display the message "hello, world" on the screen', low)

    def test_short_declaration(self):
        out = go("func main() {\n    count := 10\n}")
        low = out.lower()
        self.assertIn("create a value called 'count'", low)
        self.assertIn("set it to 10", low)

    def test_var_declaration_with_type(self):
        out = go("var total int\nvar city string = \"Oslo\"")
        low = out.lower()
        self.assertIn("create a value called 'total'", low)
        self.assertIn("whole number", low)
        self.assertIn("create a value called 'city'", low)
        self.assertIn("some text", low)
        self.assertIn('"oslo"', low)

    def test_if_else(self):
        out = go(
            """
            func check(age int) {
                if age >= 18 {
                    fmt.Println("adult")
                } else {
                    fmt.Println("minor")
                }
            }
            """
        )
        low = out.lower()
        self.assertIn("if 'age' is at least 18", low)
        self.assertIn("otherwise", low)
        self.assertNotIn("boolean", low)

    def test_if_with_init_statement(self):
        out = go("func main() {\n    if n := score(); n > 0 {\n        fmt.Println(n)\n    }\n}")
        low = out.lower()
        self.assertIn("create a value called 'n'", low)
        self.assertIn("'n' is more than 0", low)

    def test_err_not_nil_pattern(self):
        out = go(
            """
            func main() {
                if err != nil {
                    return
                }
            }
            """
        )
        self.assertIn("failed", out.lower())

    def test_classic_for_loop(self):
        out = go("func main() {\n    for i := 0; i < 5; i++ {\n        fmt.Println(i)\n    }\n}")
        low = out.lower()
        self.assertIn("repeat the following 5 times", low)
        self.assertIn("counting 'i' up from 0", low)

    def test_condition_only_for_acts_like_while(self):
        out = go("func main() {\n    for lives > 0 {\n        lives--\n    }\n}")
        low = out.lower()
        self.assertIn("keep repeating", low)
        self.assertIn("as long as 'lives' is more than 0", low)
        self.assertIn("decrease 'lives' by 1", low)

    def test_for_range_loop(self):
        out = go(
            """
            func main() {
                for i, name := range guests {
                    fmt.Println(i, name)
                }
            }
            """
        )
        self.assertIn(
            "Go through 'guests' one item at a time; call each one 'name', with "
            "its position or label called 'i', and do the following:",
            out,
        )

    def test_slices_and_maps(self):
        out = go(
            """
            func main() {
                days := []string{"Mon", "Tue"}
                ages := make(map[string]int)
                ages["Ada"] = 36
                days = append(days, "Wed")
            }
            """
        )
        low = out.lower()
        self.assertIn("list", low)
        self.assertIn('"mon"', low)
        self.assertIn("lookup table", low)
        self.assertIn("store 36 under the entry \"ada\"", low)
        self.assertIn('add "wed" to the end of the list \'days\'', low)

    def test_struct_definition(self):
        out = go(
            """
            type User struct {
                Name string
                Age  int
            }
            """
        )
        low = out.lower()
        self.assertIn("blueprint called 'user' for making users", low)
        self.assertIn("each one keeps track of:", low)
        self.assertIn("'name' — some text", low)
        self.assertIn("'age' — a whole number", low)

    def test_method_with_receiver(self):
        out = go(
            """
            func (u User) Greet() string {
                return "Hi, " + u.Name
            }
            """
        )
        low = out.lower()
        self.assertIn("give every user an ability called 'greet'", low)
        self.assertIn("'u' means the particular user being used", low)
        self.assertNotIn("behavior called", low)
        self.assertNotIn("a set of instructions called 'greet'", low)
        self.assertIn("hand back", low)
        self.assertIn("joined together with", low)

    def test_function_with_multiple_return_values(self):
        out = go(
            """
            func divide(a, b int) (int, error) {
                if b == 0 {
                    return 0, errors.New("cannot divide by zero")
                }
                return a / b, nil
            }
            """
        )
        low = out.lower()
        self.assertIn("set of instructions called 'divide'", low)
        self.assertIn("hands back 2 things", low)
        self.assertIn("error report", low)
        self.assertIn("nothing went wrong", low)

    def test_defer(self):
        out = go("func main() {\n    defer file.Close()\n}")
        low = out.lower()
        self.assertIn("just before this set of instructions finishes", low)
        self.assertIn("'close'", low)

    def test_go_keyword_runs_in_background(self):
        out = go("func main() {\n    go fetchWeather(city)\n}")
        low = out.lower()
        self.assertIn("in the background", low)
        self.assertIn("carries on without waiting", low)
        self.assertIn("'fetchweather'", low)

    def test_channels_send_and_receive(self):
        out = go(
            """
            func main() {
                results := make(chan int)
                results <- 42
                answer := <-results
            }
            """
        )
        low = out.lower()
        self.assertIn("message channel called 'results'", low)
        self.assertIn("send 42 through the channel 'results'", low)
        self.assertIn("wait for a message to arrive through the channel", low)
        self.assertIn("store it in a new value called 'answer'", low)

    def test_printf_format_verbs_are_decoded(self):
        out = go('func main() {\n    fmt.Printf("Day %d: %s\\n", i, name)\n}')
        low = out.lower()
        self.assertIn('display the message "day [i]: [name]"', low)
        self.assertIn("filled in with that value", low)

    def test_comments_become_programmer_notes(self):
        out = go("// pick the warmest day\ntemp := 31 // in Celsius")
        low = out.lower()
        self.assertIn('note from the programmer: "pick the warmest day"', low)
        self.assertIn('note from the programmer: "in celsius"', low)

    def test_garbage_input_does_not_crash(self):
        garbage = "@@@ ??? }{ ((( func func func ::= <-<-<- \x00 ~~~!!!"
        out = translate(garbage, language="go")
        self.assertTrue(out.strip())
        out2 = translate("", language="go")
        self.assertIn("empty", out2.lower())

    def test_nesting_produces_deeper_indentation(self):
        out = go(
            """
            func main() {
                for i := 0; i < 3; i++ {
                    if i > 1 {
                        fmt.Println(i)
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

    def test_autodetection_picks_go(self):
        snippet = textwrap.dedent(
            """
            package main

            import "fmt"

            func add(a, b int) int {
                return a + b
            }

            func main() {
                total := add(2, 3)
                if total != 5 {
                    fmt.Println("math is broken")
                }
                fmt.Printf("total = %d\\n", total)
            }
            """
        )
        self.assertEqual(detect_language(snippet), "go")

    def test_golang_alias_and_extension(self):
        out = translate("x := 1", language="golang")
        self.assertIn("create a value called 'x'", out.lower())
        self.assertEqual(detect_language("x := 1", filename="weather.go"), "go")


class TestGoConcurrencyAndTypes(unittest.TestCase):
    def test_interface_definition(self):
        out = go(
            """
            type Shape interface {
                Area() float64
                fmt.Stringer
            }
            """
        )
        low = out.lower()
        self.assertIn("define a role called 'shape'", low)
        self.assertIn("counts as a 'shape'", low)
        self.assertIn("be asked to 'area'", low)
        self.assertIn("hands back a number", low)
        self.assertIn("everything a 'fmt.stringer' can do", low)
        self.assertNotIn("run this instruction", low)

    def test_select_statement(self):
        out = go(
            """
            func main() {
                select {
                case msg := <-ch:
                    fmt.Println(msg)
                case out <- result:
                    fmt.Println("sent")
                default:
                    fmt.Println("nothing yet")
                }
            }
            """
        )
        low = out.lower()
        self.assertIn("wait here until one of the following can happen", low)
        self.assertIn("when a message arrives through the channel 'ch'", low)
        self.assertIn("store it in a new value called 'msg'", low)
        self.assertIn("when the channel 'out' is ready to take a message", low)
        self.assertIn("none of those can happen right away", low)
        self.assertNotIn("run this instruction", low)

    def test_select_case_bodies_are_indented_deeper(self):
        out = go(
            """
            func main() {
                select {
                case <-done:
                    fmt.Println("done")
                }
            }
            """
        )
        lines = out.splitlines()
        case_line = next(l for l in lines if "arrives through the channel" in l)
        body_line = next(l for l in lines if "Display" in l)
        indent = lambda l: len(l) - len(l.lstrip())
        self.assertLess(indent(case_line), indent(body_line))

    def test_type_switch(self):
        out = go(
            """
            func describe(x interface{}) {
                switch v := x.(type) {
                case string, int:
                    fmt.Println(v)
                case nil:
                    fmt.Println("nothing")
                }
            }
            """
        )
        low = out.lower()
        self.assertIn("look at what kind of thing 'x' is", low)
        self.assertIn("'v' is a handy name", low)
        self.assertIn("if it is some text or a whole number", low)
        self.assertIn("if it is nothing at all", low)

    def test_type_assertion_comma_ok(self):
        out = go("func main() {\n    v, ok := data.(string)\n}")
        low = out.lower()
        self.assertIn("check whether 'data' is really some text", low)
        self.assertIn("store it in a new value called 'v'", low)
        self.assertIn("store in 'ok' whether it really was", low)
        self.assertNotIn("'data.'", low)

    def test_type_assertion_single_value(self):
        out = go("func main() {\n    t := data.(int)\n}")
        low = out.lower()
        self.assertIn("'data' treated as a whole number", low)
        self.assertIn("stops with an error if it is not", low)

    def test_multiline_pointer_struct_literal(self):
        out = go(
            """
            func main() {
                u := &User{
                    Name: "Ada",
                    Age:  36,
                }
            }
            """
        )
        low = out.lower()
        self.assertIn("create a new 'user' called 'u'", low)
        self.assertIn("its 'name' is set to \"ada\"", low)
        self.assertIn("its 'age' is set to 36", low)
        self.assertNotIn("run this instruction", low)

    def test_defer_with_anonymous_function(self):
        out = go(
            """
            func main() {
                defer func() {
                    fmt.Println("cleanup")
                }()
            }
            """
        )
        low = out.lower()
        self.assertIn("just before this set of instructions finishes", low)
        self.assertIn("do the following", low)
        self.assertIn('display the message "cleanup"', low)
        self.assertNotIn("`func()", low)

    def test_return_bare_err(self):
        out = go(
            """
            func run() error {
                if err != nil {
                    return err
                }
                return nil
            }
            """
        )
        low = out.lower()
        self.assertIn("hand the error report back to whoever asked", low)
        self.assertIn("something went wrong", low)


class TestGoRegressions(unittest.TestCase):
    def test_break_and_continue_avoid_loop_jargon(self):
        out = go(
            """
            package main
            func main() {
            \tfor {
            \t\tif x > 1 {
            \t\t\tbreak
            \t\t}
            \t\tcontinue
            \t}
            }
            """
        )
        self.assertIn("Stop repeating right here", out)
        self.assertIn("start the next round.", out)
        self.assertNotIn("loop", out.lower())

    def test_errorf_without_placeholders_has_no_bracket_note(self):
        out = go(
            """
            package main
            import "fmt"
            func divide(a, b int) (int, error) {
            \tif b == 0 {
            \t\treturn 0, fmt.Errorf("cannot divide by zero")
            \t}
            \treturn a / b, nil
            }
            """
        )
        self.assertIn('an error report saying "cannot divide by zero"', out)
        self.assertNotIn("[bracketed]", out)

    def test_errorf_with_placeholders_keeps_bracket_note(self):
        out = go(
            """
            package main
            import "fmt"
            func check(n int) error {
            \treturn fmt.Errorf("bad value %d", n)
            }
            """
        )
        self.assertIn("[bracketed]", out)

    def test_one_line_func_body_is_explained_not_reported_as_return_type(self):
        out = go("func greet(n string) { fmt.Println(n) }")
        low = out.lower()
        self.assertIn("define a set of instructions called 'greet'", low)
        self.assertIn("display the value of 'n' on the screen", low)
        self.assertNotIn("hands back", low)
        self.assertNotIn("fmt.println(n) }", low)

    def test_one_line_method_reports_real_return_type_and_body(self):
        out = go("func (r Rect) Area() float64 { return r.W * r.H }")
        low = out.lower()
        self.assertIn("hands back a number with decimals", low)
        self.assertIn("hand back 'r.w' times 'r.h' as the answer", low)
        self.assertNotIn("{ return", low)

    def test_one_line_func_with_several_steps_lists_each_step(self):
        out = go("func reset(c *Counter) { c.n = 0; c.name = \"\" }")
        low = out.lower()
        self.assertIn("change 'c.n' to 0", low)
        self.assertIn("change 'c.name'", low)

    def test_switch_with_setup_step_explains_it_and_keeps_the_subject(self):
        out = go(
            """
            switch grade := score / 10; grade {
            case 9:
            \tfmt.Println("A")
            }
            """
        )
        low = out.lower()
        self.assertIn("first, create a value called 'grade'", low)
        self.assertIn("'score' divided by 10", low)
        self.assertIn("then look at the value of 'grade'", low)
        self.assertNotIn("`10; grade`", low)

    def test_switch_with_setup_step_and_no_subject_checks_conditions(self):
        out = go(
            """
            switch x := f(); {
            case x > 1:
            \tfmt.Println("big")
            }
            """
        )
        low = out.lower()
        self.assertIn("first, create a value called 'x'", low)
        self.assertIn("then check the following possibilities in order", low)

    def test_struct_field_with_multi_word_type_keeps_name_and_type_apart(self):
        out = go(
            """
            type Hub struct {
            \tinbox chan int
            \tdone <-chan bool
            \tRun func(int) error
            \tx, y int
            \tsync.Mutex
            }
            """
        )
        low = out.lower()
        self.assertIn("'inbox' — a message channel for passing whole numbers", low)
        self.assertIn("'done' — a message channel carrying true/false values", low)
        self.assertIn("'run' — a `func(int) error`", low)
        self.assertIn("'x' and 'y' — each a whole number", low)
        self.assertIn("'sync.mutex' — a 'sync.mutex'", low)
        self.assertNotIn("'inbox chan'", low)

    def test_var_of_list_or_lookup_table_starts_empty_not_at_zero(self):
        out = go("var xs []int\nvar names []string\nvar counts map[string]int")
        low = out.lower()
        self.assertIn("a list of whole numbers, starting empty", low)
        self.assertIn("a list of pieces of text, starting empty", low)
        self.assertIn(
            "a lookup table matching pieces of text to whole numbers, "
            "starting empty",
            low,
        )
        self.assertNotIn("starting at 0", low)

    def test_var_of_plain_types_keeps_its_starting_value_wording(self):
        out = go("var n int\nvar s string\nvar ok bool")
        low = out.lower()
        self.assertIn("a whole number, starting at 0", low)
        self.assertIn("some text, starting as empty text", low)
        self.assertIn("a true/false value, starting as false", low)

    def test_empty_map_literal_does_not_invent_a_type_name(self):
        out = go("func main() {\n\tm := map[string]string{}\n\tn := map[string]int{}\n}")
        low = out.lower()
        self.assertIn(
            "an empty lookup table matching pieces of text to pieces of text", low
        )
        self.assertIn(
            "an empty lookup table matching pieces of text to whole numbers", low
        )
        self.assertNotIn("stringx", low)
        self.assertNotIn("intx", low)

    def test_return_type_containing_braces_survives_body_detection(self):
        out = go(
            """
            func a() interface{} {
            \treturn nil
            }
            func b() chan struct{} {
            \treturn nil
            }
            """
        )
        self.assertIn("hands back a `interface{}`", out)
        self.assertIn("passing `struct{}` values", out)

    def test_deeply_nested_parentheses_finish_quickly(self):
        import time

        code = "x := " + "(" * 8000 + "1" + ")" * 8000
        start = time.time()
        out = translate(code, language="go")
        self.assertLess(time.time() - start, 2.0)
        self.assertIn("Create a value called 'x'", out)


class TestGoReadability(unittest.TestCase):
    """Wordings a reader with no programming background got wrong or lost on."""

    def test_returned_comparison_is_a_yes_no_answer_not_a_lookup(self):
        # `names[i] < names[j]` used to be mis-read as one lookup whose
        # position was the nonsense text `i] < names[j`.
        out = go(
            """
            package main
            func less(names []string, i, j int) bool {
            \treturn names[i] < names[j]
            }
            """
        )
        self.assertIn(
            "Hand back true if the item at position 'i' in 'names' is less than "
            "the item at position 'j' in 'names', and false if not.",
            out,
        )
        self.assertNotIn("i] < names[j", out)

    def test_comparing_two_lookup_entries_is_not_one_position(self):
        out = go(
            """
            package main
            func main() {
            \tchanged := m["a"] != m["b"]
            \t_ = changed
            }
            """
        )
        self.assertIn('the entry stored under "a" in \'m\'', out)
        self.assertIn('the entry stored under "b" in \'m\'', out)
        self.assertNotIn('"a"] != m["b"', out)

    def test_return_len_zero_reads_like_the_matching_if(self):
        out = go(
            """
            package main
            func blank(s string) bool {
            \treturn len(s) == 0
            }
            """
        )
        self.assertIn("Hand back true if 's' is empty, and false if not.", out)
        self.assertNotIn("`len(s) == 0`", out)

    def test_wrapped_call_arguments_become_one_step(self):
        out = go(
            """
            package main
            func main() {
            \ttotal := add(score,
            \t\t10)
            \tfmt.Printf("%d rounds\\n",
            \t\tp.Rounds)
            }
            """
        )
        self.assertIn(
            "Create a value called 'total' and set it to the answer from "
            "running 'add' with 'score' and 10.",
            out,
        )
        self.assertNotIn("`add(score,`", out)
        self.assertNotIn("Run this instruction: `10)`", out)
        self.assertIn('"[p.Rounds] rounds"', out)

    def test_import_block_survives_the_line_joining_pass(self):
        out = go(
            """
            package main

            import (
            \t"errors"
            \t"fmt"
            )
            """
        )
        self.assertIn("Bring in some toolboxes of ready-made code:", out)
        self.assertIn("toolbox called 'errors'", out)
        self.assertIn("toolbox called 'fmt'", out)
        self.assertNotIn('`import ( "errors"', out)

    def test_sort_slice_leads_with_the_sorting(self):
        out = go(
            """
            package main
            func rank(ranked []Player) []Player {
            \tsort.Slice(ranked, func(i, j int) bool {
            \t\tif ranked[i].Points == ranked[j].Points {
            \t\t\treturn ranked[i].Name < ranked[j].Name
            \t\t}
            \t\treturn ranked[i].Points > ranked[j].Points
            \t})
            \treturn ranked
            }
            """
        )
        self.assertIn("Put the items in 'ranked' into order.", out)
        self.assertIn(
            "To compare any two of them — the one at position 'i' and the one "
            "at position 'j' — work through these steps:",
            out,
        )
        self.assertIn(
            "The one at position 'i' comes first if the 'Points' of the item at "
            "position 'i' in 'ranked' is more than the 'Points' of the item at "
            "position 'j' in 'ranked'.",
            out,
        )
        # the comparison rule's answers must not read as the method's answer
        self.assertNotIn("`ranked[i].Name < ranked[j].Name`", out)
        self.assertNotIn(
            "Hand back true if the 'Points' of the item at position 'i'", out
        )
        # the plain return after the block is unaffected
        self.assertIn("Hand back the value of 'ranked' as the answer.", out)

    def test_sort_slice_stable_mentions_ties_keeping_their_order(self):
        out = go(
            """
            package main
            func main() {
            \tsort.SliceStable(names, func(a, b int) bool {
            \t\treturn names[a] < names[b]
            \t})
            }
            """
        )
        self.assertIn("Put the items in 'names' into order.", out)
        self.assertIn("Items that tie keep the order they were already in.", out)
        self.assertIn("The one at position 'a' comes first if", out)

    def test_negating_a_field_or_call_avoids_the_double_negative(self):
        out = go(
            """
            package main
            func main() {
            \tif !t.Done {
            \t\tcount++
            \t}
            \tif !list[0].Done {
            \t\tcount++
            \t}
            \tif !list.Complete("buy milk") {
            \t\tcount++
            \t}
            }
            """
        )
        self.assertIn("If 't.Done' is not true", out)
        self.assertIn("If the 'Done' of the first item in 'list' is not true", out)
        self.assertIn(
            "If the answer from running 'list.Complete' with \"buy milk\" is "
            "not true",
            out,
        )
        self.assertNotIn("NOT true that", out)

    def test_negating_a_compound_test_still_says_not_true_that(self):
        out = go(
            """
            package main
            func main() {
            \tif !(ready && willing) {
            \t\treturn
            \t}
            }
            """
        )
        self.assertIn(
            "If it is NOT true that 'ready' is true and 'willing' is true", out
        )

    def test_comparing_with_empty_text_says_empty(self):
        out = go(
            """
            package main
            func main() {
            \tif title == "" {
            \t\treturn
            \t}
            \tif line != "" {
            \t\treturn
            \t}
            }
            """
        )
        self.assertIn("If 'title' is empty, then do the following:", out)
        self.assertIn("If 'line' is not empty, then do the following:", out)
        self.assertNotIn('is equal to ""', out)

    def test_indexed_field_reads_as_english_not_raw_code(self):
        out = go(
            """
            package main
            func (l *List) Complete(title string) bool {
            \tfor i := range l.tasks {
            \t\tif l.tasks[i].Title == title {
            \t\t\tl.tasks[i].Done = true
            \t\t\treturn true
            \t\t}
            \t}
            \treturn false
            }
            """
        )
        self.assertIn(
            "If the 'Title' of the item at position 'i' in 'l.tasks' is equal "
            "to 'title'",
            out,
        )
        self.assertIn(
            "Change the 'Done' of the item at position 'i' in 'l.tasks' to true.",
            out,
        )
        self.assertNotIn("`l.tasks[i]", out)

    def test_pointer_value_is_not_described_as_multiplication(self):
        out = go(
            """
            package main
            func main() {
            \tranked = append(ranked, *p)
            }
            """
        )
        self.assertIn("Add 'p' to the end of the list 'ranked'.", out)
        self.assertNotIn("nothing times", out)

    def test_last_item_idiom_is_said_plainly(self):
        out = go(
            """
            package main
            func main() {
            \tlast := parts[len(parts)-1]
            \t_ = last
            }
            """
        )
        self.assertIn("set it to the last item in 'parts'.", out)
        self.assertNotIn("minus 1 in 'parts'", out)

    def test_slicing_still_reads_as_a_part_of_the_list(self):
        out = go(
            """
            package main
            func main() {
            \trest := items[1:]
            \t_ = rest
            }
            """
        )
        self.assertIn("the part of 'items' from position 1 through the end", out)


class TestGoSharedVoice(unittest.TestCase):
    """The wordings every language in the project has to share, word for word.

    Go used to phrase most of these its own way ("To work, it needs one input",
    "a behavior called", "a piece of text"), which taught the reader a fresh
    vocabulary per file. These tests stop the old phrasings creeping back.
    """

    def test_function_definition_says_define_inputs_answer_then_lead_in(self):
        out = go(
            """
            package main
            func greet(name string) int {
            \treturn 42
            }
            """
        )
        self.assertIn("Define a set of instructions called 'greet'.", out)
        self.assertIn("To use it, you give it 'name' (some text).", out)
        self.assertIn("When it finishes, it hands back a whole number.", out)
        self.assertIn("Here is what it does:", out)
        self.assertNotIn("it needs one input", out)
        self.assertNotIn("a piece of text", out)

    def test_two_and_three_inputs_are_listed_as_prose(self):
        out = go(
            """
            package main
            func two(a int, b string) {
            }
            func three(a string, b int, c bool) {
            }
            """
        )
        self.assertIn(
            "To use it, you give it 'a' (a whole number) and 'b' (some text).", out
        )
        self.assertIn(
            "To use it, you give it 'a' (some text), 'b' (a whole number) and "
            "'c' (a true/false value).",
            out,
        )

    def test_function_taking_nothing_says_it_needs_nothing_to_start(self):
        out = go("package main\nfunc tick() {\n\tn++\n}")
        self.assertIn(
            "Define a set of instructions called 'tick'. It needs nothing to "
            "start. Here is what it does:",
            out,
        )

    def test_method_is_an_ability_of_the_blueprints_lowercase_noun(self):
        out = go(
            """
            package main
            type Cart struct {
            \tTotal float64
            }
            func (c Cart) Label(prefix string) string {
            \treturn prefix
            }
            """
        )
        self.assertIn("Define a blueprint called 'Cart' for making carts.", out)
        self.assertIn("Give every cart an ability called 'Label'.", out)
        self.assertIn("To use it, you give it 'prefix' (some text).", out)
        self.assertIn(
            "Inside these steps, 'c' means the particular cart being used.", out
        )
        self.assertIn("When it finishes, it hands back some text.", out)
        self.assertIn("Here is what it does:", out)
        # a method is never an "action", a "behavior" or "a set of instructions"
        self.assertNotIn("behavior", out)
        self.assertNotIn("an action called", out)
        self.assertNotIn("a set of instructions called 'Label'", out)

    def test_pointer_receiver_method_uses_the_same_ability_wording(self):
        out = go("package main\nfunc (c *Cart) Reset() {\n\tc.Total = 0\n}")
        self.assertIn("Give every cart an ability called 'Reset'.", out)
        self.assertIn(
            "Inside these steps, 'c' means the particular cart being used.", out
        )

    def test_using_a_method_calls_it_an_ability_too(self):
        out = go("package main\nfunc main() {\n\tcart.Add(item, 2)\n}")
        self.assertIn(
            "Have 'cart' use its 'Add' ability, giving it the value of 'item' "
            "and 2.",
            out,
        )
        self.assertNotIn("behavior", out)

    def test_range_loop_skeleton_is_the_shared_one(self):
        out = go(
            """
            package main
            func main() {
            \tfor _, item := range items {
            \t\tfmt.Println(item)
            \t}
            }
            """
        )
        self.assertIn(
            "Go through 'items' one item at a time; call each one 'item' and do "
            "the following:",
            out,
        )
        self.assertNotIn("calling each item", out)
        self.assertNotIn("marks the current item", out)

    def test_adding_into_a_value_says_increase_not_change_to_itself_plus(self):
        out = go(
            """
            package main
            func main() {
            \ttotal = total + price
            \ttotal += price
            \tcount = count - 1
            \tcount -= 1
            \tc.Total = c.Total + p.Price
            \tname = name + "!"
            }
            """
        )
        self.assertIn("Increase 'total' by 'price'.", out)
        self.assertIn("Decrease 'count' by 1.", out)
        self.assertIn("Increase 'c.Total' by 'p.Price'.", out)
        self.assertIn('Add "!" onto the end of \'name\'.', out)
        # the banned restatement, in either of its two spellings
        self.assertNotIn("Change 'total' to 'total' plus", out)
        self.assertNotIn("Change 'count' to 'count' minus", out)
        self.assertNotIn("by the value of 'price'", out)

    def test_multiplying_into_a_value_reads_the_same_either_way(self):
        out = go("package main\nfunc main() {\n\ttotal *= 2\n\tn = n * 3\n}")
        self.assertIn("Multiply 'total' by 2.", out)
        self.assertIn("Multiply 'n' by 3.", out)
        self.assertNotIn("Change 'n' to 'n' times", out)

    def test_dividing_into_a_value_reads_the_same_either_way(self):
        out = go("package main\nfunc main() {\n\ttotal /= 2\n\tn = n / 3\n}")
        self.assertIn("Divide 'total' by 2.", out)
        self.assertIn("Divide 'n' by 3.", out)
        self.assertNotIn("Change 'n' to 'n' divided by", out)

    def test_multiply_and_divide_reach_fields_and_lookup_entries(self):
        out = go(
            "package main\n"
            "func main() {\n"
            "\tc.Total = c.Total * 2\n"
            '\tm["k"] = m["k"] / 4\n'
            "}"
        )
        self.assertIn("Multiply 'c.Total' by 2.", out)
        self.assertIn('Divide the entry stored under "k" in \'m\' by 4.', out)

    def test_a_longer_product_is_not_folded_into_multiply(self):
        # `total * 3 + 5` multiplies before it adds, and `total / a / b` divides
        # by both — neither may become "by 3 + 5" or "by 'a' divided by 'b'".
        out = go(
            "package main\n"
            "func main() {\n"
            "\ttotal = total * 3 + 5\n"
            "\tn = n / a / b\n"
            "\tp = other * 3\n"
            "\tq = 3 * q\n"
            "}"
        )
        self.assertNotIn("Multiply 'total'", out)
        self.assertNotIn("Divide 'n'", out)
        self.assertNotIn("Multiply 'p'", out)
        self.assertNotIn("Multiply 'q'", out)
        self.assertIn("'n' divided by 'a' divided by 'b'", out)
        self.assertIn("'other' times 3", out)

    def test_break_out_of_a_loop_and_break_out_of_a_switch_differ(self):
        out = go(
            """
            package main
            func main() {
            \tswitch grade {
            \tcase 1:
            \t\tbreak
            \tdefault:
            \t\tfor {
            \t\t\tbreak
            \t\t}
            \t}
            }
            """
        )
        self.assertIn("Stop here and leave this set of cases.", out)
        self.assertIn(
            "Stop repeating right here and move on to whatever comes after this "
            "repeating block.",
            out,
        )

    def test_break_out_of_a_select_leaves_the_set_of_cases(self):
        out = go(
            """
            package main
            func main() {
            \tselect {
            \tcase <-done:
            \t\tbreak
            \t}
            }
            """
        )
        self.assertIn("Stop here and leave this set of cases.", out)
        self.assertNotIn("Stop repeating right here", out)

    def test_continue_and_return_use_the_shared_sentences(self):
        out = go(
            """
            package main
            func pick(xs []int) int {
            \tfor _, x := range xs {
            \t\tif x < 0 {
            \t\t\tcontinue
            \t\t}
            \t}
            \treturn 42
            }
            """
        )
        self.assertIn("Skip the rest of this round and start the next round.", out)
        self.assertIn("Hand back 42 as the answer.", out)

    def test_no_piece_of_text_anywhere_in_a_broad_program(self):
        out = go(
            """
            package main
            type Note struct {
            \tBody string
            }
            func (n Note) Show(prefix string) (string, error) {
            \tvar out string
            \tlabels := []string{"a"}
            \tfor _, l := range labels {
            \t\tout += l
            \t}
            \treturn fmt.Sprintf("%s", out), nil
            }
            """
        )
        self.assertNotIn("piece of text", out)
        self.assertIn("some text", out)


if __name__ == "__main__":
    unittest.main()

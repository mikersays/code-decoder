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
        self.assertIn("piece of text", low)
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
        low = out.lower()
        self.assertIn("go through 'guests' one item at a time", low)
        self.assertIn("'name'", low)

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
        self.assertIn("'name' — a piece of text", low)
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
        self.assertIn("give every 'user' a behavior called 'greet'", low)
        self.assertIn("'u' means the particular user", low)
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


if __name__ == "__main__":
    unittest.main()

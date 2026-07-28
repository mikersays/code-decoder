"""Tests for the Java plain-English translator (stdlib unittest only)."""

import textwrap
import time
import unittest

import code_decoder  # noqa: F401  (importing registers all languages)
from code_decoder.core import detect_language, translate


def decode(code: str) -> str:
    return translate(textwrap.dedent(code), language="java")


class TestJavaTranslator(unittest.TestCase):
    def test_package_and_imports(self):
        out = decode(
            "package com.example.shop;\n"
            "import java.util.ArrayList;\n"
            "import java.util.*;\n"
        )
        low = out.lower()
        self.assertIn("package", low)
        self.assertIn("'com.example.shop'", out)
        self.assertIn("bring in", low)
        self.assertIn("'arraylist'", low)
        self.assertIn("all the ready-made tools", low)

    def test_class_declaration(self):
        out = decode("public class Dog extends Animal {\n}\n")
        low = out.lower()
        self.assertIn("blueprint called 'dog'", low)
        self.assertIn("making dogs", low)
        self.assertIn("building on the 'animal' blueprint", low)

    def test_main_method(self):
        out = decode(
            """
            public class App {
                public static void main(String[] args) {
                    System.out.println("Go");
                }
            }
            """
        )
        low = out.lower()
        self.assertIn("where the program starts running", low)

    def test_typed_variable_declarations(self):
        out = decode(
            'int count = 3;\n'
            'double price = 2.5;\n'
            'String name = "Ada";\n'
            'boolean open = true;\n'
        )
        low = out.lower()
        self.assertIn("a whole number called 'count'", low)
        self.assertIn("set it to 3", low)
        self.assertIn("a number with decimals called 'price'", low)
        self.assertIn("text called 'name'", low)
        self.assertIn('the text "ada"', low)
        self.assertIn("a true/false value called 'open'", low)

    def test_println_and_print(self):
        out = decode(
            'System.out.println("Hello");\n'
            'System.out.print("Hi");\n'
            'System.out.println();\n'
        )
        low = out.lower()
        self.assertIn('display the text "hello" on the screen', low)
        self.assertIn("without moving to the next line", low)
        self.assertIn("display a blank line", low)

    def test_scanner_input(self):
        out = decode(
            "Scanner scanner = new Scanner(System.in);\n"
            "int age = scanner.nextInt();\n"
            "String name = scanner.nextLine();\n"
        )
        low = out.lower()
        self.assertIn("keyboard", low)
        self.assertIn("ask the person at the keyboard to type a whole number", low)
        self.assertIn("store it in a value called 'age'", low)
        self.assertIn("a line of text", low)

    def test_if_else(self):
        out = decode(
            """
            if (age >= 18) {
                System.out.println("adult");
            } else if (age == 13) {
                System.out.println("teen");
            } else {
                System.out.println("child");
            }
            """
        )
        low = out.lower()
        self.assertIn("if 'age' is at least 18, then:", low)
        self.assertIn("otherwise, if 'age' is equal to 13, then:", low)
        self.assertIn("otherwise:", low)

    def test_classic_for_loop(self):
        out = decode(
            'for (int i = 0; i < 5; i++) {\n'
            '    System.out.println(i);\n'
            '}\n'
        )
        low = out.lower()
        self.assertIn("repeat the following 5 times", low)
        self.assertIn("counting 'i' up from 0", low)

    def test_enhanced_for_loop(self):
        out = decode(
            'for (String title : titles) {\n'
            '    System.out.println(title);\n'
            '}\n'
        )
        low = out.lower()
        self.assertIn("go through 'titles' one item at a time", low)
        self.assertIn("call each one 'title'", low)
        self.assertIn("and do the following:", low)

    def test_while_loop_and_increase(self):
        out = decode(
            'while (count < 10) {\n'
            '    count += 2;\n'
            '    total++;\n'
            '}\n'
        )
        low = out.lower()
        self.assertIn("as long as 'count' is less than 10", low)
        self.assertIn("keep repeating", low)
        self.assertIn("increase 'count' by 2", low)
        self.assertIn("increase 'total' by 1", low)

    def test_method_definition_and_return(self):
        out = decode(
            """
            public class Bank {
                public double getBalance(String owner) {
                    return balance;
                }
                public void reset() {
                    balance = 0;
                }
            }
            """
        )
        low = out.lower()
        self.assertIn("give every bank an ability called 'getbalance'", low)
        self.assertIn("to use it, you give it 'owner' (some text)", low)
        self.assertIn("when it finishes, it hands back a number with decimals", low)
        self.assertIn("here is what it does:", low)
        self.assertIn("hand back the value of 'balance' as the answer", low)
        self.assertIn("it hands nothing back", low)
        # The words a method must never be described with.
        for banned in ("an action called", "a behavior called",
                       "set of instructions called 'getbalance'"):
            self.assertNotIn(banned, low)

    def test_constructor_and_new(self):
        out = decode(
            """
            public class Book {
                public Book(String title) {
                    this.title = title;
                }
                public static void main(String[] args) {
                    Book b = new Book("Matilda");
                }
            }
            """
        )
        low = out.lower()
        self.assertIn("whenever a new book is created", low)
        self.assertIn("it is given 'title'", low)
        self.assertIn("store the value of 'title' inside this object", low)
        self.assertIn("'book' blueprint", low)
        self.assertIn('the text "matilda"', low)

    def test_arraylist_and_hashmap(self):
        out = decode(
            "ArrayList<String> names = new ArrayList<>();\n"
            'names.add("Ada");\n'
            "HashMap<String, Integer> ages = new HashMap<>();\n"
            'ages.put("Ada", 36);\n'
        )
        low = out.lower()
        self.assertIn("create an empty list called 'names'", low)
        self.assertIn('add the text "ada" to the end of the list', low)
        self.assertIn("create an empty lookup table called 'ages'", low)
        self.assertIn('make the text "ada" point to 36', low)

    def test_try_catch(self):
        out = decode(
            """
            try {
                risky();
            } catch (Exception e) {
                System.out.println("oops");
            }
            """
        )
        low = out.lower()
        self.assertIn("try the following steps", low)
        self.assertIn("in case something goes wrong", low)
        self.assertIn("if anything went wrong above", low)
        self.assertIn("'e'", out)

    def test_fields_visibility_and_static(self):
        out = decode(
            """
            public class Account {
                private double balance = 0;
                public String owner;
                private static int totalAccounts = 0;
            }
            """
        )
        low = out.lower()
        self.assertIn("only this blueprint can see it", low)
        self.assertIn("anything in the program can see it", low)
        self.assertIn("one shared copy", low)
        self.assertIn("'balance'", out)

    def test_interface(self):
        out = decode(
            """
            public interface Shape {
                double area();
            }
            """
        )
        low = out.lower()
        self.assertIn("contract called 'shape'", low)
        self.assertIn("promises to provide", low)
        self.assertIn("ability called 'area'", low)
        self.assertIn("hands back a number with decimals", low)

    def test_comments_become_notes(self):
        out = decode(
            "// add up the prices\n"
            "total = total + price; // running total\n"
        )
        low = out.lower()
        self.assertIn('note from the programmer: "add up the prices"', low)
        self.assertIn('note from the programmer: "running total"', low)
        self.assertIn("increase 'total' by", low)

    def test_garbage_input_does_not_crash(self):
        weird = "]]]}{ @@@ ??? ;;; \x00\x01 no sense at all ((( '''\nint int int"
        out = decode(weird)
        self.assertIsInstance(out, str)
        self.assertTrue(out.strip())
        # Something graceful should appear rather than an exception.
        out2 = decode("wibble wobble(((")
        self.assertIn("`", out2)

    def test_nesting_produces_deeper_indentation(self):
        out = decode(
            """
            public class Gate {
                public void check(int age) {
                    if (age >= 18) {
                        System.out.println("welcome");
                    }
                }
            }
            """
        )
        lines = out.splitlines()
        blueprint = next(l for l in lines if "blueprint" in l.lower())
        ability = next(l for l in lines if "ability called 'check'" in l.lower())
        cond = next(l for l in lines if "at least 18" in l.lower())
        display = next(l for l in lines if "welcome" in l.lower())

        def indent(s):
            return len(s) - len(s.lstrip())

        self.assertLess(indent(blueprint), indent(ability))
        self.assertLess(indent(ability), indent(cond))
        self.assertLess(indent(cond), indent(display))

    def test_record_declaration(self):
        out = decode("public record Point(int x, int y) {}\n")
        low = out.lower()
        self.assertIn("simple blueprint called 'point'", low)
        self.assertIn("each one keeps track of 'x' (a whole number)", low)
        self.assertIn("'y' (a whole number)", low)
        self.assertNotIn("bundles together", low)
        self.assertNotIn("set of instructions called 'point'", low)

    def test_switch_arrow_cases(self):
        out = decode(
            """
            switch (day) {
                case MONDAY -> System.out.println("Start");
                case SATURDAY, SUNDAY -> System.out.println("Weekend");
                default -> System.out.println("Midweek");
            }
            """
        )
        low = out.lower()
        self.assertIn("if it is 'monday': display", low)
        self.assertIn("'saturday' or 'sunday'", low)
        self.assertIn("if none of the cases above matched: display", low)
        # Must not be misread as a lambda.
        self.assertNotIn("kept for later", low)

    def test_switch_expression_assignment_and_yield(self):
        out = decode(
            """
            String label = switch (day) {
                case 1 -> "Mon";
                case 2 -> {
                    yield "Tue";
                }
                default -> "Other";
            };
            """
        )
        low = out.lower()
        self.assertIn("store its answer in 'label'", low)
        self.assertIn('the answer is the text "mon"', low)
        self.assertIn('the answer for this case is the text "tue"', low)

    def test_classic_switch_indents_case_bodies(self):
        out = decode(
            """
            switch (n) {
                case 1:
                    System.out.println("one");
                    break;
                default:
                    System.out.println("other");
            }
            """
        )
        lines = out.splitlines()
        label = next(l for l in lines if "If it is 1" in l)
        body = next(l for l in lines if "one" in l and "screen" in l)

        def indent(s):
            return len(s) - len(s.lstrip())

        self.assertLess(indent(label), indent(body))

    def test_stacked_case_labels_on_one_line(self):
        out = decode(
            'switch (n) {\n'
            '    case 2: case 3:\n'
            '        System.out.println("mid");\n'
            '        break;\n'
            '}\n'
        )
        self.assertIn("If it is 2 or 3:", out)

    def test_try_with_resources(self):
        out = decode(
            """
            try (Scanner sc = new Scanner(System.in)) {
                sc.nextLine();
            }
            """
        )
        low = out.lower()
        self.assertIn("keyboard", low)
        self.assertIn("'sc'", out)
        self.assertIn("closed automatically", low)
        self.assertIn("in case something goes wrong", low)

    def test_chained_calls_keep_every_step(self):
        out = decode('sb.append("a").append("b");\n')
        low = out.lower()
        self.assertIn('the text "a"', low)
        self.assertIn('the text "b"', low)
        self.assertIn("end of the text being built in 'sb'", low)

        out2 = decode(
            "List<String> caps = names.stream()"
            ".map(n -> n.toUpperCase()).collect(Collectors.toList());\n"
        )
        self.assertIn("one after another", out2.lower())
        self.assertIn("map(", out2)
        self.assertIn("collect(", out2)

    def test_string_format(self):
        out = decode('String msg = String.format("Hi %s", name);\n')
        low = out.lower()
        # The values are placed into the message, so no `%s` reaches the reader.
        self.assertIn("a message made by joining together", low)
        self.assertIn('the text "hi "', low)
        self.assertIn("the value of 'name'", low)
        self.assertNotIn("%s", out)

    def test_stringbuilder(self):
        out = decode(
            "StringBuilder sb = new StringBuilder();\n"
            "String out = sb.toString();\n"
        )
        low = out.lower()
        self.assertIn("build up some text bit by bit", low)
        self.assertNotIn("a piece of text", low)
        self.assertIn("the value of 'sb', turned into text", low)

    def test_generic_method_and_throws(self):
        out = decode(
            """
            public class Util {
                public <T> T first(List<T> items) throws BadListException {
                    return items.get(0);
                }
            }
            """
        )
        low = out.lower()
        self.assertIn("ability called 'first'", low)
        self.assertIn("reports the problem instead of finishing", low)

    def test_one_line_method_body(self):
        out = decode(
            """
            public class Box {
                public int getSize() { return size; }
            }
            """
        )
        low = out.lower()
        self.assertIn("ability called 'getsize'", low)
        self.assertIn("hand back the value of 'size' as the answer", low)

    def test_enum_constants_with_values(self):
        out = decode(
            """
            public enum Planet {
                MERCURY(3.3), VENUS(4.8);
                private final double mass;
                Planet(double mass) { this.mass = mass; }
            }
            """
        )
        low = out.lower()
        self.assertIn("'mercury' (set up with 3.3)", low)
        self.assertIn("'venus' (set up with 4.8)", low)
        self.assertIn("whenever a new planet is created", low)
        # The field belongs to each choice, not "nothing in it yet" locals.
        self.assertIn("keeps a number with decimals called 'mass'", low)

    def test_instanceof(self):
        out = decode(
            'if (o instanceof Dog d) {\n'
            '    d.bark();\n'
            '}\n'
        )
        low = out.lower()
        self.assertIn("'o' was made from the 'dog' blueprint", low)
        self.assertIn("calling it 'd' from here on", low)

    def test_boolean_expression_return_and_value(self):
        out = decode("return count > 0 && name != null;\n")
        low = out.lower()
        self.assertIn("hand back true if 'count' is more than 0", low)
        self.assertIn("'name' is not nothing, and false otherwise", low)
        out2 = decode("boolean ok = a >= b;\n")
        self.assertIn("true if 'a' is at least 'b', otherwise false", out2.lower())

    def test_super_call(self):
        out = decode(
            """
            public class Dog extends Animal {
                public Dog(String name) {
                    super(name);
                }
            }
            """
        )
        low = out.lower()
        self.assertIn("setup steps of the blueprint this one builds on", low)
        self.assertNotIn("own setup steps", low)

    def test_array_initializer(self):
        out = decode("int[] nums = {1, 2, 3};\n")
        self.assertIn("a list holding 1, 2 and 3", out.lower())

    def test_foreach_with_lambda(self):
        out = decode("names.forEach(n -> System.out.println(n));\n")
        low = out.lower()
        self.assertIn("go through 'names' one item at a time", low)
        self.assertIn("call each one 'n' and do the following:", low)
        self.assertIn("display the value of 'n' on the screen", low)

    def test_autodetection_picks_java(self):
        snippet = textwrap.dedent(
            """
            import java.util.ArrayList;

            public class Greeter {
                private String name;

                public static void main(String[] args) {
                    int count = 3;
                    System.out.println("Hello " + count);
                }
            }
            """
        )
        self.assertEqual(detect_language(snippet), "java")
        # And the filename extension alone should also settle it.
        self.assertEqual(detect_language("", filename="Greeter.java"), "java")


class TestJavaRegressions(unittest.TestCase):
    def test_class_name_plurals_are_real_words(self):
        self.assertIn("for making grades.", decode("public class Grades {\n}"))
        self.assertNotIn("gradeses", decode("public class Grades {\n}"))
        self.assertIn("for making ages.", decode("public class Ages {\n}"))
        self.assertIn("for making 'Sw's.", decode("public class Sw {\n}"))
        self.assertIn("for making libraries.", decode("public class Library {\n}"))
        self.assertIn("for making buses.", decode("public class Bus {\n}"))

    def test_break_and_while_true_avoid_loop_jargon(self):
        out = decode(
            """
            public class Waiter {
                public static void main(String[] args) {
                    while (true) {
                        break;
                    }
                }
            }
            """
        )
        self.assertIn("Keep repeating the following forever", out)
        self.assertIn(
            "Stop repeating right here and move on to whatever comes after "
            "this repeating block.",
            out,
        )
        self.assertNotIn("this loop", out)
        self.assertNotIn("'true' is true", out)

    def test_deeply_nested_calls_finish_fast(self):
        code = "f(" * 8000 + "1" + ")" * 8000
        start = time.perf_counter()
        out = translate(code, language="java")
        self.assertLess(time.perf_counter() - start, 4.0)
        self.assertTrue(out.strip())

    def test_self_assignment_with_mixed_signs_is_not_regrouped(self):
        # `total - discount + shipping` is NOT "decrease total by
        # (discount plus shipping)" — that flips the sign of shipping.
        out = decode("total = total - discount + shipping;\n")
        self.assertNotIn("Decrease 'total' by", out)
        self.assertIn(
            "Change 'total' to the value of 'total' minus the value of "
            "'discount' plus the value of 'shipping'.",
            out,
        )
        self.assertNotIn("Decrease 'count' by 1 plus 2", decode("count = count - 1 + 2;\n"))

    def test_self_assignment_shortcut_still_used_when_it_is_safe(self):
        self.assertIn("Decrease 'count' by 1.", decode("count = count - 1;\n"))
        self.assertIn("Increase 'count' by 1.", decode("count = count + 1;\n"))
        # A leading + can never be regrouped wrongly, so keep the nice wording.
        self.assertIn("Increase 'total' by 'a' plus 'b'.", decode("total = total + a + b;\n"))
        # Multiplication binds tighter than the minus, so this is safe too.
        self.assertIn("Decrease 'total' by 'a' times 2.", decode("total = total - a * 2;\n"))

    def test_scientific_notation_is_not_split_on_its_exponent_sign(self):
        out = decode("double f = 1.5e-3 * mass;\n")
        self.assertIn("set it to 1.5e-3 times 'mass'", out)
        self.assertNotIn("the '5e' of '1'", out)
        self.assertNotIn("minus 3", out)
        out2 = decode("return 6.67e-11 * mass / (radius * radius);\n")
        self.assertNotIn("the '67e' of '6'", out2)
        self.assertIn("6.67e-11", out2)
        # A real subtraction next to a scientific literal still splits.
        self.assertIn(
            "set it to 1e-3 plus 'y'", decode("double x = 1e-3 + y;\n")
        )
        # `x5e` is an ordinary name, so the minus after it is a real operator.
        self.assertIn("'x5e' minus 3", decode("int z = x5e - 3;\n"))

    def test_scientific_notation_line_finishes_fast(self):
        code = "double d = " + " * ".join(["1.5e-3"] * 20000) + ";"
        start = time.perf_counter()
        out = translate(code, language="java")
        self.assertLess(time.perf_counter() - start, 4.0)
        self.assertTrue(out.strip())

    def test_list_add_with_a_position_says_insert_not_append(self):
        out = decode('names.add(0, "Ada");\n')
        self.assertIn(
            'Insert the text "Ada" into the list \'names\' at position 0',
            out,
        )
        self.assertIn("pushing the later items along", out)
        self.assertNotIn("to the end of the list", out)
        # The single-value form is untouched.
        self.assertIn(
            'Add the text "Ada" to the end of the list \'names\'.',
            decode('names.add("Ada");\n'),
        )

    def test_abstract_methods_in_a_class_are_described_not_quoted(self):
        out = decode(
            """
            abstract class Shape {
                public abstract double area();
                protected abstract void draw(int x, String c);
            }
            """
        )
        self.assertNotIn("Run this instruction", out)
        self.assertIn(
            "An ability called 'area', which hands back a number with decimals.",
            out,
        )
        self.assertIn(
            "An ability called 'draw', given 'x' (a whole number) and "
            "'c' (some text), which gives nothing back.",
            out,
        )
        self.assertIn("Every blueprint built on this one must supply it.", out)

    def test_generic_class_keeps_its_extends_and_implements(self):
        out = decode("class Node<T> extends Base<T> implements Comparable<Node<T>> {\n}\n")
        self.assertIn("building on the 'Base' blueprint", out)
        self.assertIn("every ability listed in the 'Comparable' contract", out)
        out2 = decode("class Stack<T> implements Iterable<T> {\n}\n")
        self.assertIn("every ability listed in the 'Iterable' contract", out2)

    def test_stacked_case_labels_on_separate_lines_merge(self):
        out = decode(
            """
            switch (d) {
            case 1:
            case 2:
            System.out.println("early");
            break;
            default:
            System.out.println("late");
            }
            """
        )
        self.assertIn("If it is 1 or 2:", out)
        self.assertNotIn("If it is 1:", out)
        self.assertNotIn("If it is 2:", out)
        self.assertIn("If none of the cases above matched:", out)
        # The shared body belongs to the merged heading, and the default
        # branch still gets its own body.
        self.assertIn('Display the text "early" on the screen.', out)
        self.assertIn('Display the text "late" on the screen.', out)

    def test_trailing_bare_case_label_is_not_lost(self):
        out = decode("switch (d) {\ncase 7:\n}\n")
        self.assertIn("If it is 7:", out)

    def test_one_line_while_and_do_while_are_translated(self):
        # A loop is the one thing a reader most needs explained; where the
        # author put the newline must not decide whether they get it.
        out = decode(
            """
            while (n < 5) { n++; }
            do { n--; } while (n > 0);
            """
        )
        self.assertNotIn("Run this instruction", out)
        self.assertIn(
            "As long as 'n' is less than 5, keep repeating the following: "
            "increase 'n' by 1.",
            out,
        )
        self.assertIn(
            "Do the following at least once, and then keep repeating it as "
            "long as 'n' is more than 0: decrease 'n' by 1.",
            out,
        )

    def test_one_line_forever_loops_do_not_say_true_is_true(self):
        self.assertIn(
            "Keep repeating the following forever",
            decode("while (true) { go(); }\n"),
        )
        out = decode("do { go(); } while (true);\n")
        self.assertIn("Keep repeating the following forever", out)
        self.assertNotIn("'true' is true", out)
        # The closing line of a multi-line do/while, too.
        out2 = decode("do {\ngo();\n} while (true);\n")
        self.assertIn("Repeat all of the steps above forever", out2)
        self.assertNotIn("'true' is true", out2)

    def test_while_on_its_own_line_after_a_do_block_ends_the_loop(self):
        # `while (n > 0);` under a closing brace finishes the do-loop; it must
        # not read as a new loop that swallows the line after it.
        out = decode(
            """
            do {
                x();
            }
            while (n > 0);
            y();
            """
        )
        self.assertIn("Repeat all of the steps above as long as 'n' is more than 0.", out)
        self.assertNotIn("As long as 'n' is more than 0", out)
        # `y()` is a step after the loop, at the same level as the loop itself.
        self.assertIn("1. Do the following at least once", out)
        self.assertIn("3. Run the set of instructions called 'y'.", out)

    def test_brace_less_while_body_is_indented_under_the_loop(self):
        out = decode("while (n < 5)\n    n++;\n")
        self.assertIn("As long as 'n' is less than 5", out)
        self.assertIn("Increase 'n' by 1.", out)

    def test_a_call_used_as_a_yes_no_test_is_described(self):
        out = decode("if (done.get(i)) {\ncount++;\n}\n")
        self.assertNotIn("`done.get(i)`", out)
        self.assertIn("If the entry for the value of 'i' in 'done' is true", out)
        # The negated form keeps the call visible instead of hiding it.
        out2 = decode("if (!account.withdraw(1000)) {\nstop();\n}\n")
        self.assertNotIn("`account.withdraw(1000)`", out2)
        self.assertIn("'withdraw' ability of 'account'", out2)
        self.assertIn("is not true", out2)
        # Something we cannot describe still falls back to quoting the code.
        self.assertIn("`a[0] & mask` is true", decode("if (a[0] & mask) {\ng();\n}\n"))

    def test_printf_places_its_values_into_the_message(self):
        out = decode('System.out.printf("Final balance: %.2f%n", balance);\n')
        self.assertNotIn("%", out)
        self.assertIn('the text "Final balance: "', out)
        self.assertIn(
            "the value of 'balance' (shown with 2 digits after the decimal point)",
            out,
        )
        out2 = decode('System.out.printf("%d. %s%n", i + 1, mark);\n')
        self.assertNotIn("%", out2)
        self.assertIn("'i' plus 1", out2)
        self.assertIn("the value of 'mark'", out2)
        # A lone %n is a line break, not something that gets printed.
        self.assertIn(
            'Display the text "Hi" on the screen.',
            decode('System.out.printf("Hi%n");\n'),
        )

    def test_printf_keeps_the_old_wording_when_a_slot_is_unclear(self):
        # Being vague is fine; guessing at %x would not be.
        out = decode('System.out.printf("%x", v);\n')
        self.assertIn("% slots", out)
        # A format held in a variable cannot be filled in either.
        self.assertIn("% slots", decode("System.out.printf(fmt, v);\n"))

    def test_catch_says_which_kind_of_problem_it_handles(self):
        out = decode(
            """
            try {
                celsius = Double.parseDouble(line);
            } catch (NumberFormatException e) {
                warn();
            }
            """
        )
        self.assertIn("If the text could not be read as a number", out)
        self.assertNotIn("If anything went wrong above", out)
        self.assertIn("the problem is called 'e'", out)
        # A catch-all really does mean anything.
        self.assertIn(
            "If anything went wrong above",
            decode("try {\ng();\n} catch (Exception e) {\nh();\n}\n"),
        )
        # An unknown kind keeps its name rather than being over-promised.
        self.assertIn(
            "something went wrong of the kind called 'FooException'",
            decode("try {\ng();\n} catch (FooException e) {\nh();\n}\n"),
        )
        # Multi-catch lists both kinds.
        multi = decode("try {\ng();\n} catch (IOException | ParseException e) {\nh();\n}\n")
        self.assertIn("reading or writing failed", multi)
        self.assertIn("the text could not be understood", multi)

    def test_mixed_multiply_and_divide_is_spelled_out(self):
        out = decode("double f(double c) {\nreturn c * 9 / 5 + 32;\n}\n")
        self.assertNotIn("`", out)
        self.assertIn("(('c' times 9) divided by 5) plus 32", out)
        out2 = decode("double g(double f) {\nreturn (f - 32) * 5 / 9;\n}\n")
        self.assertNotIn("`", out2)
        self.assertIn("(('f' minus 32) times 5) divided by 9", out2)
        self.assertIn(
            "set it to ('balance' times 'rate') divided by 100.0",
            decode("double interest = balance * rate / 100.0;\n"),
        )

    def test_brackets_that_only_group_are_kept_in_the_prose(self):
        self.assertIn(
            "set it to 'x' times ('b' minus 'c')",
            decode("int a = x * (b - c);\n"),
        )
        self.assertIn(
            "set it to ('p' plus 'q') times 2",
            decode("int d = (p + q) * 2;\n"),
        )

    def test_library_type_names_read_as_plain_english(self):
        out = decode(
            """
            public class A {
                public Optional<User> find(long id) { return repo.get(id); }
                public Map.Entry<String,Integer> pair() { return e; }
                void go(InputStream in, Duration d) {}
            }
            """
        )
        self.assertNotIn("a 'Optional' object", out)
        self.assertNotIn("a 'InputStream' object", out)
        self.assertIn("either a 'User' object or nothing at all", out)
        self.assertIn("one label-and-value pair", out)
        self.assertIn("'in' (a source of incoming data)", out)
        self.assertIn("'d' (a length of time)", out)
        # An unknown class still gets the right article.
        self.assertIn("an 'Order' object", decode("void go(Order o) {}\n"))
        self.assertIn("a 'User' object", decode("void go(User u) {}\n"))

    def test_break_says_which_thing_it_leaves(self):
        # A break out of a loop and a break out of a set of cases are two
        # different acts, and the reader is told which one happened.
        out = decode(
            """
            for (String s : names) {
                switch (s) {
                    case "a":
                        break;
                }
                if (done) {
                    break;
                }
            }
            """
        )
        self.assertIn("Stop here and leave this set of cases.", out)
        self.assertIn(
            "Stop repeating right here and move on to whatever comes after "
            "this repeating block.",
            out,
        )
        # The other way round: a loop inside a case.
        out2 = decode(
            """
            switch (n) {
                case 1:
                    while (go) {
                        break;
                    }
                    break;
            }
            """
        )
        self.assertIn(
            "Stop repeating right here and move on to whatever comes after "
            "this repeating block.",
            out2,
        )
        self.assertIn("Stop here and leave this set of cases.", out2)
        # A one-line block is judged the same way (the step reads on from the
        # loop sentence, so it starts lower case).
        self.assertIn(
            "stop repeating right here and move on to whatever comes after "
            "this repeating block.",
            decode("while (true) { break; }\n"),
        )

    def test_continue_wording_is_the_shared_one(self):
        out = decode("for (String s : names) {\n    continue;\n}\n")
        self.assertIn("Skip the rest of this round and start the next round.", out)

    def test_a_blueprint_with_values_promises_to_list_them(self):
        with_fields = decode(
            """
            public class Cart {
                private double total = 0;
                public void go() {}
            }
            """
        )
        self.assertIn(
            "Define a blueprint called 'Cart' for making carts. Each one "
            "keeps track of:",
            with_fields,
        )
        self.assertNotIn("It works like this:", with_fields)
        # Nothing to keep track of, so nothing is promised.
        without = decode(
            """
            public class Runner {
                public void go() {}
            }
            """
        )
        self.assertIn(
            "Define a blueprint called 'Runner' for making runners. It works "
            "like this:",
            without,
        )
        self.assertNotIn("keeps track of:", without)

    def test_a_method_is_owned_by_the_things_the_blueprint_makes(self):
        out = decode(
            """
            public class Cart {
                public String label(int n) { return name; }
            }
            """
        )
        self.assertIn("Give every cart an ability called 'label'.", out)
        self.assertIn("To use it, you give it 'n' (a whole number).", out)
        self.assertIn("When it finishes, it hands back some text.", out)
        self.assertIn("Here is what it does:", out)
        # A contract coins no noun for the things following it, so a body-less
        # promise keeps the plain wording.
        self.assertIn(
            "ability called 'area'",
            decode("public interface Shape {\n    double area();\n}\n"),
        )
        # Outside any blueprint, it is a standalone set of instructions.
        loose = decode("static int twice(int n) {\n    return n * 2;\n}\n")
        self.assertIn("Define a set of instructions called 'twice'.", loose)
        self.assertIn("To use it, you give it 'n' (a whole number).", loose)

    def test_a_type_with_a_clause_of_its_own_puts_the_name_first(self):
        # "a lookup table where names point to ages called 'x'" would read as
        # if the ages were the thing being named.
        out = decode("Map<String,Integer> ages = load();\n")
        self.assertIn("Create 'ages', which holds a lookup table where", out)
        self.assertIn(", and set it to", out)
        # A plain type keeps the short wording.
        self.assertIn(
            "Create a whole number called 'n' and set it to 3.",
            decode("int n = 3;\n"),
        )


if __name__ == "__main__":
    unittest.main()

"""Tests for the Java plain-English translator (stdlib unittest only)."""

import textwrap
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
        self.assertIn("go through the list 'titles' one item at a time", low)
        self.assertIn("calling each one 'title'", low)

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
        self.assertIn("ability called 'getbalance'", low)
        self.assertIn("it needs to be given 'owner'", low)
        self.assertIn("hands back a number with decimals", low)
        self.assertIn("hand back the value of 'balance' as the answer", low)
        self.assertIn("gives nothing back", low)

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


if __name__ == "__main__":
    unittest.main()

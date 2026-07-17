"""Tests for the Ruby -> plain English translator (stdlib unittest only)."""

import unittest

import code_decoder  # noqa: F401  (import registers every language)
from code_decoder.core import detect_language, translate


def rb(code):
    return translate(code, language="ruby")


class TestRubyOutput(unittest.TestCase):
    def test_puts_message(self):
        out = rb('puts "Hello, world!"')
        self.assertIn('display the message "hello, world!" on the screen', out.lower())

    def test_print_and_p(self):
        out = rb('print "Loading"\np total')
        low = out.lower()
        self.assertIn("without moving to a new line", low)
        self.assertIn("'total'", low)

    def test_string_interpolation(self):
        out = rb('puts "Nice to meet you, #{name}!"')
        low = out.lower()
        self.assertIn("filling the blank in with the value of 'name'", low)
        self.assertNotIn("#{", low)

    def test_gets_chomp_asks_the_person(self):
        out = rb("name = gets.chomp")
        low = out.lower()
        self.assertIn("ask the person at the keyboard to type something", low)
        self.assertIn("'name'", low)

    def test_gets_chomp_to_i_mentions_whole_number(self):
        out = rb("age = gets.chomp.to_i")
        self.assertIn("whole number", out.lower())

    def test_method_definition_with_default_argument(self):
        out = rb('def greet(name, greeting = "Hello")\n  puts greeting\nend\n')
        low = out.lower()
        self.assertIn("a set of instructions called 'greet'", low)
        self.assertIn("'name'", low)
        self.assertIn('if it is not given, it is the text "hello"', low)

    def test_if_elsif_else(self):
        code = (
            "if age >= 18\n"
            '  puts "adult"\n'
            "elsif age > 12\n"
            '  puts "teen"\n'
            "else\n"
            '  puts "kid"\n'
            "end\n"
        )
        out = rb(code)
        low = out.lower()
        self.assertIn("if 'age' is at least 18, then:", low)
        self.assertIn("otherwise, if 'age' is greater than 12", low)
        self.assertIn("otherwise:", low)

    def test_unless_is_explained_as_if_not(self):
        out = rb('unless hungry\n  puts "All good"\nend\n')
        self.assertIn("not", out.lower())
        self.assertIn("'hungry'", out.lower())

    def test_one_line_modifier(self):
        out = rb('puts "Sold out" if stock == 0')
        low = out.lower()
        self.assertIn('display the message "sold out"', low)
        self.assertIn("but only if 'stock' is equal to 0", low)

    def test_while_loop(self):
        out = rb('while count < 5\n  count += 1\nend\n')
        low = out.lower()
        self.assertIn("keep repeating the following as long as 'count' is less than 5", low)
        self.assertIn("increase 'count' by 1", low)

    def test_until_loop(self):
        out = rb("until done\n  step\nend\n")
        self.assertIn("keep repeating the following until", out.lower())

    def test_times_loop(self):
        out = rb('3.times do\n  puts "Hi"\nend\n')
        self.assertIn("repeat the following 3 times", out.lower())

    def test_each_with_do_block(self):
        out = rb("fruits.each do |fruit|\n  puts fruit\nend\n")
        low = out.lower()
        self.assertIn("go through 'fruits' one item at a time", low)
        self.assertIn("'fruit'", low)

    def test_each_with_inline_brace_block(self):
        out = rb('fruits.each { |f| puts f }')
        low = out.lower()
        self.assertIn("go through 'fruits' one item at a time", low)
        self.assertIn("display 'f' on the screen", low)

    def test_map_with_inline_block(self):
        out = rb("caps = names.map { |n| n.upcase }")
        low = out.lower()
        self.assertIn("new list", low)
        self.assertIn("all capital letters", low)

    def test_array_literal(self):
        out = rb('fruits = ["apple", "banana"]')
        low = out.lower()
        self.assertIn("create a list called 'fruits'", low)
        self.assertIn('the text "apple"', low)

    def test_hash_literal(self):
        out = rb('stock = { "apple" => 3, "banana" => 5 }')
        low = out.lower()
        self.assertIn("lookup table called 'stock'", low)
        self.assertIn('"apple" is matched with 3', low)

    def test_symbol_is_a_fixed_label(self):
        out = rb("status = :active")
        self.assertIn("the fixed label 'active'", out.lower())

    def test_class_with_initialize_and_attr_accessor(self):
        code = (
            "class Dog\n"
            "  attr_accessor :name, :age\n"
            "  def initialize(name)\n"
            "    @name = name\n"
            "  end\n"
            "end\n"
        )
        out = rb(code)
        low = out.lower()
        self.assertIn("a blueprint called 'dog' for making dogs", low)
        self.assertIn("every dog keeps track of its own 'name' and 'age'", low)
        self.assertIn("created", low)  # initialize explained as creation setup
        self.assertIn("store the input 'name' as this object's own 'name'", low)

    def test_instance_variable_assignment(self):
        out = rb("class Cat\n  def initialize\n    @lives = 9\n  end\nend\n")
        self.assertIn("this object's own 'lives' to 9", out.lower())

    def test_string_methods(self):
        out = rb("puts name.upcase\nputs word.length\n")
        low = out.lower()
        self.assertIn("all capital letters", low)
        self.assertIn("the length of 'word'", low)

    def test_range_loop(self):
        out = rb("(1..5).each do |i|\n  puts i\nend\n")
        self.assertIn("count from 1 to 5", out.lower())

    def test_nil_check(self):
        out = rb('if x.nil?\n  puts "missing"\nend\n')
        self.assertIn("'x' has no value at all", out.lower())

    def test_case_when(self):
        code = (
            "case grade\n"
            'when "A"\n'
            '  puts "Great"\n'
            "else\n"
            '  puts "Hmm"\n'
            "end\n"
        )
        out = rb(code)
        low = out.lower()
        self.assertIn("look at 'grade' and pick the first case that matches", low)
        self.assertIn('if it is the text "a":', low)
        self.assertIn("if it is none of those:", low)

    def test_return_statement(self):
        out = rb("def total_price\n  return total\nend\n")
        self.assertIn("hand back the value of 'total'".replace("the value of ", ""),
                      out.lower())
        self.assertIn("as the answer", out.lower())

    def test_comments_become_notes(self):
        out = rb("# add up the bill\ntotal = 0\n")
        self.assertIn('note from the programmer: "add up the bill"', out.lower())

    def test_no_banned_jargon_in_ordinary_program(self):
        code = (
            "def add(a, b)\n"
            "  return a + b\n"
            "end\n"
            "nums = [1, 2, 3]\n"
            "nums.each do |n|\n"
            "  puts n if n.odd?\n"
            "end\n"
        )
        low = rb(code).lower()
        for word in ("instantiate", "iterate", "boolean", "increment",
                     "invoke", "parameter", "concatenate", "null"):
            self.assertNotIn(word, low)

    def test_garbage_input_does_not_crash(self):
        garbage = "@@@ ??? {{{\nwhatever = = =\nend end end\n)()(\n\x00\xff  ~~~ |||\n"
        out = rb(garbage)  # must not raise
        self.assertIsInstance(out, str)
        self.assertTrue(out.strip())
        # totally empty / whitespace input must not raise either
        self.assertIn("does nothing", rb("   \n\n  "))

    def test_nesting_produces_deeper_indentation(self):
        code = (
            "def check(n)\n"
            "  if n > 3\n"
            '    puts "big"\n'
            "  end\n"
            "end\n"
        )
        out = rb(code)
        lines = out.splitlines()
        def indent_of(needle):
            for line in lines:
                if needle in line:
                    return len(line) - len(line.lstrip())
            raise AssertionError(f"no line contains {needle!r}:\n{out}")
        top = indent_of("set of instructions called 'check'")
        middle = indent_of("If 'n' is greater than 3")
        inner = indent_of('"big"')
        self.assertLess(top, middle)
        self.assertLess(middle, inner)

    def test_alias_rb_works(self):
        out = translate('puts "hi"', language="rb")
        self.assertIn("display the message", out.lower())

    def test_autodetection_picks_ruby(self):
        code = (
            "def greet(name)\n"
            '  puts "Hello, #{name}!"\n'
            "end\n"
            "\n"
            "5.times do |i|\n"
            "  puts i\n"
            "end\n"
        )
        self.assertEqual(detect_language(code), "ruby")

    def test_autodetection_by_filename(self):
        self.assertEqual(detect_language("x = 1", filename="script.rb"), "ruby")


if __name__ == "__main__":
    unittest.main()

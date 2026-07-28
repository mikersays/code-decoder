"""Tests for the Ruby -> plain English translator (stdlib unittest only)."""

import time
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
        self.assertIn("define a set of instructions called 'greet'.", low)
        self.assertIn(
            "to use it, you give it 'name' and 'greeting' "
            '(if it is not given, it is the text "hello").',
            low,
        )
        self.assertIn("here is what it does:", low)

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
        self.assertIn(
            "go through 'fruits' one item at a time; call each one 'fruit' "
            "and do the following:",
            low,
        )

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
        self.assertIn(
            "a blueprint called 'dog' for making dogs. each one keeps track of:", low
        )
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

    # ---- regression tests for coverage fixes ---------------------------

    def test_upto_do_block(self):
        out = rb("1.upto(5) do |i|\n  puts i\nend\n")
        low = out.lower()
        self.assertIn("count from 1 up to 5", low)
        self.assertIn("'i'", low)

    def test_downto_inline_block(self):
        out = rb("10.downto(1) { |i| puts i }")
        self.assertIn("count down from 10 to 1", out.lower())

    def test_inline_map_statement(self):
        out = rb("names.map { |n| n.upcase }")
        low = out.lower()
        self.assertIn("build a new list", low)
        self.assertNotIn("run this instruction", low)

    def test_safe_navigation_statement(self):
        out = rb("user&.save")
        low = out.lower()
        self.assertIn("if 'user' actually has a value", low)
        self.assertIn("'save'", low)
        self.assertIn("skip this", low)

    def test_safe_navigation_expression(self):
        out = rb("name = user&.name")
        low = out.lower()
        self.assertIn("'name' instructions", low)
        self.assertIn("or nothing at all if 'user' has no value", low)

    def test_method_call_without_parens_on_receiver(self):
        out = rb("s.push 4")
        self.assertIn("add 4 to the end of 's'", out.lower())

    def test_hash_symbol_key_assignment_not_doubled(self):
        out = rb("h = {}\nh[:age] = 31\n")
        low = out.lower()
        self.assertIn("the entry labeled 'age' in 'h'", low)
        self.assertNotIn("the entry labeled the fixed label", low)

    def test_index_position_assignment(self):
        out = rb("nums = [1]\nnums[0] = 5\n")
        self.assertIn("the item at position 0 (counting from 0) in 'nums'", out.lower())

    def test_yield_with_and_without_values(self):
        out = rb("def run\n  yield\n  yield 1, 2\nend\n")
        low = out.lower()
        self.assertIn("extra steps that were handed to these instructions", low)
        self.assertIn("handing them 1 and 2", low)
        self.assertNotIn("called 'yield'", low)

    def test_super_is_the_original_version(self):
        out = rb("class Dog < Animal\n  def speak\n    super\n  end\nend\n")
        low = out.lower()
        self.assertIn("original version of these instructions", low)
        self.assertNotIn("hand back is 'super'", low)

    def test_exit_stops_the_program(self):
        self.assertIn("stop the program right here", rb("exit").lower())

    def test_include_mixin_gives_abilities(self):
        out = rb("class Dog\n  include Walkable\nend\n")
        low = out.lower()
        self.assertIn("give every dog all the abilities", low)
        self.assertIn("'walkable'", low)
        self.assertNotIn("called 'include'", low)

    def test_percent_w_word_list(self):
        out = rb("names = %w[amy bob]")
        low = out.lower()
        self.assertIn("a list of the words", low)
        self.assertIn('"amy"', low)

    def test_percent_i_symbol_list(self):
        out = rb("tags = %i[red green]")
        self.assertIn("a list of the fixed labels", out.lower())

    def test_one_line_if_then_end(self):
        out = rb('if x > 1 then puts "big" end\nputs "after"\n')
        low = out.lower()
        self.assertIn("if 'x' is greater than 1, then:", low)
        self.assertIn('display the message "big"', low)
        # the statement after the one-liner must be back at the top level
        self.assertIn('\n2. display the message "after"', low)

    def test_one_line_if_then_else_end(self):
        out = rb('if ok then puts "yes" else puts "no" end')
        low = out.lower()
        self.assertIn('"yes"', low)
        self.assertIn("otherwise:", low)
        self.assertIn('"no"', low)

    def test_spaceship_not_misread_as_at_most(self):
        out = rb("z = a <=> b")
        self.assertNotIn("is at most", out.lower())

    def test_regex_match_not_misread_as_division(self):
        out = rb("ok = str =~ /ab/")
        low = out.lower()
        self.assertIn("matches the pattern", low)
        self.assertNotIn("divided by", low)

    def test_puts_with_several_values(self):
        out = rb('puts "a", "b"')
        low = out.lower()
        self.assertIn('the text "a" and the text "b"', low)
        self.assertIn("each on its own line", low)

    def test_or_gives_a_fallback_value(self):
        out = rb('name = input || "guest"')
        low = out.lower()
        self.assertIn("if it has a value, and otherwise", low)
        self.assertIn('"guest"', low)

    def test_negation_as_a_value(self):
        out = rb("valid = !done")
        self.assertIn("not true", out.lower())

    def test_splat_multiple_assignment(self):
        out = rb("first, *rest = list")
        low = out.lower()
        self.assertIn("split 'list' into pieces", low)
        self.assertIn("'rest' (which collects everything left over)", low)

    def test_heredoc_lines_are_not_instructions(self):
        out = rb('text = <<~LETTER\n  Dear friend\nLETTER\nputs "next"\n')
        low = out.lower()
        self.assertIn("block of text written on the lines just below", low)
        self.assertNotIn("`dear friend`", low)
        self.assertIn('display the message "next"', low)

    def test_raise_with_error_kind(self):
        out = rb('raise ArgumentError, "bad"')
        low = out.lower()
        self.assertIn("an 'argumenterror' error", low)
        self.assertIn('the text "bad"', low)

    def test_inheritance_article_an(self):
        out = rb("class Owl < Animal\nend\n")
        self.assertIn("everything an animal can", out.lower())

    def test_find_inline_block(self):
        out = rb("found = arr.find { |x| x > 5 }")
        low = out.lower()
        self.assertIn("the first item of 'arr'", low)
        self.assertIn("'x' is greater than 5", low)

    def test_gsub_and_split(self):
        out = rb('clean = text.gsub("a", "b")\nwords = line.split(",")\n')
        low = out.lower()
        self.assertIn('every appearance of the text "a" replaced by the text "b"', low)
        self.assertIn("chopped into a list of pieces", low)

    def test_map_with_symbol_shorthand(self):
        out = rb("caps = names.map(&:upcase)")
        low = out.lower()
        self.assertIn("new list", low)
        self.assertIn("capital letters", low)

    def test_sum_with_block(self):
        out = rb("total = nums.sum { |n| n.price }")
        low = out.lower()
        self.assertIn("adding up", low)
        self.assertIn("'price'", low)

    def test_def_self_mentions_blueprint(self):
        out = rb('class Shop\n  def self.open\n    puts "hi"\n  end\nend\n')
        self.assertIn(
            "give the blueprint 'shop' itself an ability called 'open'", out.lower()
        )

    def test_when_then_one_liner_keeps_its_body(self):
        out = rb('case x\nwhen 1 then puts "one"\nwhen 2\n  puts "two"\nend\n')
        low = out.lower()
        self.assertIn("if it is 1:", low)
        self.assertIn('display the message "one"', low)
        self.assertIn('display the message "two"', low)
        self.assertNotIn("then puts", low)

    def test_underscored_number_reads_with_commas(self):
        out = rb("price = 100_000")
        self.assertIn("100,000", out)

    def test_predicate_call_in_condition(self):
        out = rb('puts "senior" if e.senior?')
        self.assertIn("'e' answers yes to 'senior?'", out.lower())

    def test_implicit_boolean_return(self):
        out = rb("def adult?\n  @age >= 18\nend\n")
        low = out.lower()
        self.assertIn("hand back is whether", low)
        self.assertIn("'age' is at least 18", low)


class TestRubySharedWording(unittest.TestCase):
    """Every language must word these ideas the same way, so a reader does not
    have to learn new vocabulary per file. Each test pins one of them."""

    def test_inputs_are_their_own_sentence(self):
        out = rb("def add(a, b)\n  a + b\nend\n")
        self.assertIn("Define a set of instructions called 'add'.", out)
        self.assertIn("To use it, you give it 'a' and 'b'.", out)
        self.assertIn("Here is what it does:", out)
        self.assertNotIn("which needs", out)

    def test_three_inputs_use_commas_then_and(self):
        out = rb("def mix(a, b, c)\n  a\nend\n")
        self.assertIn("To use it, you give it 'a', 'b' and 'c'.", out)

    def test_no_inputs_says_it_needs_nothing_to_start(self):
        out = rb('def ping\n  puts "hi"\nend\n')
        self.assertIn("It needs nothing to start.", out)

    def test_method_in_a_class_is_an_ability_of_that_thing(self):
        out = rb('class Cart\n  def label\n    "cart"\n  end\nend\n')
        self.assertIn("Give every cart an ability called 'label'.", out)
        self.assertIn("It needs nothing to start.", out)
        self.assertIn("Here is what it does:", out)
        for wrong in ("set of instructions called 'label'", "action", "behavior"):
            self.assertNotIn(wrong, out)

    def test_blueprint_with_details_promises_to_list_them(self):
        out = rb("class Point\n  attr_reader :x, :y\nend\n")
        self.assertIn(
            "Define a blueprint called 'Point' for making points. "
            "Each one keeps track of:",
            out,
        )
        self.assertNotIn("for making points:", out)

    def test_blueprint_without_details_works_like_this(self):
        out = rb("class Greeter\n  def hello\n    1\n  end\nend\n")
        self.assertIn(
            "Define a blueprint called 'Greeter' for making greeters. "
            "It works like this:",
            out,
        )

    def test_loop_over_a_collection_names_each_item(self):
        out = rb("items.each do |item|\n  puts item\nend\n")
        self.assertIn(
            "Go through 'items' one item at a time; call each one 'item' "
            "and do the following:",
            out,
        )
        self.assertNotIn("for each one (call it", out)

    def test_for_loop_uses_the_same_skeleton(self):
        out = rb("for song in songs\n  puts song\nend\n")
        self.assertIn(
            "Go through 'songs' one item at a time; call each one 'song' "
            "and do the following:",
            out,
        )

    def test_loop_with_a_position_number_keeps_the_skeleton(self):
        out = rb("items.each_with_index do |item, i|\n  puts item\nend\n")
        self.assertIn(
            "Go through 'items' one item at a time; call each one 'item' and its "
            "position number 'i' (counting from 0), and do the following:",
            out,
        )

    def test_value_written_back_into_itself_is_an_increase(self):
        out = rb("total = 0\ntotal = total + price\n")
        self.assertIn("Increase 'total' by 'price'.", out)
        self.assertNotIn("Change 'total' to", out)

    def test_value_written_back_into_itself_can_be_a_decrease(self):
        out = rb("stock = 10\nstock = stock - sold\n")
        self.assertIn("Decrease 'stock' by 'sold'.", out)

    def test_compound_and_longhand_growth_read_the_same(self):
        short = rb("total = 0\ntotal += price\n")
        long_ = rb("total = 0\ntotal = total + price\n")
        self.assertIn("Increase 'total' by 'price'.", short)
        self.assertEqual(short, long_)

    def test_value_scaled_into_itself_is_a_multiply(self):
        out = rb("total = 0\ntotal = total * 3\n")
        self.assertIn("Multiply 'total' by 3.", out)
        self.assertNotIn("Change 'total' to", out)
        self.assertNotIn("'total' times 3", out)

    def test_value_scaled_into_itself_can_be_a_divide(self):
        out = rb("total = 8\ntotal = total / 2\n")
        self.assertIn("Divide 'total' by 2.", out)
        self.assertNotIn("'total' divided by 2", out)

    def test_compound_and_longhand_scaling_read_the_same(self):
        short = rb("total = 0\ntotal *= 3\n")
        long_ = rb("total = 0\ntotal = total * 3\n")
        self.assertIn("Multiply 'total' by 3.", short)
        self.assertEqual(short, long_)
        short = rb("total = 0\ntotal /= 3\n")
        long_ = rb("total = 0\ntotal = total / 3\n")
        self.assertIn("Divide 'total' by 3.", short)
        self.assertEqual(short, long_)

    def test_multiply_and_divide_reach_object_values_and_entries(self):
        out = rb('@total = @total * 3\nrates["vat"] = rates["vat"] / 2\n')
        self.assertIn("Multiply this object's own 'total' by 3.", out)
        self.assertIn('Divide the entry labeled the text "vat" in \'rates\' by 2.', out)

    def test_a_longer_product_is_not_folded_into_multiply(self):
        # `total * 3 + 5` multiplies before it adds, and `total / a / b` divides
        # by both — neither is "by 3 plus 5" or "by 'a' divided by 'b'".
        out = rb("total = 0\ntotal = total * 3 + 5\n")
        self.assertNotIn("Multiply 'total'", out)
        out = rb("total = 0\ntotal = total / a / b\n")
        self.assertNotIn("Divide 'total'", out)
        self.assertIn("Change 'total' to 'total' divided by 'a' divided by 'b'.", out)

    def test_raising_to_a_power_is_not_read_as_a_multiply(self):
        out = rb("total = 2\ntotal = total ** 3\n")
        self.assertNotIn("Multiply 'total'", out)
        self.assertIn("raised to the power of 3", out)

    def test_scaling_something_else_keeps_the_ordinary_wording(self):
        out = rb("total = 0\ntotal = other * 3\n")
        self.assertNotIn("Multiply", out)
        self.assertIn("Change 'total' to 'other' times 3.", out)
        out = rb("total = 0\ntotal = 3 * total\n")
        self.assertNotIn("Multiply", out)
        self.assertIn("Change 'total' to 3 times 'total'.", out)

    def test_text_growth_is_added_onto_the_end(self):
        out = rb('label = "a"\nlabel = label + "b"\n')
        self.assertIn('Add the text "b" onto the end of \'label\'.', out)

    def test_break_moves_past_the_repeating_block(self):
        out = rb("items.each do |item|\n  break\nend\n")
        self.assertIn(
            "Stop repeating right here and move on to whatever comes after "
            "this repeating block.",
            out,
        )

    def test_next_skips_to_the_next_round(self):
        out = rb("items.each do |item|\n  next\nend\n")
        self.assertIn("Skip the rest of this round and start the next round.", out)

    def test_return_hands_the_value_back(self):
        out = rb("def answer\n  return 42\nend\n")
        self.assertIn("Hand back 42 as the answer.", out)

    def test_text_is_never_called_a_piece_of_text(self):
        out = rb('if x.is_a?(String)\n  puts "yes"\nend\n')
        self.assertIn("'x' is some text", out)
        self.assertNotIn("piece of text", out)


class TestRubyPerformanceRegressions(unittest.TestCase):
    """Huge single-line expressions must finish promptly, never 'hang'."""

    def test_huge_plus_chain_finishes_fast(self):
        code = "x = " + " + ".join(["y"] * 25000)  # ~100 KB on one line
        start = time.perf_counter()
        out = translate(code, language="ruby")
        self.assertLess(time.perf_counter() - start, 4.0)
        self.assertTrue(out.strip())

    def test_huge_method_chain_finishes_fast(self):
        code = "a" + ".b" * 10000
        start = time.perf_counter()
        out = translate(code, language="ruby")
        self.assertLess(time.perf_counter() - start, 4.0)
        self.assertTrue(out.strip())

    def test_deeply_nested_parens_finish_fast(self):
        code = "x = " + "(" * 5000 + "1" + ")" * 5000
        start = time.perf_counter()
        out = translate(code, language="ruby")
        self.assertLess(time.perf_counter() - start, 3.0)
        self.assertTrue(out.strip())

    def test_paren_stripping_still_reads_normally(self):
        out = rb("x = ((2 + 3)) * 4")
        self.assertIn("(2 plus 3 — worked out first) times 4", out)


class TestRubySuffixChains(unittest.TestCase):
    def test_suffix_after_join_applies_to_the_whole_text(self):
        out = rb('words = "a b c".split\nputs words.join("-").upcase')
        self.assertIn(
            'separated by the text "-", then converted to ALL CAPITAL letters',
            out,
        )

    def test_suffix_on_a_simple_name_stays_plain(self):
        out = rb("puts name.upcase")
        self.assertIn("'name' converted to ALL CAPITAL letters", out)


class TestRubyChainedInlineBlocks(unittest.TestCase):
    """`a.select { … }.map { … }` used to swallow the second block."""

    def test_select_then_map_describes_both_steps(self):
        out = rb("evens = nums.select { |n| n.even? }.map { |n| n * n }")
        self.assertIn("keeping only the items (each called 'n')", out)
        self.assertIn("'n' is an even number", out)
        self.assertIn("and then with each of those items", out)
        self.assertIn("replaced by 'n' times 'n'", out)
        self.assertNotIn("}.map", out)  # no mangled half-expression

    def test_map_then_select_describes_both_steps(self):
        out = rb("arr = arr.map { |x| x * 2 }.select { |x| x > 3 }")
        self.assertIn("replacing it with 'x' times 2", out)
        self.assertIn("and then keeping only the items (each called 'x')", out)
        self.assertIn("'x' is greater than 3", out)
        self.assertNotIn("}.select", out)

    def test_chained_block_statement_keeps_the_last_step(self):
        out = rb("nums.select { |n| n.even? }.each { |n| puts n }")
        self.assertIn("keeping only the items (each called 'n')", out)
        self.assertIn("Display 'n' on the screen", out)
        self.assertNotIn("}.each", out)

    def test_single_block_with_a_lookup_table_body_still_works(self):
        out = rb("rows = list.map { |x| {name: x} }")
        self.assertIn("taking each item of 'list'", out)
        self.assertIn("the label 'name' is matched with 'x'", out)


class TestRubyChainedCallsWithArguments(unittest.TestCase):
    """Builder chains must not invent an argument out of a mis-sliced line."""

    def test_two_calls_with_arguments_fall_back_honestly(self):
        out = rb('cart.add("apple").add("pear")')
        self.assertIn('Run this instruction: `cart.add("apple").add("pear")`.', out)
        self.assertNotIn('`"apple").add("pear"`', out)

    def test_nested_call_arguments_still_translate(self):
        out = rb("cart.add(foo(1))")
        self.assertIn("Tell 'cart' to carry out its 'add' instructions", out)
        self.assertIn("running 'foo'", out)

    def test_plain_call_with_a_chained_argument_is_not_invented(self):
        out = rb("foo(1).bar(2)")
        self.assertIn("Run this instruction: `foo(1).bar(2)`.", out)


class TestRubyValueBlocks(unittest.TestCase):
    """`x = if … end` must keep its nesting and name the value it produces."""

    def test_assignment_from_if_block_keeps_the_method_nesting(self):
        out = rb(
            'def pick(n)\n'
            '  label = if n > 5\n'
            '    "big"\n'
            '  else\n'
            '    "small"\n'
            '  end\n'
            '  puts label\n'
            'end\n'
        )
        self.assertIn("Work out a value and store it as 'label'", out)
        self.assertIn('Use the text "big" as the value for \'label\'', out)
        self.assertIn('Use the text "small" as the value for \'label\'', out)
        self.assertNotIn("`label =`", out)
        self.assertNotIn("hand back", out)
        # everything stays inside the method: no second top-level step
        self.assertNotIn("\n2. ", out)

    def test_assignment_from_case_block_stays_inside_the_loop(self):
        out = rb(
            'items.each do |x|\n'
            '  label = case x\n'
            '  when 1 then "one"\n'
            '  else "many"\n'
            '  end\n'
            '  puts label\n'
            'end\n'
            'puts "done"\n'
        )
        self.assertIn("Work out a value and store it as 'label'", out)
        self.assertIn("If it is none of those:", out)
        # 'puts label' belongs to the loop; only the final puts is step 2
        self.assertIn('2. Display the message "done" on the screen.', out)
        self.assertNotIn("2. Display 'label' on the screen.", out)

    def test_one_line_if_then_else_end_assignment_is_unchanged(self):
        out = rb('x = if a then 1 else 2 end')
        self.assertNotIn("Work out a value and store it", out)


class TestRubyOneLineElse(unittest.TestCase):
    def test_case_else_with_a_value_is_a_default_branch(self):
        out = rb('case grade\nwhen 1 then "a"\nelse "b"\nend\n')
        self.assertIn("If it is none of those:", out)
        self.assertIn('Run this instruction: `"b"`.', out)
        self.assertNotIn("instructions called 'else'", out)

    def test_multi_line_else_still_reads_the_same(self):
        out = rb('if a > 1\n  puts "x"\nelse\n  puts "y"\nend\n')
        self.assertIn("Otherwise:", out)
        self.assertIn('Display the message "y" on the screen', out)


class TestRubyMultiLineLiteralPerformance(unittest.TestCase):
    """Joining an open [ … ] across lines must stay roughly linear."""

    def test_long_multi_line_array_finishes_fast(self):
        code = "DATA = [\n" + "".join('  "i%d",\n' % i for i in range(4000)) + "]\n"
        start = time.perf_counter()
        out = translate(code, language="ruby")
        self.assertLess(time.perf_counter() - start, 3.0)
        self.assertIn("Create a list called 'DATA'", out)

    def test_unterminated_bracket_does_not_swallow_the_whole_file(self):
        code = "DATA = [\n" + "".join("puts %d\n" % i for i in range(6000))
        start = time.perf_counter()
        out = translate(code, language="ruby")
        self.assertLess(time.perf_counter() - start, 3.0)
        # the run-on buffer is cut loose, so later lines still read normally
        self.assertIn("Display 5999 on the screen", out)


class TestRubyReadabilityRegressions(unittest.TestCase):
    """Cases a non-programmer read as plain wrong or unreadable."""

    def test_one_line_error_class_does_not_swallow_the_rest_of_the_file(self):
        out = rb(
            "class MyError < StandardError; end\n"
            "\n"
            "x = 1\n"
            "puts x\n"
        )
        self.assertNotIn("Start a block of code", out)
        self.assertIn("one kind of problem that can go wrong: 'MyError'", out)
        self.assertIn("special kind of 'StandardError'", out)
        # the rest of the program stays at the top level, not nested inside it
        self.assertIn("2. Create a value called 'x'", out)
        self.assertIn("3. Display 'x' on the screen.", out)

    def test_one_line_plain_class_and_module_close_themselves(self):
        out = rb("class Point; end\nmodule Tiny; end\nputs 1\n")
        self.assertIn("3. Display 1 on the screen.", out)
        self.assertNotIn("Start a block of code", out)

    def test_one_line_if_with_semicolons_keeps_its_body_and_closes(self):
        out = rb('if x > 0; puts "hi"; end\nputs "after"\n')
        self.assertIn("If 'x' is greater than 0, then:", out)
        self.assertIn('Display the message "hi" on the screen.', out)
        self.assertIn('2. Display the message "after" on the screen.', out)

    def test_trailing_calculation_is_the_answer_handed_back(self):
        out = rb("def celsius_to_fahrenheit(celsius)\n  celsius * 9.0 / 5.0 + 32\nend\n")
        self.assertIn(
            "The answer these instructions hand back is 'celsius' times 9.0 "
            "divided by 5.0 plus 32.",
            out,
        )
        self.assertNotIn("Run this instruction", out)

    def test_case_branches_agree_about_handing_back_an_answer(self):
        out = rb(
            "def to_celsius(value, unit)\n"
            "  case unit\n"
            '  when "c"\n'
            "    value\n"
            '  when "f"\n'
            "    (value - 32) * 5.0 / 9.0\n"
            "  end\n"
            "end\n"
        )
        self.assertEqual(2, out.count("The answer these instructions hand back is"))
        self.assertNotIn("Run this instruction", out)

    def test_bare_calculation_outside_a_method_is_not_called_an_answer(self):
        out = rb("a * 2 + 1\n")
        self.assertNotIn("hand back", out)

    def test_method_level_rescue_stays_inside_the_method(self):
        out = rb(
            "def valid_number?(text)\n"
            "  Float(text)\n"
            "  true\n"
            "rescue ArgumentError, TypeError\n"
            "  false\n"
            "end\n"
            'puts "after"\n'
        )
        # the rescue is a step of the method, not a new top-level rule
        self.assertIn(
            "   c) If the part above runs into a problem of the kind "
            "'ArgumentError' or 'TypeError', do this instead:",
            out,
        )
        self.assertIn("hand back is false", out)
        # and the method still closes, so the next statement is step 2
        self.assertIn('2. Display the message "after" on the screen.', out)

    def test_begin_rescue_still_sits_beside_its_try_block(self):
        out = rb(
            "begin\n  risky\nrescue => e\n  puts e\nend\n" 'puts "after"\n'
        )
        self.assertIn("1. Try the following steps:", out)
        self.assertIn("2. If anything goes wrong in the part above, "
                      "remembering the problem as 'e', do this instead:", out)
        self.assertIn('3. Display the message "after" on the screen.', out)

    def test_each_over_a_list_of_pairs_is_not_a_lookup_table(self):
        out = rb(
            'pairs = [["a", 1], ["b", 2]]\n'
            "pairs.each do |name, num|\n  puts name\nend\n"
        )
        self.assertIn("each item is a pair", out)
        self.assertNotIn("matched value", out)

    def test_each_over_a_real_lookup_table_keeps_label_wording(self):
        out = rb('table = { "a" => 1 }\ntable.each do |name, num|\n  puts name\nend\n')
        self.assertIn("its matched value 'num'", out)

    def test_symbol_shorthand_works_beyond_map(self):
        out = rb(
            "def pending\n  @tasks.reject(&:done)\nend\n"
            "finished = @tasks.count(&:done)\n"
            "cheap = items.select(&:cheap?)\n"
            "best = items.max_by(&:score)\n"
        )
        self.assertNotIn("&:", out)
        self.assertIn("leaving out every one where its 'done' is true", out)
        self.assertIn("how many items of this object's own 'tasks' there are", out)
        self.assertIn("only the items of 'items' where it answers yes to 'cheap?'", out)
        self.assertIn("the item of 'items' with the largest 'score'", out)

    def test_symbol_shorthand_on_each_reads_as_an_action(self):
        out = rb("[alice, bob].each(&:statement)")
        self.assertNotIn("&:", out)
        self.assertIn("tell each one to carry out its 'statement' instructions", out)

    def test_private_is_a_section_marker_not_a_call(self):
        out = rb(
            "class Account\n"
            "  def pub\n    1\n  end\n"
            "\n"
            "  private\n"
            "\n"
            "  def record(kind)\n    @history << kind\n  end\n"
            "end\n"
        )
        self.assertNotIn("instructions called 'private'", out)
        self.assertIn("for internal use only", out)
        self.assertIn("nothing outside an account can ask for them", out)

    def test_private_with_names_and_private_def(self):
        out = rb("class B\n  private :pay\n  private def helper\n    2\n  end\nend\n")
        self.assertNotIn("instructions called 'private'", out)
        self.assertIn("Keep 'pay' for internal use only", out)
        self.assertIn("The next ability is for internal use only", out)
        # a def written inside a blueprint is one of its abilities, never
        # "a set of instructions"
        self.assertIn("Give every b an ability called 'helper'", out)
        self.assertNotIn("set of instructions called 'helper'", out)

    def test_private_prefixed_name_is_still_an_ordinary_value(self):
        out = rb("private_key = 1\nputs private_key\n")
        self.assertIn("Create a value called 'private_key'", out)
        self.assertNotIn("internal use only", out)

    def test_builtin_new_avoids_jargon(self):
        out = rb(
            "a = String.new\n"
            "b = Hash.new(0)\n"
            "c = Array.new(3, 0)\n"
            "e = Set.new\n"
        )
        low = out.lower()
        for banned in (" string", " array", " hash"):
            self.assertNotIn(banned, low)
        self.assertIn("Create a new empty text value and call it 'a'.", out)
        self.assertNotIn("piece of text", out)
        self.assertIn("any label that has not been set yet answers with 0", out)
        self.assertIn("a new list holding 3 copies of 0", out)
        self.assertIn("collection that ignores duplicates", out)

    def test_user_written_blueprints_still_read_as_before(self):
        out = rb('j = Account.new("Alice", 100)')
        self.assertIn(
            'Create a brand-new account, using the text "Alice" and 100, '
            "and call it 'j'.",
            out,
        )


if __name__ == "__main__":
    unittest.main()

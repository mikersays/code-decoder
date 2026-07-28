"""Tests for the PHP translator (stdlib unittest only)."""

import textwrap
import time
import unittest

import code_decoder  # noqa: F401  (imports register every language)
from code_decoder.core import detect_language, translate


def php(code: str) -> str:
    return translate(textwrap.dedent(code), language="php")


class TestPhpBasics(unittest.TestCase):
    def test_hello_world_and_open_tag_is_silent(self):
        out = php('<?php\necho "Hello, world";\n?>')
        low = out.lower()
        self.assertIn("php program", low)
        self.assertIn('display the message "hello, world" on the screen', low)
        self.assertNotIn("<?php", out)
        self.assertNotIn("run this instruction", low)

    def test_variable_creation_and_change(self):
        out = php('<?php\n$count = 10;\n$count = 20;')
        low = out.lower()
        self.assertIn("create a value called 'count' and set it to 10", low)
        self.assertIn("change 'count' to 20", low)

    def test_echo_with_interpolation(self):
        out = php('<?php\necho "Hi $name, welcome back!";')
        low = out.lower()
        self.assertIn('display the message "hi ___, welcome back!"', low)
        self.assertIn("filling the blank in with the value of 'name'", low)

    def test_echo_with_braced_interpolation(self):
        out = php('<?php\necho "Total: {$order} items";')
        low = out.lower()
        self.assertIn('"total: ___ items"', low)
        self.assertIn("the value of 'order'", low)

    def test_concatenation_and_dot_equals(self):
        out = php('<?php\n$msg = "Hello" . " there";\n$msg .= " friend";')
        low = out.lower()
        self.assertIn('"hello there"', low)
        # the literal's own leading space is part of what gets added on
        self.assertIn("add \" friend\" onto the end of the text in 'msg'", low)

    def test_function_with_default_parameter_value(self):
        out = php(
            """
            <?php
            function greet($name, $greeting = "Hello") {
                return "$greeting, $name!";
            }
            """
        )
        low = out.lower()
        self.assertIn("define a set of instructions called 'greet'", low)
        self.assertIn("to use it, you give it 'name' and 'greeting'", low)
        self.assertIn("'greeting' (if no value is given, it starts as \"hello\")", low)
        self.assertIn("hand back the text", low)

    def test_list_and_assoc_array_literals(self):
        out = php(
            """
            <?php
            $items = ["bread", "milk"];
            $ages = ["Ada" => 36, "Alan" => 41];
            $old = array(1, 2, 3);
            """
        )
        low = out.lower()
        self.assertIn("create a list called 'items' containing \"bread\" and \"milk\"", low)
        self.assertIn("create a lookup table called 'ages'", low)
        self.assertIn('"ada" is paired with 36', low)
        self.assertIn("create a list called 'old' containing 1, 2 and 3", low)

    def test_foreach_value_only(self):
        out = php(
            """
            <?php
            $items = ["a", "b"];
            foreach ($items as $item) {
                echo $item;
            }
            """
        )
        low = out.lower()
        self.assertIn("go through the list 'items' one item at a time", low)
        self.assertIn("call each one 'item' and do the following:", low)

    def test_foreach_key_value(self):
        out = php(
            """
            <?php
            foreach ($ages as $name => $age) {
                echo $name;
            }
            """
        )
        low = out.lower()
        self.assertIn("one entry at a time", low)
        self.assertIn("call each label 'name' and its paired value 'age'", low)

    def test_classic_for_loop(self):
        out = php('<?php\nfor ($i = 0; $i < 5; $i++) {\n    echo $i;\n}')
        low = out.lower()
        self.assertIn("repeat the following 5 times", low)
        self.assertIn("counting 'i' up from 0", low)

    def test_while_and_do_while(self):
        out = php(
            """
            <?php
            while ($lives > 0) {
                $lives--;
            }
            do {
                $tries++;
            } while ($tries < 3);
            """
        )
        low = out.lower()
        self.assertIn("keep repeating the following as long as 'lives' is more than 0", low)
        self.assertIn("decrease 'lives' by 1", low)
        self.assertIn("they always run at least once", low)
        self.assertIn(
            "keep repeating those steps as long as 'tries' is less than 3", low
        )

    def test_if_elseif_else(self):
        out = php(
            """
            <?php
            if ($age >= 18) {
                echo "adult";
            } elseif ($age >= 13) {
                echo "teen";
            } else {
                echo "child";
            }
            """
        )
        low = out.lower()
        self.assertIn("if 'age' is at least 18, then do the following", low)
        self.assertIn("otherwise, if 'age' is at least 13", low)
        self.assertIn("otherwise, do the following instead", low)
        self.assertNotIn("boolean", low)

    def test_switch_case_default_break(self):
        out = php(
            """
            <?php
            switch ($day) {
                case "sat":
                    echo "weekend";
                    break;
                default:
                    echo "weekday";
                    break;
            }
            """
        )
        low = out.lower()
        self.assertIn("look at the value of 'day' and pick whichever", low)
        self.assertIn('if it is "sat", then:', low)
        self.assertIn("if none of the cases above matched", low)
        # a break inside a switch leaves the choices, not a repeating block
        self.assertIn("stop here and leave this set of cases.", low)
        self.assertNotIn("stop repeating", low)

    def test_loose_versus_strict_equality(self):
        out = php(
            """
            <?php
            if ($a == $b) {
                echo "same-ish";
            }
            if ($a === $b) {
                echo "same";
            }
            """
        )
        low = out.lower()
        self.assertIn("'a' is equal to 'b'", low)
        self.assertIn("'a' is exactly equal to 'b'", low)

    def test_ternary_and_null_coalescing(self):
        out = php(
            """
            <?php
            $mood = $happy ? "smile" : "frown";
            $label = $nickname ?? "friend";
            """
        )
        low = out.lower()
        self.assertIn('"smile" if \'happy\' is true, and otherwise "frown"', low)
        self.assertIn("'nickname' if it has a value, and otherwise \"friend\"", low)

    def test_class_properties_constructor_and_this(self):
        out = php(
            """
            <?php
            class Recipe {
                public $name;
                private $minutes = 0;

                public function __construct($name) {
                    $this->name = $name;
                }

                public function summary() {
                    return $this->name;
                }
            }
            """
        )
        low = out.lower()
        self.assertIn(
            "define a blueprint called 'recipe' for making recipes. "
            "each one keeps track of:",
            low,
        )
        self.assertIn("every recipe keeps track of its own 'name'", low)
        self.assertIn("only the recipe's own instructions can touch it", low)
        self.assertIn("explain how each new recipe is set up the moment it is created", low)
        self.assertIn("store the input 'name' as this object's own 'name'", low)
        self.assertIn("give every recipe an ability called 'summary'", low)
        self.assertIn("hand back this object's own 'name'", low)

    def test_new_object_and_method_call(self):
        out = php(
            """
            <?php
            $soup = new Recipe("Soup", 25);
            $soup->stir();
            """
        )
        low = out.lower()
        self.assertIn("create a brand-new recipe", low)
        self.assertIn('using "soup" and 25', low)
        self.assertIn("call it 'soup'", low)
        self.assertIn("tell 'soup' to carry out its 'stir' instructions", low)

    def test_static_access_with_double_colon(self):
        out = php(
            """
            <?php
            echo Counter::$total;
            Counter::reset();
            $tax = Order::RATE;
            """
        )
        low = out.lower()
        self.assertIn("the shared value 'total' kept by 'counter'", low)
        self.assertIn("run the 'reset' instructions kept by 'counter'", low)
        self.assertIn("the fixed value 'rate' kept by 'order'", low)

    def test_require_and_include(self):
        out = php('<?php\nrequire "helpers.php";\ninclude_once("extra.php");')
        low = out.lower()
        self.assertIn('bring in the file "helpers.php"', low)
        self.assertIn('bring in the file "extra.php"', low)
        self.assertIn("only if it has not been brought in already", low)
        self.assertIn("if the file is missing, carry on anyway", low)

    def test_builtins_in_plain_words(self):
        out = php(
            """
            <?php
            $n = count($items);
            $len = strlen($word);
            $fixed = str_replace("a", "b", $word);
            $line = implode(", ", $items);
            $parts = explode(",", $csv);
            """
        )
        low = out.lower()
        self.assertIn("the number of items in 'items'", low)
        self.assertIn("how many characters 'word' holds", low)
        self.assertIn('\'word\' with every "a" swapped for "b"', low)
        self.assertIn("all the items of 'items' joined into one piece of text", low)
        self.assertIn("chopped into a list of pieces", low)

    def test_isset_and_empty_in_conditions(self):
        out = php(
            """
            <?php
            if (isset($name) && !empty($cart)) {
                echo "ok";
            }
            """
        )
        low = out.lower()
        self.assertIn("'name' has been given a value", low)
        self.assertIn("'cart' actually has something in it", low)

    def test_comments_become_programmer_notes(self):
        out = php(
            """
            <?php
            // pick the warmest day
            $temp = 31; # in Celsius
            /* a longer
               explanation */
            """
        )
        low = out.lower()
        self.assertIn('note from the programmer: "pick the warmest day"', low)
        self.assertIn('note from the programmer: "in celsius"', low)
        self.assertIn('note from the programmer: "a longer"', low)

    def test_heredoc_is_handled_gracefully(self):
        out = php(
            """
            <?php
            $note = <<<EOT
            Dear friend,
            see you soon.
            EOT;
            echo $note;
            """
        )
        low = out.lower()
        self.assertIn(
            "set it to the whole block of text written just below", low
        )
        self.assertIn("display the value of 'note'", low)
        self.assertNotIn("dear friend", low)


class TestPhpEdgesAndDetection(unittest.TestCase):
    def test_increment_decrement_and_compound_assignment(self):
        out = php(
            """
            <?php
            $i++;
            --$j;
            $total += 5;
            $score *= 2;
            """
        )
        low = out.lower()
        self.assertIn("increase 'i' by 1", low)
        self.assertIn("decrease 'j' by 1", low)
        self.assertIn("increase 'total' by 5", low)
        self.assertIn("multiply 'score' by 2", low)

    def test_array_entry_assignment_and_append(self):
        out = php(
            """
            <?php
            $ages["Ada"] = 36;
            $stack[] = "top";
            """
        )
        low = out.lower()
        self.assertIn('in \'ages\', store 36 under the label "ada"', low)
        self.assertIn('add "top" to the end of the list \'stack\'', low)

    def test_nesting_produces_deeper_indentation(self):
        out = php(
            """
            <?php
            for ($i = 0; $i < 3; $i++) {
                if ($i > 1) {
                    echo $i;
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

    def test_garbage_input_does_not_crash(self):
        garbage = "@@@ ??? }{{{ <?php <<<??? $$$$ -> => ;;; \x00 \"unclosed (([[ echo"
        out = translate(garbage, language="php")
        self.assertTrue(out.strip())
        out2 = translate("", language="php")
        self.assertIn("empty", out2.lower())

    def test_unrecognized_line_gets_graceful_fallback(self):
        out = php("<?php\ngoto weird_label;")
        self.assertIn("Run this instruction: `goto weird_label`", out)

    def test_autodetection_picks_php(self):
        snippet = textwrap.dedent(
            """
            <?php
            $greeting = "Hello";
            function shout($text) {
                return strtoupper($text) . "!";
            }
            foreach ($names as $name) {
                echo shout($greeting) . " $name\\n";
            }
            """
        )
        self.assertEqual(detect_language(snippet), "php")

    def test_extension_detection_and_no_alias_conflicts(self):
        self.assertEqual(detect_language("echo 1;", filename="recipes.php"), "php")
        out = translate("$x = 1;", language="PHP")
        self.assertIn("create a value called 'x'", out.lower())


class TestPhpRegressions(unittest.TestCase):
    def test_explode_on_a_space_names_the_space(self):
        out = php('<?php\n$words = explode(" ", "the quick brown fox");')
        self.assertIn("split apart wherever a space appears", out)
        self.assertNotIn('wherever ""', out)

    def test_implode_with_a_space_names_the_space(self):
        out = php('<?php\n$s = implode(" ", $parts);')
        self.assertIn("with a space between them", out)

    def test_concat_keeps_snug_punctuation(self):
        out = php(
            """
            <?php
            function greet($name = "friend") {
                return "Hello, " . $name . "!";
            }
            """
        )
        self.assertIn('"Hello, ___!"', out)
        self.assertNotIn("___ !", out)

    def test_grouping_parentheses_are_not_dropped(self):
        out = php(
            """
            <?php
            $g = 2 * ($x + 1);
            $avg = ($a + $b) * $c;
            $f = ($c - 32) / 1.8;
            """
        ).lower()
        self.assertIn("2 times the result of ('x' plus 1)", out)
        self.assertIn("the result of ('a' plus 'b') times 'c'", out)
        self.assertIn("the result of ('c' minus 32) divided by 1.8", out)
        # the old wording said something the code never works out
        self.assertNotIn("2 times 'x' plus 1", out)
        self.assertNotIn("'a' plus 'b' times 'c'", out)

    def test_plain_parentheses_do_not_gain_noise(self):
        out = php("<?php\n$p = ($x) * 2;\n$q = (foo()) + 1;").lower()
        self.assertIn("'x' times 2", out)
        self.assertIn("plus 1", out)
        self.assertNotIn("the result of ('x')", out)

    def test_one_line_loop_body_is_spelled_out(self):
        out = php(
            """
            <?php
            $i = 0;
            while ($i < 3) { echo $i; $i++; }
            foreach ($names as $n) { echo $n; }
            for ($j = 0; $j < 5; $j++) { echo $j; }
            """
        ).lower()
        self.assertIn(
            "keep repeating this as long as 'i' is less than 3, each time: "
            "display the value of 'i' on the screen; then increase 'i' by 1.",
            out,
        )
        self.assertIn(
            "call each one 'n': display the value of 'n' on the screen.",
            out,
        )
        self.assertIn(
            "repeat this 5 times, counting 'j' up from 0, each time: "
            "display the value of 'j' on the screen.",
            out,
        )

    def test_loop_body_without_braces_is_spelled_out(self):
        out = php("<?php\nwhile ($i < 3) echo $i;").lower()
        self.assertIn("each time: display the value of 'i' on the screen", out)

    def test_multi_line_loop_bodies_still_nest(self):
        out = php(
            """
            <?php
            foreach ($names as $n) {
                echo $n;
            }
            """
        ).lower()
        self.assertIn("call each one 'n' and do the following:", out)
        self.assertIn("display the value of 'n' on the screen", out)

    def test_one_line_else_and_elseif_branches_are_kept(self):
        out = php(
            """
            <?php
            if ($n > 3) {
                echo "big";
            } else { echo "small"; }
            """
        ).lower()
        self.assertIn("otherwise, do the following instead:", out)
        self.assertIn('display the message "small" on the screen', out)

        out = php(
            """
            <?php
            if ($n > 3) {
                echo "big";
            } elseif ($b) { echo "b"; $c = 1; }
            """
        ).lower()
        self.assertIn("otherwise, if 'b' is true, then do the following:", out)
        self.assertIn('display the message "b" on the screen', out)
        self.assertIn("create a value called 'c' and set it to 1", out)

    def test_one_line_catch_body_is_kept(self):
        out = php(
            """
            <?php
            try {
                risky();
            } catch (Exception $e) { echo "bad"; }
            """
        ).lower()
        self.assertIn("if anything went wrong in the part above", out)
        self.assertIn('display the message "bad" on the screen', out)

    def test_one_line_if_else_describes_both_branches(self):
        out = php('<?php\nif ($x) { echo 1; } else { echo 2; }').lower()
        self.assertIn("if 'x' is true, then: display 1 on the screen.", out)
        self.assertIn("otherwise: display 2 on the screen.", out)
        # the else body used to be swallowed into the "then" half
        self.assertNotIn("} else {", out)

    def test_one_line_if_with_several_steps_spells_them_out(self):
        out = php('<?php\nif ($x) { a(); b(); }').lower()
        self.assertIn("run the set of instructions called 'a'", out)
        self.assertIn("run the set of instructions called 'b'", out)

    def test_one_line_elseif_chain_is_quoted_rather_than_mangled(self):
        out = php('<?php\nif ($x) { echo 1; } elseif ($y) { echo 2; }')
        self.assertIn(
            "Run this instruction: `if ($x) { echo 1; } elseif ($y) { echo 2; }`", out
        )

    def test_unknown_closing_line_is_never_silently_dropped(self):
        out = php("<?php\n} weird stuff here;").lower()
        self.assertIn("run this instruction: `} weird stuff here;`", out)

    def test_choice_between_class_constants_is_not_cut_at_the_scope_marks(self):
        out = php(
            """
            <?php
            $label = $active ? Status::ACTIVE : Status::OFF;
            $c = $ok ? self::GOOD : self::BAD;
            """
        )
        self.assertIn("the fixed value 'ACTIVE' kept by 'Status'", out)
        self.assertIn("otherwise the fixed value 'OFF' kept by 'Status'", out)
        self.assertIn("the fixed value 'GOOD' kept by this blueprint", out)
        self.assertIn("otherwise the fixed value 'BAD' kept by this blueprint", out)
        self.assertNotIn(":ACTIVE", out)
        self.assertNotIn(":GOOD", out)

    def test_short_choice_form_still_works(self):
        out = php("<?php\n$z = $flag ?: self::FALLBACK;")
        self.assertIn("'flag' if it has a value, and otherwise", out)
        self.assertIn("the fixed value 'FALLBACK' kept by this blueprint", out)

    def test_grow_shrink_wording_only_when_the_sum_really_works_out_that_way(self):
        out = php(
            """
            <?php
            $x = 10;
            $x = $x - 1 + 5;
            $t = 1;
            $t = $t - $discount + $shipping;
            $z = 100;
            $z = $z / 2 * 3;
            """
        ).lower()
        # a mixed sum is quoted honestly instead of claiming a wrong amount
        self.assertIn("change 'x' to the result of `$x - 1 + 5`", out)
        self.assertNotIn("decrease 'x' by 1 plus 5", out)
        self.assertIn("change 't' to the result of `$t - $discount + $shipping`", out)
        self.assertNotIn("decrease 't' by 'discount' plus 'shipping'", out)
        self.assertIn("change 'z' to the result of `$z / 2 * 3`", out)
        self.assertNotIn("divide 'z' by 2 times 3", out)

    def test_plain_accumulator_wording_is_kept(self):
        out = php(
            """
            <?php
            $total = 0;
            $total = $total + $minutes;
            $total = $total + $price * $qty;
            $total = $total * 2;
            $note = "a";
            $note = $note . "b";
            """
        ).lower()
        self.assertIn("increase 'total' by the value of 'minutes'", out)
        self.assertIn("increase 'total' by 'price' times 'qty'", out)
        self.assertIn("multiply 'total' by 2", out)
        self.assertIn("add \"b\" onto the end of the text in 'note'", out)

    def test_deeply_nested_parentheses_stay_fast_and_quiet(self):
        code = "<?php\n$x = " + "(" * 10000 + "1" + ")" * 10000 + ";"
        start = time.time()
        out = translate(code, language="php")
        self.assertLess(time.time() - start, 1.0)
        self.assertIn("'x'", out)


class TestPhpReadabilityRound2(unittest.TestCase):
    def test_quoted_text_keeps_its_spaces_and_blank_ones_are_named(self):
        out = php(
            """
            <?php
            $a = rtrim($line, "\\n");
            $c = implode(", ", $parts);
            $sep = "\\t";
            $pad = "   ";
            """
        )
        self.assertIn('with ", " between them', out)
        self.assertIn("a line break", out)
        self.assertIn("a tab space", out)
        self.assertIn("3 spaces in a row", out)
        # a text that holds something must never be shown as empty quotes
        self.assertNotIn('and "".', out)
        self.assertNotIn('set it to "".', out)

    def test_two_level_table_entries_name_every_layer(self):
        out = php(
            """
            <?php
            $board[$r][$c] = "X";
            $scores["alice"]["wins"] = 3;
            echo $board[$r][$c];
            $this->tasks[$i]["done"] = true;
            """
        )
        # the old split on the first ']' invented labels like `$r][$c`
        self.assertNotIn("][", out)
        self.assertIn("the entry that 'c' picks out of", out)
        self.assertIn('the entry labeled "wins" in the entry labeled "alice"', out)
        self.assertIn('the entry labeled "done" in the entry that \'i\' picks out '
                      "of this object's own 'tasks'", out)
        self.assertNotIn("run this instruction", out.lower())

    def test_each_set_of_instructions_has_its_own_names(self):
        out = php(
            """
            <?php
            function one($path) {
                $lines = 5;
                return $lines;
            }
            $path = "top-level";
            $lines = 3;
            $lines = 4;
            """
        ).lower()
        # 'path' and 'lines' are brand new out here, whatever happened inside
        self.assertIn("create a value called 'path' and set it to \"top-level\"", out)
        self.assertIn("create a value called 'lines' and set it to 3", out)
        # a genuine second assignment still reads as a change
        self.assertIn("change 'lines' to 4", out)

    def test_brace_on_its_own_line_still_nests_the_body(self):
        out = php(
            """
            <?php
            class Foo
            {
                public function bar()
                {
                    return 1;
                }
            }
            """
        )
        self.assertNotIn("`{`", out)
        self.assertNotIn("run this instruction", out.lower())
        lines = [l for l in out.splitlines() if l.strip()]
        blueprint = next(l for l in lines if "blueprint called 'Foo'" in l)
        method = next(l for l in lines if "'bar'" in l)
        body = next(l for l in lines if "Hand back 1" in l)
        indent = lambda l: len(l) - len(l.lstrip())  # noqa: E731
        self.assertLess(indent(blueprint), indent(method))
        self.assertLess(indent(method), indent(body))

    def test_one_line_function_shows_its_body_and_keeps_its_inputs(self):
        out = php(
            """
            <?php
            function f($x) { return $x; }
            function g() {}
            $x = 1;
            """
        )
        # the heading promised steps, so the steps have to appear
        self.assertIn("Hand back the value of 'x' as the answer", out)
        self.assertIn("no steps inside", out)
        # 'x' inside f is f's own; the top-level 'x' is brand new
        self.assertIn("Create a value called 'x' and set it to 1", out)

    def test_substr_says_which_piece_it_cuts(self):
        out = php(
            """
            <?php
            $unit = substr($text, -1);
            $number = substr($text, 0, -1);
            $head = substr($text, 0, 3);
            $tail = substr($text, 3);
            $odd = substr($text, $i, $n);
            """
        )
        self.assertIn("the last character of 'text'", out)
        self.assertIn("all of 'text' except its last character", out)
        self.assertIn("the first 3 characters of 'text'", out)
        self.assertIn("all of 'text' after its first 3 characters", out)
        # an unrecognized shape keeps the cut positions instead of hiding them
        self.assertIn("a piece cut out of 'text' (the part marked by `$i, $n`)", out)

    def test_command_line_words_are_counted_from_the_first_one_typed(self):
        out = php(
            """
            <?php
            $me = $argv[0];
            $first = $argv[1];
            $second = $argv[2];
            """
        )
        self.assertIn("the name the program was started with", out)
        self.assertIn("the first word typed after the program's name", out)
        self.assertIn("the second word typed after the program's name", out)
        self.assertNotIn("the first item in the words typed after", out)

    def test_chained_calls_are_quoted_not_handed_invented_inputs(self):
        out = php(
            """
            <?php
            $n = $obj->first()->second();
            echo Slugger::instance()->format("Hi");
            $k = A::b();
            """
        )
        self.assertNotIn(")->", out.replace("`$obj->first()->second()`", "")
                         .replace('`Slugger::instance()->format("Hi")`', ""))
        self.assertIn("the result of `$obj->first()->second()`", out)
        self.assertIn('`Slugger::instance()->format("Hi")`', out)
        # a call that really does end where it looks like it ends still reads
        self.assertIn("the answer from running the 'b' instructions kept by 'A'", out)


class TestPhpSharedWording(unittest.TestCase):
    """The wording every language in the project shares for the same idea.

    These sentences are fixed across all ten languages, so a reader who has
    read one program can read the next one. PHP used to word most of them its
    own way; each check here stops that drifting back.
    """

    def test_function_says_inputs_then_answer_then_lead_in(self):
        out = php(
            """
            <?php
            function tally(int $count, string $label): int {
                return $count;
            }
            """
        )
        self.assertIn("Define a set of instructions called 'tally'.", out)
        self.assertIn(
            "To use it, you give it 'count' (a whole number) and "
            "'label' (some text).",
            out,
        )
        self.assertIn("When it finishes, it hands back a whole number.", out)
        self.assertIn("Here is what it does:", out)
        self.assertNotIn("it needs 2 inputs", out.lower())
        self.assertNotIn("a piece of text", out)

    def test_three_inputs_are_listed_with_commas_then_and(self):
        out = php("<?php\nfunction f($a, $b, $c) {\n    echo $a;\n}")
        self.assertIn("To use it, you give it 'a', 'b' and 'c'.", out)

    def test_taking_nothing_and_giving_nothing_back_are_both_said(self):
        out = php("<?php\nfunction ping(): void {\n    echo 1;\n}")
        self.assertIn("It needs nothing to start.", out)
        self.assertIn("It hands nothing back.", out)

    def test_a_method_is_an_ability_of_the_thing(self):
        out = php(
            """
            <?php
            class Cart {
                public $items;
                public function label(string $sep): string {
                    return $sep;
                }
            }
            """
        )
        self.assertIn("Give every cart an ability called 'label'.", out)
        self.assertIn("To use it, you give it 'sep' (some text).", out)
        self.assertIn("When it finishes, it hands back some text.", out)
        self.assertIn("Here is what it does:", out)
        # the words the project keeps away from methods
        self.assertNotIn("a set of instructions called 'label'", out)
        self.assertNotIn("action", out.lower())
        self.assertNotIn("behavior", out.lower())

    def test_blueprint_heading_promises_a_field_list_only_when_one_follows(self):
        with_fields = php(
            """
            <?php
            class Point {
                public $x;
            }
            """
        )
        self.assertIn(
            "Define a blueprint called 'Point' for making points. "
            "Each one keeps track of:",
            with_fields,
        )
        self.assertIn("Every point keeps track of its own 'x'", with_fields)

        without_fields = php(
            """
            <?php
            class Greeter {
                public function hi() {
                    echo "hi";
                }
            }
            """
        )
        self.assertIn(
            "Define a blueprint called 'Greeter' for making greeters. "
            "It works like this:",
            without_fields,
        )
        self.assertNotIn("keeps track of:", without_fields)

    def test_going_through_a_collection_uses_the_shared_skeleton(self):
        out = php(
            """
            <?php
            foreach ($items as $item) {
                echo $item;
            }
            foreach ($ages as $who => $age) {
                echo $who;
            }
            """
        )
        self.assertIn(
            "one item at a time; call each one 'item' and do the following:", out
        )
        # the labelled form keeps its extra facts inside the same skeleton
        self.assertIn(
            "one entry at a time; call each label 'who' and its paired value "
            "'age', and do the following:",
            out,
        )
        self.assertNotIn("for each one", out)

    def test_a_value_added_into_itself_grows_instead_of_being_restated(self):
        out = php(
            """
            <?php
            $total = $total + $price;
            $this->total = $this->total + $price;
            $this->note = $this->note . "!";
            """
        )
        self.assertIn("Increase 'total' by the value of 'price'.", out)
        self.assertIn("Increase this object's own 'total' by the value of 'price'.", out)
        self.assertIn("Add \"!\" onto the end of the text in this object's own 'note'.", out)
        # restating the code instead of explaining it
        self.assertNotIn("set it to 'total' plus", out)
        self.assertNotIn("to this object's own 'total' plus", out)

    def test_break_tells_a_loop_and_a_set_of_cases_apart(self):
        out = php(
            """
            <?php
            while ($going) {
                if ($done) {
                    break;
                }
                switch ($x) {
                    case 1:
                        break;
                }
            }
            """
        )
        self.assertIn(
            "Stop repeating right here and move on to whatever comes after "
            "this repeating block.",
            out,
        )
        self.assertIn("Stop here and leave this set of cases.", out)

    def test_continue_and_return_keep_the_shared_wording(self):
        out = php(
            """
            <?php
            foreach ($rows as $row) {
                if ($row) {
                    continue;
                }
                return 42;
            }
            """
        )
        self.assertIn("Skip the rest of this round and start the next round.", out)
        self.assertIn("Hand back 42 as the answer.", out)


class TestPhpOneLineBlocks(unittest.TestCase):
    """A block squeezed onto one line gets read the same as a spelled-out one.

    Small PHP holders are routinely written ``class C { ... }`` on a single
    line. That used to be quoted whole ("Run this instruction: ...") so
    nothing at all about the class was explained.
    """

    def test_one_line_class_with_a_method_is_fully_explained(self):
        out = php("<?php\nclass Counter { public function bump($a) { return $a + 1; } }")
        self.assertNotIn("Run this instruction", out)
        self.assertIn("Define a blueprint called 'Counter'", out)
        self.assertIn("Give every counter an ability called 'bump'", out)
        self.assertIn("To use it, you give it 'a'", out)
        self.assertIn("Hand back 'a' plus 1 as the answer.", out)

    def test_one_line_class_of_only_values_lists_them(self):
        out = php("<?php\nclass Point { public $x = 0; public $y = 0; }")
        self.assertNotIn("Run this instruction", out)
        self.assertIn("Each one keeps track of:", out)
        self.assertIn("Every point keeps track of its own 'x', starting as 0.", out)
        self.assertIn("Every point keeps track of its own 'y', starting as 0.", out)

    def test_one_line_class_steps_are_nested_under_their_headings(self):
        out = php(
            "<?php\n"
            "final class Money { private $cents = 0;"
            " public function add($n) { $this->cents += $n; } }"
        )
        lines = [l for l in out.splitlines() if l.strip()]
        indent = lambda l: len(l) - len(l.lstrip())  # noqa: E731
        blueprint = next(l for l in lines if "blueprint called 'Money'" in l)
        ability = next(l for l in lines if "ability called 'add'" in l)
        body = next(l for l in lines if "Increase" in l)
        self.assertLess(indent(blueprint), indent(ability))
        self.assertLess(indent(ability), indent(body))

    def test_one_line_interface_and_trait_are_read_too(self):
        out = php("<?php\ninterface Shape { public function area(): float; }")
        self.assertIn("Define a role called 'Shape'", out)
        self.assertIn("Be asked to 'area'", out)
        out = php('<?php\ntrait Greet { public function hi() { echo "hi"; } }')
        self.assertIn("reusable bundle of abilities called 'Greet'", out)
        self.assertIn('Display the message "hi" on the screen.', out)

    def test_one_line_function_holding_a_block_no_longer_loses_its_body(self):
        out = php('<?php\nfunction outer($x) { if ($x > 1) { echo "big"; } }')
        self.assertIn("Define a set of instructions called 'outer'", out)
        # the heading promised steps, so the steps have to appear
        self.assertIn("If 'x' is more than 1, then do the following:", out)
        self.assertIn('Display the message "big" on the screen.', out)

    def test_one_line_nested_ifs_nest_instead_of_stacking_conditions(self):
        out = php("<?php\nif ($a) { if ($b) { echo 1; } }")
        self.assertIn("If 'a' is true, then do the following:", out)
        self.assertIn("If 'b' is true, then do the following:", out)
        self.assertIn("Display 1 on the screen.", out)

    def test_one_line_try_with_a_block_inside_keeps_both_halves(self):
        out = php('<?php\ntry { if ($x) { a(); } } catch (Exception $e) { b(); }')
        self.assertIn("Try the following steps", out)
        self.assertIn("Run the set of instructions called 'a'.", out)
        self.assertIn("If anything went wrong in the part above", out)
        self.assertIn("Run the set of instructions called 'b'.", out)

    def test_a_note_after_a_one_line_class_is_read_before_it(self):
        out = php("<?php\nclass Tiny { public $n = 1; } // a small holder\n$z = 2;")
        lines = [l for l in out.splitlines() if l.strip()]
        note = next(i for i, l in enumerate(lines) if "a small holder" in l)
        head = next(i for i, l in enumerate(lines) if "blueprint called 'Tiny'" in l)
        field = next(i for i, l in enumerate(lines) if "its own 'n'" in l)
        self.assertLess(note, head)
        self.assertLess(head, field)

    def test_braces_inside_quoted_text_are_not_treated_as_blocks(self):
        out = php("""<?php\nclass Weird { public $s = "a } b { c"; }""")
        self.assertIn('starting as "a } b { c"', out)
        self.assertIn("Define a blueprint called 'Weird'", out)

    def test_a_one_line_loop_body_still_reads_as_one_sentence(self):
        # taking these apart would undo the friendlier folded wording
        out = php("<?php\nwhile ($i < 3) { echo $i; }").lower()
        self.assertIn("each time: display the value of 'i' on the screen.", out)
        out = php("<?php\nif ($x) { echo 1; } else { echo 2; }").lower()
        self.assertIn("if 'x' is true, then: display 1 on the screen.", out)
        self.assertIn("otherwise: display 2 on the screen.", out)

    def test_a_value_holding_a_choice_table_is_left_whole(self):
        # `match (...) { ... }` braces belong to an expression, not to a block
        out = php('<?php\n$r = match ($x) { 1 => "a", 2 => "b" };')
        self.assertIn('`match ($x) { 1 => "a", 2 => "b" }`', out)

    def test_a_list_of_named_choices_stays_quoted_whole(self):
        # nothing reads PHP's named-choice lists yet, so it must not be
        # chopped into pieces that each say nothing
        out = php("<?php\nenum Suit { case Hearts; case Spades; }")
        self.assertIn(
            "Run this instruction: `enum Suit { case Hearts; case Spades; }`", out
        )

    def test_hundreds_of_blocks_on_one_line_stay_fast(self):
        code = "<?php\nclass C {" + "{}" * 50_000 + "}"
        start = time.perf_counter()
        out = translate(code, language="php")
        self.assertLess(time.perf_counter() - start, 2.0)
        self.assertTrue(out.strip())


if __name__ == "__main__":
    unittest.main()

"""Tests for the PHP translator (stdlib unittest only)."""

import textwrap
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
        self.assertIn("add \"friend\" onto the end of the text in 'msg'", low)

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
        self.assertIn("it needs 2 inputs", low)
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
        self.assertIn("(call it 'item')", low)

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
        self.assertIn("call the label 'name' and its paired value 'age'", low)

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
        self.assertIn("this case is finished", low)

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
        self.assertIn("define a blueprint called 'recipe' for making recipes", low)
        self.assertIn("every recipe keeps track of its own 'name'", low)
        self.assertIn("only the recipe's own instructions can touch it", low)
        self.assertIn("explain how each new recipe is set up the moment it is created", low)
        self.assertIn("store the input 'name' as this object's own 'name'", low)
        self.assertIn("give every recipe a set of instructions called 'summary'", low)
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


if __name__ == "__main__":
    unittest.main()

"""Tests for the Python plain-English translator (stdlib unittest only)."""

import textwrap
import unittest

import code_decoder  # noqa: F401  (importing registers all languages)
from code_decoder.core import detect_language, translate


def decode(code: str) -> str:
    return translate(textwrap.dedent(code), language="python")


class TestPythonTranslator(unittest.TestCase):
    def test_imports(self):
        out = decode("import math\nfrom os.path import join")
        low = out.lower()
        self.assertIn("toolbox", low)
        self.assertIn("'math'", out)
        self.assertIn("'join'", out)
        self.assertIn("bring in", low)

    def test_assignment_and_augmented_assignment(self):
        out = decode("total = 10\ntotal += 1\ntotal -= 2")
        low = out.lower()
        self.assertIn("create a value called 'total'", low)
        self.assertIn("set it to 10", low)
        self.assertIn("increase 'total' by 1", low)
        self.assertIn("decrease 'total' by 2", low)

    def test_print_and_fstring(self):
        out = decode('name = "Ada"\nprint(f"Hello, {name}!")')
        low = out.lower()
        self.assertIn('display the message "hello, ___!"', low)
        self.assertIn("filling the blank in with 'name'", low)

    def test_input(self):
        out = decode('age = input("How old are you? ")')
        low = out.lower()
        self.assertIn("ask the person at the keyboard", low)
        self.assertIn("store their answer in a value called 'age'", low)

    def test_if_elif_else_and_comparisons(self):
        out = decode(
            """
            if age >= 18:
                print("adult")
            elif age == 13:
                print("teen")
            else:
                print("child")
            """
        )
        low = out.lower()
        self.assertIn("if 'age' is at least 18, then:", low)
        self.assertIn("otherwise, if 'age' is equal to 13, then:", low)
        self.assertIn("otherwise:", low)

    def test_for_range_loop(self):
        out = decode('for i in range(5):\n    print("hi")')
        low = out.lower()
        self.assertIn("repeat the following 5 times", low)
        self.assertIn("'i'", out)

    def test_while_loop_and_boolean_words(self):
        out = decode("while n > 0 and n != 7:\n    n -= 1")
        low = out.lower()
        self.assertIn("keep repeating", low)
        self.assertIn("'n' is greater than 0", low)
        self.assertIn(" and ", low)
        self.assertIn("'n' is not 7", low)

    def test_function_definition_defaults_and_return(self):
        out = decode(
            """
            def greet(name, times=2):
                return name
            """
        )
        low = out.lower()
        self.assertIn("define a set of instructions called 'greet'.", low)
        self.assertIn(
            "to use it, you give it 'name' and 'times' "
            "(normally 2 if none is given). here is what it does:",
            low,
        )
        self.assertIn("hand back 'name' as the answer", low)

    def test_a_function_with_no_inputs_says_so_the_shared_way(self):
        out = decode(
            """
            def ping():
                return 1
            """
        )
        low = out.lower()
        self.assertIn(
            "define a set of instructions called 'ping'. it needs nothing to "
            "start. here is what it does:",
            low,
        )

    def test_class_with_init_and_method(self):
        out = decode(
            """
            class Dog:
                def __init__(self, name):
                    self.name = name

                def bark(self):
                    print("Woof")
            """
        )
        low = out.lower()
        self.assertIn(
            "define a blueprint called 'dog' for making dogs. it works like this:",
            low,
        )
        self.assertIn("when a new dog is created", low)
        self.assertIn("'name'", out)
        self.assertIn("ability called 'bark'", low)

    def test_a_blueprint_that_lists_values_says_what_each_one_keeps(self):
        out = decode(
            """
            class Point:
                x: int
                y: int = 0
            """
        )
        low = out.lower()
        self.assertIn(
            "define a blueprint called 'point' for making points. "
            "each one keeps track of:",
            low,
        )

    def test_try_except_finally(self):
        out = decode(
            """
            try:
                x = 1
            except ValueError:
                pass
            finally:
                print("done")
            """
        )
        low = out.lower()
        self.assertIn("attempt the following steps", low)
        self.assertIn("problem", low)
        self.assertIn("'valueerror'", low)
        self.assertIn("finally, whether or not a problem happened", low)

    def test_with_statement(self):
        out = decode(
            """
            with open("notes.txt") as f:
                data = f.read()
            """
        )
        low = out.lower()
        self.assertIn('open the file named the text "notes.txt"', low)
        self.assertIn("call it 'f'", low)
        self.assertIn("tidy up automatically", low)

    def test_list_and_dict_literals(self):
        out = decode('nums = [1, 2, 3]\nages = {"Ada": 36}')
        low = out.lower()
        self.assertIn("a list containing 1, 2 and 3", low)
        self.assertIn("lookup table", low)
        self.assertIn('"ada" paired with 36', low)

    def test_list_comprehension(self):
        out = decode("evens = [n for n in nums if n % 2 == 0]")
        low = out.lower()
        self.assertIn("a list built by", low)
        self.assertIn("for each 'n' in 'nums'", low)
        self.assertIn("only when", low)
        self.assertIn("remainder of dividing", low)

    def test_lambda(self):
        out = decode("double = lambda x: x * 2")
        low = out.lower()
        self.assertIn("unnamed set of instructions", low)
        self.assertIn("takes 'x'", low)
        self.assertIn("gives back 'x' times 2", low)

    def test_comments_become_notes(self):
        out = decode("# add up the bill\ntotal = 0")
        self.assertIn('Note from the programmer: "add up the bill"', out)

    def test_no_banned_jargon_in_common_output(self):
        out = decode(
            """
            # a small program
            def add(a, b):
                return a + b

            items = [1, 2]
            for i in range(3):
                items.append(i)
            print(f"{len(items)} items")
            """
        )
        low = out.lower()
        for word in (
            "instantiate", "iterate", "boolean", "integer",
            "increment", "decrement", "invoke", "parameter",
            "concatenate", "null",
        ):
            self.assertNotIn(word, low, f"banned jargon {word!r} in output")

    def test_slices(self):
        out = decode(
            """
            s = items[1:3]
            t = items[:5]
            u = items[2:]
            v = items[::-1]
            last = items[-3:]
            butlast = items[:-1]
            """
        )
        low = out.lower()
        self.assertIn(
            "the part of 'items' from position 1 up to (but not including) position 3",
            low,
        )
        self.assertIn("the first 5 items of 'items'", low)
        self.assertIn("the part of 'items' from position 2 to the end", low)
        self.assertIn("'items' in reverse order", low)
        self.assertIn("the last 3 items of 'items'", low)
        self.assertIn("all of 'items' except the last item", low)

    def test_starred_unpacking(self):
        out = decode("first, *rest = nums")
        low = out.lower()
        self.assertIn("'first'", out)
        self.assertIn("'rest'", out)
        self.assertIn("gathers up everything left over", low)

    def test_decorator_is_mentioned(self):
        out = decode('@app.route("/")\ndef home():\n    return "hi"')
        low = out.lower()
        self.assertIn("wrapped by the helper called 'app.route'", low)

    def test_await_and_async_for(self):
        out = decode(
            """
            async def go():
                data = await get(url)
                async for chunk in reader:
                    await handle(chunk)
            """
        )
        low = out.lower()
        self.assertIn("waiting for it to finish first", low)
        self.assertIn("go through 'reader' one item at a time", low)
        self.assertIn("wait here for", low)
        self.assertNotIn("run this instruction", low)

    def test_yield_and_yield_from(self):
        out = decode("def gen():\n    yield 1\n    yield from other()")
        low = out.lower()
        self.assertIn("hand out 1 as the next result", low)
        self.assertIn("pause here until the next one is asked for", low)
        self.assertIn("hand out, one at a time, everything produced by", low)

    def test_exception_tuple_and_raise_from(self):
        out = decode(
            """
            try:
                pass
            except (ValueError, KeyError) as e:
                raise RuntimeError("bad") from e
            """
        )
        low = out.lower()
        self.assertIn(
            "a problem of one of the kinds called 'valueerror' or 'keyerror'", low
        )
        self.assertIn("noting that 'e' was the underlying cause", low)

    def test_enumerate_with_start(self):
        out = decode("for i, x in enumerate(items, 1):\n    pass")
        low = out.lower()
        self.assertIn("starting at 1", low)
        self.assertNotIn("starting at 0", low)

    def test_isinstance_reads_naturally(self):
        out = decode(
            "if isinstance(x, int):\n    pass\nif isinstance(y, (str, float)):\n    pass"
        )
        low = out.lower()
        self.assertIn("if 'x' is a whole number, then:", low)
        self.assertIn("'y' is some text or a number with decimals", low)
        self.assertNotIn("isinstance", low)

    def test_any_and_all(self):
        out = decode("ok = any(flags)\nevery = all(flags)")
        low = out.lower()
        self.assertIn("true if at least one of 'flags' is true", low)
        self.assertIn("true if every one of 'flags' is true", low)

    def test_import_star(self):
        out = decode("from os import *")
        low = out.lower()
        self.assertIn("bring in every tool it has", low)
        self.assertNotIn("'*'", out)

    def test_property_in_class(self):
        out = decode(
            """
            class Temp:
                @property
                def celsius(self):
                    return self.c
            """
        )
        low = out.lower()
        self.assertIn(
            "every temp has a value called 'celsius', worked out on the spot", low
        )

    def test_range_values_use_real_numbers(self):
        out = decode("squares = {n: n * n for n in range(5)}")
        self.assertIn("every whole number from 0 to 4", out.lower())

    def test_garbage_input_does_not_crash(self):
        for garbage in (
            "@@@ ~~~ ((( this is not python at all",
            "def broken(:\n    ????",
            "\x00\x01 binary junk \xff",
            "",
            "   \n\t\n",
        ):
            out = translate(garbage, language="python")
            self.assertIsInstance(out, str)
            self.assertTrue(out.strip())

    def test_nesting_produces_deeper_indentation(self):
        out = decode(
            """
            if x > 0:
                print("positive")
            """
        )
        lines = out.splitlines()
        header = next(l for l in lines if "If 'x'" in l)
        body = next(l for l in lines if "positive" in l)
        header_indent = len(header) - len(header.lstrip())
        body_indent = len(body) - len(body.lstrip())
        self.assertGreater(body_indent, header_indent)

    def test_percent_formatting_is_not_called_a_remainder(self):
        out = decode(
            """
            print("Hello %s" % name)
            print("Subtotal: %.2f" % base)
            print("Done %d of %d" % (i, n))
            """
        )
        low = out.lower()
        self.assertIn('the text "hello ___", with the blank filled in by \'name\'', low)
        self.assertIn("the text \"subtotal: ___\"", low)
        self.assertIn(
            'the text "done ___ of ___", with the blanks filled in by '
            "'i' and 'n' (in that order)",
            low,
        )
        self.assertNotIn("remainder", low)

    def test_numeric_remainder_still_says_remainder(self):
        out = decode("left = total % 3")
        self.assertIn("the remainder of dividing 'total' by 3", out.lower())

    def test_append_to_text_or_list_is_not_called_an_increase(self):
        out = decode(
            """
            message = ""
            names = []
            for word in words:
                message += word + " "
                names += [word]
            """
        )
        low = out.lower()
        self.assertIn(
            "add 'word' joined together with a single space onto the end of 'message'",
            low,
        )
        self.assertIn(
            "add the items of a list containing 'word' onto the end of 'names'", low
        )
        self.assertNotIn("increase", low)

    def test_numeric_augmented_addition_still_says_increase(self):
        out = decode("total = 0\ntotal += n")
        self.assertIn("increase 'total' by 'n'", out.lower())

    def test_grouping_of_arithmetic_is_kept(self):
        out = decode(
            """
            a = 2 + 3 * 4
            b = (2 + 3) * 4
            c = 10 - 2 - 3
            d = 10 - (2 - 3)
            average = (first + second) / 2
            e = -(2 ** 2)
            """
        )
        low = out.lower()
        self.assertIn("set it to the negative of (2 raised to the power of 2)", low)
        self.assertIn("set it to 2 plus (3 times 4)", low)
        self.assertIn("set it to (2 plus 3) times 4", low)
        self.assertIn("set it to 10 minus 2 minus 3", low)
        self.assertIn("set it to 10 minus (2 minus 3)", low)
        self.assertIn("set it to ('first' plus 'second') divided by 2", low)

    def test_grouping_of_and_or_is_kept(self):
        out = decode(
            """
            if (p or q) and r:
                pass
            if p or (q and r):
                pass
            """
        )
        low = out.lower()
        self.assertIn(
            "if ('p' is not empty or zero or 'q' is not empty or zero) "
            "and 'r' is not empty or zero, then:",
            low,
        )
        self.assertIn(
            "if 'p' is not empty or zero or ('q' is not empty or zero "
            "and 'r' is not empty or zero), then:",
            low,
        )

    def test_name_main_shortcut_only_for_the_exact_idiom(self):
        direct = decode('if __name__ == "__main__":\n    main()')
        self.assertIn("when this file is run directly", direct.lower())

        inverted = decode('if __name__ != "__main__":\n    print("imported")')
        low = inverted.lower()
        self.assertIn("'__name__' is not the text \"__main__\"", low)
        self.assertNotIn("run directly", low)

    def test_class_body_statements_are_never_dropped(self):
        out = decode(
            """
            class Board:
                WIDTH, HEIGHT = 8, 8
                EMPTY = "."
                counts = {}
                counts["a"] = 1
            """
        )
        low = out.lower()
        self.assertIn("'width'", low)
        self.assertIn("'height'", low)
        self.assertIn("shared value called 'empty'", low)
        self.assertIn('store 1 as the value stored under the label "a"', low)

    def test_fallback_does_not_call_multiline_text_a_comment(self):
        out = translate(
            'text = """\n# Sales Report\n"""\nfor r in rows\n    print(r)',
            language="python",
        )
        low = out.lower()
        self.assertIn("block of text spanning several lines", low)
        self.assertNotIn("note from the programmer", low)
        self.assertIn("`for r in rows`", low)

    def test_not_before_or_does_not_swallow_the_rest_of_the_test(self):
        loose = decode('if not a.strip() or b.startswith("#"):\n    pass')
        tight = decode('if not (a.strip() or b.startswith("#")):\n    pass')
        self.assertIn(
            "if ('a' with any extra spaces trimmed off the ends is empty or zero) "
            'or \'b\' starts with the text "#", then:',
            loose.lower(),
        )
        self.assertIn("it is not the case that (", tight.lower())
        # The two programs mean opposite things and must not read the same.
        self.assertNotEqual(loose, tight)

    def test_truthiness_test_on_an_expression_says_what_is_checked(self):
        out = decode(
            """
            if not self.tasks:
                pass
            if not title.strip():
                pass
            if not len(rows):
                pass
            n = sum(1 for t in tasks if t["done"])
            """
        )
        low = out.lower()
        self.assertIn("if its own 'tasks' is empty or zero, then:", low)
        self.assertIn(
            "if 'title' with any extra spaces trimmed off the ends is empty or zero",
            low,
        )
        self.assertIn("if how many items are in 'rows' is zero, then:", low)
        self.assertIn(
            'but only when the value stored under the label "done" in \'t\' '
            "is not empty or zero",
            low,
        )
        self.assertNotIn("it is not the case that", low)

    def test_each_set_of_instructions_creates_its_own_values(self):
        out = decode(
            """
            def one():
                total = 5
                return total

            def two():
                total = 9
                return total
            """
        )
        self.assertEqual(out.lower().count("create a value called 'total'"), 2)
        self.assertNotIn("change 'total'", out.lower())

    def test_both_arms_of_a_choice_word_a_new_value_the_same_way(self):
        out = decode(
            """
            if unit == "F":
                result = 1
            elif unit == "C":
                result = 2
            result = 3
            """
        )
        low = out.lower()
        self.assertEqual(low.count("create a value called 'result'"), 2)
        # After the choice, the value does exist, so this one is a change.
        self.assertIn("change 'result' so it is now 3", low)

    def test_a_value_named_after_the_shared_one_still_changes_it(self):
        out = decode(
            """
            count = 0

            def bump():
                global count
                count = count + 1
            """
        )
        self.assertIn("increase 'count' by 1", out.lower())

    def test_making_an_object_keeps_the_blueprint_wording(self):
        out = decode(
            """
            class Account:
                def __init__(self, owner):
                    self.owner = owner

            a = Account("Alice")
            Account("Bob")
            """
        )
        low = out.lower()
        self.assertIn('a new account, giving it the text "alice"', low)
        self.assertIn('make a new account, giving it the text "bob"', low)
        self.assertNotIn("instructions called 'account'", low)

    def test_self_is_never_shown_as_a_value_name(self):
        out = decode(
            """
            class Account:
                def deposit(self, amount):
                    self.balance += amount
                    self._record("deposit", amount)
                    total = self._total()
                    return self
            """
        )
        low = out.lower()
        self.assertIn("use its own '_record' ability, giving it", low)
        self.assertIn("the result of using its own '_total' ability", low)
        self.assertIn("hand back this object as the answer", low)
        self.assertNotIn("'self'", low)

    def test_sorted_loop_is_not_doubled_up(self):
        out = decode(
            """
            for x in sorted(names):
                pass
            for task in sorted(self.tasks, key=lambda t: t["priority"]):
                pass
            """
        )
        low = out.lower()
        # If the sorted() special case failed to fire, the general branch would
        # describe the sorted list first and read "go through the items of ...".
        self.assertNotIn("go through the items of 'names'", low)
        self.assertIn(
            "go through 'names', arranged in order, one item at a time", low
        )
        self.assertIn(
            "arranged in order by the value stored under the label \"priority\" "
            "in each one, one item at a time",
            low,
        )
        self.assertNotIn("unnamed set of instructions", low)

    def test_self_addition_reads_as_an_increase(self):
        out = decode(
            """
            total = 0
            total = total + price
            count = count - 1
            self.balance = self.balance + earned
            """
        )
        low = out.lower()
        self.assertIn("increase 'total' by 'price'", low)
        self.assertIn("decrease 'count' by 1", low)
        self.assertIn("increase its own 'balance' by 'earned'", low)
        self.assertNotIn("'total' plus 'price'", low)

    def test_self_multiplication_reads_as_a_multiply(self):
        out = decode(
            """
            total = 1
            total = total * 3
            total *= 3
            total = total / 2
            total /= 2
            self.rate = self.rate * 3
            rates["vat"] = rates["vat"] / 2
            """
        )
        self.assertEqual(out.count("Multiply 'total' by 3."), 2)
        self.assertEqual(out.count("Divide 'total' by 2."), 2)
        self.assertIn("Multiply its own 'rate' by 3.", out)
        self.assertIn(
            'Divide the value stored under the label "vat" in \'rates\' by 2.', out
        )
        self.assertNotIn("'total' times 3", out)

    def test_a_longer_product_is_not_folded_into_multiply(self):
        # `total * 3 + 5` multiplies before it adds, and `total / a / b` divides
        # by both — neither is "by 3 plus 5" or "by 'a' divided by 'b'".
        out = decode(
            """
            total = 1
            total = total * 3 + 5
            n = n / a / b
            p = other * 3
            q = 3 * q
            """
        )
        self.assertNotIn("Multiply", out)
        self.assertNotIn("Divide", out)
        self.assertIn("'n' divided by 'a' divided by 'b'", out)
        self.assertIn("'other' times 3", out)

    def test_break_and_continue_wording_matches_the_other_languages(self):
        out = decode(
            """
            for x in items:
                if x:
                    continue
                break
            """
        )
        low = out.lower()
        self.assertIn(
            "stop repeating right here and move on to whatever comes after "
            "this repeating block.",
            low,
        )
        self.assertIn("skip the rest of this round and start the next round.", low)

    def test_a_method_is_called_an_ability(self):
        out = decode(
            """
            class Cart:
                def label(self, tag):
                    return tag
            """
        )
        low = out.lower()
        self.assertIn(
            "give every cart an ability called 'label'. "
            "to use it, you give it 'tag'. here is what it does:",
            low,
        )
        for word in ("action", "behavior", "a set of instructions called 'label'"):
            self.assertNotIn(word, low)

    def test_a_method_with_no_inputs_says_so_the_shared_way(self):
        out = decode(
            """
            class Cart:
                def label(self):
                    return 1
            """
        )
        low = out.lower()
        self.assertIn(
            "give every cart an ability called 'label'. it needs nothing to "
            "start. here is what it does:",
            low,
        )

    def test_looping_over_a_collection_uses_the_shared_skeleton(self):
        out = decode(
            """
            for item in items:
                print(item)
            """
        )
        low = out.lower()
        self.assertIn(
            "go through 'items' one item at a time; call each one 'item' and "
            "do the following:",
            low,
        )

    def test_not_stored_as_a_value_does_not_stutter(self):
        out = decode(
            """
            x = not ready
            y = not self.items
            z = not len(rows)
            print(not done)
            """
        )
        low = out.lower()
        self.assertNotIn("set it to it is not the case that", low)
        self.assertNotIn("it is not the case that", low)
        self.assertIn("set it to whether 'ready' is empty or zero", low)
        self.assertIn("set it to whether its own 'items' is empty or zero", low)
        self.assertIn(
            "set it to whether how many items are in 'rows' is zero", low
        )
        self.assertIn("display whether 'done' is empty or zero on the screen", low)

    def test_not_handed_back_as_an_answer_reads_as_a_question(self):
        out = decode(
            """
            def is_free(seat):
                return not seat.taken
            """
        )
        low = out.lower()
        self.assertIn(
            "hand back the answer: whether the 'taken' belonging to 'seat' "
            "is empty or zero",
            low,
        )

    def test_not_of_a_comparison_stored_as_a_value_says_the_opposite(self):
        out = decode(
            """
            a = not (x == y)
            b = not (x != y)
            c = not (n <= 3)
            d = not (n >= 3)
            e = not (k in seen)
            f = not (v is None)
            """
        )
        low = out.lower()
        self.assertIn("set it to whether 'x' is not equal to 'y'", low)
        self.assertIn("set it to whether 'x' is equal to 'y'", low)
        self.assertIn("set it to whether 'n' is more than 3", low)
        self.assertIn("set it to whether 'n' is less than 3", low)
        self.assertIn("set it to whether 'k' is not one of the items in 'seen'", low)
        self.assertIn("set it to whether 'v' is not exactly nothing", low)

    def test_not_of_a_constant_stored_as_a_value_is_folded(self):
        out = decode("a = not True\nb = not 0")
        low = out.lower()
        self.assertIn("set it to false", low)
        self.assertIn("set it to true", low)

    def test_double_not_never_reads_as_a_double_negative(self):
        out = decode(
            """
            x = not not ready
            if not not ready:
                pass
            """
        )
        low = out.lower()
        self.assertNotIn("not the case that it is not the case", low)
        self.assertIn("set it to whether 'ready' is not empty or zero", low)
        self.assertIn("if 'ready' is not empty or zero, then:", low)

    def test_not_of_an_and_or_test_stored_as_a_value_stays_grouped(self):
        out = decode("flag = not (a or b)\nother = not a or b")
        low = out.lower()
        self.assertIn(
            "set it to the opposite of whether ('a' is not empty or zero "
            "or 'b' is not empty or zero)",
            low,
        )
        # The two programs mean opposite things and must not read the same.
        self.assertIn("set it to (whether 'a' is empty or zero) or 'b'", low)

    def test_not_used_as_a_test_keeps_its_wording(self):
        out = decode(
            """
            if not ready:
                pass
            if not (a == b):
                pass
            while not done:
                pass
            assert not errors
            """
        )
        low = out.lower()
        self.assertIn("if 'ready' is empty or zero, then:", low)
        self.assertIn("if it is not the case that 'a' is equal to 'b', then:", low)
        self.assertIn("as long as 'done' is empty or zero", low)
        self.assertIn("double-check that 'errors' is empty or zero", low)

    def test_autodetection_picks_python(self):
        snippet = textwrap.dedent(
            """
            import math

            def area(radius):
                if radius <= 0:
                    return None
                return math.pi * radius ** 2

            for r in range(1, 4):
                print(f"circle {r}: {area(r)}")
            """
        )
        self.assertEqual(detect_language(snippet), "python")

    def test_autodetection_by_filename(self):
        self.assertEqual(detect_language("x = 1", filename="script.py"), "python")


if __name__ == "__main__":
    unittest.main()

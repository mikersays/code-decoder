"""Tests for the C and C++ plain-English translators."""

import unittest

import code_decoder  # noqa: F401  (importing registers every language)
from code_decoder.core import detect_language, translate


def c(code):
    return translate(code, language="c")


def cpp(code):
    return translate(code, language="cpp")


class TestCTranslator(unittest.TestCase):
    def test_include_is_a_borrowed_toolbox(self):
        out = c("#include <stdio.h>").lower()
        self.assertIn("toolbox", out)
        self.assertIn("stdio.h", out)
        self.assertIn("borrow", out)

    def test_define_constant(self):
        out = c("#define MAX 100").lower()
        self.assertIn("'max'", out)
        self.assertIn("100", out)
        self.assertIn("wherever", out)

    def test_main_and_return_zero(self):
        out = c("int main(void) {\n    return 0;\n}").lower()
        self.assertIn("the program starts here", out)
        self.assertIn("finished fine", out)

    def test_printf_decodes_format_specifiers(self):
        out = c('printf("Score: %d of %f\\n", score, avg);').lower()
        self.assertIn("display", out)
        self.assertIn("screen", out)
        self.assertIn("a whole number", out)
        self.assertIn("a number with decimals", out)
        self.assertIn("'score'", out)
        self.assertIn("move to a new line", out)

    def test_scanf_asks_the_keyboard(self):
        out = c('scanf("%d", &age);').lower()
        self.assertIn("keyboard", out)
        self.assertIn("type", out)
        self.assertIn("a whole number", out)
        self.assertIn("'age'", out)

    def test_declarations_use_plain_type_words(self):
        out = c("int count = 3;\nfloat rate = 1.5;\nchar grade = 'A';").lower()
        self.assertIn("a whole number called 'count'", out)
        self.assertIn("a number with decimals called 'rate'", out)
        self.assertIn("letter", out)
        self.assertIn("'grade'", out)
        self.assertNotIn("integer", out)
        self.assertNotIn("boolean", out)

    def test_array_declaration(self):
        out = c("int scores[10];\nint days[] = {1, 2, 3};").lower()
        self.assertIn("a list called 'scores'", out)
        self.assertIn("room for 10 whole numbers", out)
        self.assertIn("a list called 'days'", out)
        self.assertIn("1, 2 and 3", out)

    def test_for_loop_repeats_n_times(self):
        out = c('for (int i = 0; i < 5; i++) {\n    printf("%d", i);\n}').lower()
        self.assertIn("repeat", out)
        self.assertIn("5 times", out)

    def test_while_if_else_conditions_in_words(self):
        out = c(
            "while (lives > 0) {\n"
            "    if (age >= 18) {\n"
            "        lives--;\n"
            "    } else {\n"
            "        lives++;\n"
            "    }\n"
            "}"
        ).lower()
        self.assertIn("as long as 'lives' is more than 0", out)
        self.assertIn("if 'age' is at least 18", out)
        self.assertIn("otherwise", out)
        self.assertIn("decrease 'lives' by 1", out)
        self.assertIn("increase 'lives' by 1", out)

    def test_do_while_loop(self):
        out = c("do {\n    n--;\n} while (n > 0);").lower()
        self.assertIn("at least once", out)
        self.assertIn("as long as 'n' is more than 0", out)

    def test_pointers_explained_gently(self):
        out = c("int *p = &x;\n*p = 5;").lower()
        self.assertIn("location where 'x' is stored", out)
        self.assertIn("location", out)
        self.assertIn("'p' points to", out)
        self.assertNotIn("dereference", out)

    def test_malloc_and_free(self):
        out = c(
            "int *data = malloc(10 * sizeof(int));\nfree(data);"
        ).lower()
        self.assertIn("memory", out)
        self.assertIn("10 whole numbers", out)
        self.assertIn("'data'", out)
        self.assertIn("back to the", out)
        self.assertIn("no longer needed", out)

    def test_struct_is_a_blueprint(self):
        out = c("struct Point {\n    int x;\n    int y;\n};").lower()
        self.assertIn("blueprint called 'point' for making points", out)
        self.assertIn("each one keeps track of:", out)
        self.assertNotIn("bundle of related values", out)
        self.assertIn("a whole number called 'x'", out)
        self.assertIn("a whole number called 'y'", out)

    def test_switch_case(self):
        out = c(
            "switch (grade) {\n"
            "case 'A':\n"
            '    printf("Great\\n");\n'
            "    break;\n"
            "default:\n"
            '    printf("OK\\n");\n'
            "}"
        ).lower()
        self.assertIn("look at", out)
        self.assertIn("'grade'", out)
        self.assertIn("if it is the letter 'a'", out)
        self.assertIn("none of the cases above matched", out)

    def test_function_definition_prototype_and_call(self):
        out = c(
            "int add(int a, int b);\n"
            "int add(int a, int b) {\n"
            "    return a + b;\n"
            "}\n"
            "int main(void) {\n"
            "    add(1, 2);\n"
            "    return 0;\n"
            "}"
        ).lower()
        self.assertIn("set of instructions called 'add'", out)
        self.assertIn("'a' (a whole number)", out)
        self.assertIn("hand back 'a' plus 'b'", out)
        self.assertIn("elsewhere", out)  # the prototype line
        self.assertIn("run the set of instructions called 'add'", out)

    def test_comments_become_programmer_notes(self):
        out = c("// add up the total\n/* and print it */").lower()
        self.assertIn('note from the programmer: "add up the total"', out)
        self.assertIn('note from the programmer: "and print it"', out)

    def test_garbage_input_does_not_crash(self):
        for junk in (
            "@@@ ??? }{ making no sense((( 'unclosed\n\x00\x01 int int int",
            "}}}}}}",
            "",
            "printf(((((",
        ):
            out_c = c(junk)
            out_cpp = cpp(junk)
            self.assertIsInstance(out_c, str)
            self.assertIsInstance(out_cpp, str)

    def test_nesting_produces_deeper_indentation(self):
        out = c(
            "int main(void) {\n"
            "    if (x > 0) {\n"
            '        printf("hi\\n");\n'
            "    }\n"
            "    return 0;\n"
            "}"
        )
        lines = out.splitlines()
        if_line = next(ln for ln in lines if "If 'x'" in ln)
        display_line = next(ln for ln in lines if "Display" in ln)
        indent = lambda s: len(s) - len(s.lstrip())  # noqa: E731
        self.assertGreater(indent(display_line), indent(if_line))

    def test_calloc_counts_items_not_bytes(self):
        out = c("double *d = calloc(5, sizeof(double));").lower()
        self.assertIn("cleared to zero", out)
        self.assertIn("5 numbers with decimals", out)
        self.assertIn("'d'", out)
        self.assertNotIn("5, sizeof", out)

    def test_two_dimensional_array_is_a_grid(self):
        out = c("int grid[3][4];").lower()
        self.assertIn("a grid called 'grid'", out)
        self.assertIn("3 rows", out)
        self.assertIn("4 columns", out)
        self.assertIn("whole numbers", out)

    def test_goto_and_label(self):
        out = c("goto cleanup;\ncleanup:\n    free(data);").lower()
        self.assertIn("jump straight to the spot marked 'cleanup'", out)
        self.assertIn("mark this spot with the name 'cleanup'", out)

    def test_one_line_enum(self):
        out = c("enum Color { RED, GREEN = 5, BLUE };").lower()
        self.assertIn("fixed set of named choices called 'color'", out)
        self.assertIn("'red'", out)
        self.assertIn("'green' (standing for 5)", out)
        self.assertIn("'blue'", out)

    def test_infinite_loops_say_forever(self):
        out = c("while (1) {\n    tick();\n}\nfor (;;) {\n    tock();\n}").lower()
        self.assertEqual(out.count("forever"), 2)
        self.assertNotIn("`1` is true", out)

    def test_named_kind_declarations(self):
        out = c("Point p;\nPoint q = {1, 2};\nNode *head = NULL;").lower()
        self.assertIn("'p' of the 'point' kind", out)
        self.assertIn("'q' of the 'point' kind, filled in with 1 and 2", out)
        self.assertIn("'head'", out)
        self.assertIn("points at nothing", out)

    def test_autodetects_c(self):
        code = (
            "#include <stdio.h>\n"
            "#include <stdlib.h>\n\n"
            "int main(void) {\n"
            "    int total = 0;\n"
            '    scanf("%d", &total);\n'
            '    printf("Total: %d\\n", total);\n'
            "    int *p = malloc(4 * sizeof(int));\n"
            "    free(p);\n"
            "    return 0;\n"
            "}\n"
        )
        self.assertEqual(detect_language(code), "c")


class TestCppTranslator(unittest.TestCase):
    def test_cout_chain_with_endl(self):
        out = cpp('cout << "Total: " << total << endl;').lower()
        self.assertIn("display", out)
        self.assertIn("screen", out)
        self.assertIn('"total: "', out)
        self.assertIn("'total'", out)
        self.assertIn("move to a new line", out)

    def test_cin_reads_from_keyboard(self):
        out = cpp("cin >> age;").lower()
        self.assertIn("keyboard", out)
        self.assertIn("type", out)
        self.assertIn("'age'", out)

    def test_using_namespace_std(self):
        out = cpp("using namespace std;").lower()
        self.assertIn("standard", out)
        self.assertIn("short names", out)

    def test_string_and_vector(self):
        out = cpp(
            'string name = "Ada";\n'
            "vector<int> nums = {1, 2, 3};\n"
            "nums.push_back(4);"
        ).lower()
        self.assertIn("text called 'name'", out)
        self.assertIn('"ada"', out)
        self.assertIn("growable list called 'nums'", out)
        self.assertIn("add 4 to the end of the list 'nums'", out)
        self.assertNotIn("string called", out)

    def test_class_with_sections_and_constructor(self):
        out = cpp(
            "class Circle {\n"
            "private:\n"
            "    double radius;\n"
            "public:\n"
            "    Circle(double r) {\n"
            "        radius = r;\n"
            "    }\n"
            "    double area() {\n"
            "        return 3.14 * radius * radius;\n"
            "    }\n"
            "};"
        ).lower()
        self.assertIn("blueprint called 'circle'", out)
        self.assertIn("making circles", out)
        self.assertIn("private", out)
        self.assertIn("public", out)
        self.assertIn("whenever a new circle is created", out)
        self.assertIn("'r' (a number with decimals)", out)
        self.assertIn("ability called 'area'", out)

    def test_new_and_delete(self):
        out = cpp("Circle *p = new Circle(2.0);\ndelete p;").lower()
        self.assertIn("brand-new", out)
        self.assertIn("'circle' blueprint", out)
        self.assertIn("giving it 2.0", out)
        self.assertIn("throw away", out)
        self.assertIn("memory back", out)

    def test_line_comment_becomes_note(self):
        out = cpp("int x = 1;  // how many tries so far").lower()
        self.assertIn('note from the programmer: "how many tries so far"', out)

    def test_reference_is_another_name(self):
        out = cpp("int x = 5;\nint &r = x;").lower()
        self.assertIn("'r' is another name for 'x'", out)
        self.assertIn("changing one changes the other", out)

    def test_template_line_is_a_general_recipe(self):
        out = cpp("template <typename T>\nT biggest(T a, T b) {\n    return a;\n}").lower()
        self.assertIn("general recipe", out)
        self.assertIn("'t' stands for whichever kind is used", out)

    def test_map_is_a_lookup_table(self):
        out = cpp('std::map<std::string, int> ages;\nages["Bob"] = 42;').lower()
        self.assertIn("look-up table called 'ages'", out)
        self.assertIn("some text leads to a whole number", out)
        self.assertIn('change the entry for the text "bob" in \'ages\' to 42', out)
        self.assertNotIn("positions start at 0", out)

    def test_sort_and_pop_back(self):
        out = cpp("std::sort(nums.begin(), nums.end());\nnums.pop_back();").lower()
        self.assertIn("sort the list 'nums' from smallest to largest", out)
        self.assertIn("remove the last item from the list 'nums'", out)

    def test_using_declarations(self):
        out = cpp("using std::cout;\nusing Ages = std::map<std::string, int>;").lower()
        self.assertIn("'cout'", out)
        self.assertIn("standard toolbox", out)
        self.assertIn("short name", out)
        self.assertIn("'ages' is a short name for", out)

    def test_operator_overload_is_not_a_member_variable(self):
        out = cpp(
            "class Vec {\n"
            "public:\n"
            "    Vec operator+(const Vec &other) {\n"
            "        return Vec(x + other.x);\n"
            "    }\n"
            "    bool operator==(const Vec &other) const {\n"
            "        return x == other.x;\n"
            "    }\n"
            "};"
        ).lower()
        self.assertIn("what the '+' sign means", out)
        self.assertIn("what the '==' sign means", out)
        self.assertNotIn("called 'operator'", out)

    def test_pure_virtual_and_empty_destructor(self):
        out = cpp(
            "class Shape {\n"
            "public:\n"
            "    virtual double area() const = 0;\n"
            "    virtual ~Shape() {}\n"
            "};"
        ).lower()
        self.assertIn("promise an ability called 'area'", out)
        self.assertIn("must spell out its own steps", out)
        self.assertIn("when a shape is thrown away, nothing special needs", out)

    def test_object_member_is_one_piece(self):
        out = cpp("class Wheel {\npublic:\n    Circle rim;\n};").lower()
        self.assertIn("one piece: an object called 'rim'", out)
        self.assertIn("'circle' blueprint", out)

    def test_new_of_basic_types(self):
        out = cpp("int *q = new int(5);\ndouble *vals = new double[20];").lower()
        self.assertIn("fresh spot in memory holding a whole number", out)
        self.assertIn("started at 5", out)
        self.assertIn("room for 20 numbers with decimals", out)

    def test_plus_equals_text_appends(self):
        out = cpp('name += " more";').lower()
        self.assertIn('add the text " more" onto the end of \'name\'', out)
        self.assertNotIn("increase", out)

    def test_no_arg_constructor_reads_smoothly(self):
        out = cpp(
            "class Timer {\npublic:\n    Timer() {\n        start = 0;\n    }\n};"
        ).lower()
        self.assertIn("whenever a new timer is created, it does the following", out)
        self.assertNotIn("created. then", out)

    def test_autodetects_cpp(self):
        code = (
            "#include <iostream>\n"
            "#include <vector>\n"
            "using namespace std;\n\n"
            "int main() {\n"
            "    vector<int> nums;\n"
            "    nums.push_back(7);\n"
            "    cout << nums.size() << endl;\n"
            "    cin >> answer;\n"
            "    return 0;\n"
            "}\n"
        )
        self.assertEqual(detect_language(code), "cpp")


class TestCFamilyRegressions(unittest.TestCase):
    def test_one_line_function_definition_is_defined_not_run(self):
        out = cpp(
            "#include <iostream>\n"
            "using namespace std;\n"
            "int square(int n) { return n * n; }\n"
            "int main() {\n"
            "    cout << square(2);\n"
            "    return 0;\n"
            "}"
        )
        self.assertIn("Define a set of instructions called 'square'", out)
        self.assertIn("hand back 'n' times 'n' as the answer", out.lower())
        self.assertNotIn("Run this instruction: `int square", out)

    def test_bare_variable_condition_reads_as_not_zero(self):
        out = c(
            "int main(void) {\n"
            "    int n = 10;\n"
            "    while (n) {\n"
            "        n--;\n"
            "    }\n"
            "    return 0;\n"
            "}"
        )
        self.assertIn("As long as 'n' is not 0", out)
        self.assertNotIn("'n' is true", out)

    def test_break_and_empty_for_avoid_loop_jargon(self):
        out = c(
            "int main(void) {\n"
            "    for (int i = 0; i < 10; i += 3) {\n"
            "        if (i == 6) break;\n"
            "    }\n"
            "    for (int i = 0; i < 5; i++);\n"
            "    return 0;\n"
            "}"
        )
        self.assertIn(
            "stop repeating right here and move on to whatever comes after "
            "this repeating block",
            out,
        )
        self.assertIn("no separate steps to repeat", out)
        self.assertNotIn("loop", out.lower())


class TestRegressions(unittest.TestCase):
    """Cases that used to produce confidently wrong English."""

    # -- comparisons used as a value ------------------------------------

    def test_returned_comparison_is_not_read_as_arithmetic(self):
        out = c("int is_even(int n) { return n % 2 == 0; }").lower()
        self.assertIn("whether the remainder of dividing 'n' by 2 is equal to 0", out)
        self.assertNotIn("by `2 == 0`", out)

    def test_returned_comparison_after_addition_keeps_its_grouping(self):
        out = c("int f(int a, int b) { return a + 1 > b; }").lower()
        self.assertIn("whether 'a' plus 1 is more than 'b'", out)
        self.assertNotIn("`1 > b`", out)

    def test_comparison_stored_in_a_variable(self):
        out = c("int g(int n) { int ok = n % 3 == 0; return ok; }").lower()
        self.assertIn("whether the remainder of dividing 'n' by 3 is equal to 0", out)

    def test_plain_returned_comparison(self):
        out = c("int h(int a, int b) { return a == b; }").lower()
        self.assertIn("whether 'a' is equal to 'b'", out)

    def test_chained_comparison_stays_a_verbatim_quote(self):
        # `a == b == c` really means `(a == b) == c`; rather than guess, the
        # translator quotes it.
        out = c("int h(int a, int b, int c) { return a == b == c; }")
        self.assertIn("`a == b == c`", out)

    def test_bit_shift_is_not_mistaken_for_a_comparison(self):
        out = c("int k(int x) { return x << 2; }").lower()
        self.assertIn("'x' doubled 2 times", out)
        self.assertNotIn("whether", out)

    # -- brace-less bodies on the next line ------------------------------

    def test_braceless_while_body_is_nested_under_the_loop(self):
        out = c(
            "int main(void) {\n"
            "    int y = 0;\n"
            "    while (y < 3)\n"
            "        y++;\n"
            "    return 0;\n"
            "}"
        )
        self.assertIn("As long as 'y' is less than 3, keep repeating", out)
        self.assertNotIn("doing nothing over and over", out)
        # the body must be indented one level deeper than the header
        lines = out.splitlines()
        header = next(i for i, ln in enumerate(lines) if "keep repeating" in ln)
        body = next(i for i, ln in enumerate(lines) if "Increase 'y' by 1" in ln)
        self.assertEqual(body, header + 1)
        self.assertGreater(
            len(lines[body]) - len(lines[body].lstrip()),
            len(lines[header]) - len(lines[header].lstrip()),
        )

    def test_braceless_for_body_is_not_reported_as_missing(self):
        out = c(
            "int main(void) {\n"
            "    int z = 0;\n"
            "    for (int i = 0; i < 3; i++)\n"
            "        z += i;\n"
            "    return 0;\n"
            "}"
        )
        self.assertIn("Repeat the following 3 times, counting 'i' up from 0:", out)
        self.assertNotIn("no separate steps to repeat", out)

    def test_braceless_if_else_body_is_not_unconditional(self):
        out = c(
            "void f(int a) {\n"
            "    if (a == 1)\n"
            "        a = 2;\n"
            "    else if (a == 2)\n"
            "        a = 3;\n"
            "    else\n"
            "        a = 4;\n"
            "}"
        )
        lines = out.splitlines()
        for cond, action in (
            ("If 'a' is equal to 1", "Change 'a' to 2"),
            ("Otherwise, if 'a' is equal to 2", "Change 'a' to 3"),
            ("Otherwise:", "Change 'a' to 4"),
        ):
            h = next(i for i, ln in enumerate(lines) if cond in ln)
            b = next(i for i, ln in enumerate(lines) if action in ln)
            self.assertEqual(b, h + 1, cond)
            self.assertGreater(
                len(lines[b]) - len(lines[b].lstrip()),
                len(lines[h]) - len(lines[h].lstrip()),
                cond,
            )

    def test_semicolon_body_still_reads_as_an_empty_loop(self):
        out = c("int main(void) {\n    while (busy);\n    return 0;\n}")
        self.assertIn("doing nothing over and over", out)

    def test_allman_braces_do_not_double_indent(self):
        out = c(
            "void f(int y)\n"
            "{\n"
            "    if (y > 1)\n"
            "    {\n"
            "        y = 2;\n"
            "    }\n"
            "}"
        )
        lines = out.splitlines()
        h = next(i for i, ln in enumerate(lines) if "If 'y' is more than 1" in ln)
        b = next(i for i, ln in enumerate(lines) if "Change 'y' to 2" in ln)
        self.assertEqual(b, h + 1)

    # -- x = x - a + b ---------------------------------------------------

    def test_subtracting_then_adding_keeps_the_right_grouping(self):
        out = c(
            "int main(void) {\n"
            "    int total = 100, discount = 20, tax = 5;\n"
            "    total = total - discount + tax;\n"
            "    return 0;\n"
            "}"
        ).lower()
        self.assertIn("minus the value of 'discount' plus the value of 'tax'", out)
        self.assertNotIn("decrease 'total' by 'discount' plus 'tax'", out)

    def test_simple_subtraction_keeps_the_short_wording(self):
        out = c(
            "int main(void) {\n"
            "    int total = 100, discount = 20;\n"
            "    total = total - discount;\n"
            "    return 0;\n"
            "}"
        ).lower()
        self.assertIn("decrease 'total' by 'discount'", out)

    def test_adding_then_subtracting_keeps_the_short_wording(self):
        # t + (d - x) really is (t + d) - x, so this shortcut stays correct.
        out = c(
            "int main(void) {\n"
            "    int t = 1, d = 2, x = 3;\n"
            "    t = t + d - x;\n"
            "    return 0;\n"
            "}"
        ).lower()
        self.assertIn("increase 't' by 'd' minus 'x'", out)


class TestCppRegressions(unittest.TestCase):
    def test_prototype_returning_an_object_creates_nothing(self):
        out = cpp("Point make_point(int x, int y);")
        self.assertIn("Announce ahead of time", out)
        self.assertIn("'make_point'", out)
        self.assertIn("'Point' blueprint", out)
        self.assertNotIn("Create a new object called 'make_point'", out)

    def test_object_creation_is_still_recognised(self):
        out = cpp("int main() { Point p(x, y); Rect r(3.0, 4.0); }").lower()
        self.assertIn("create a new object called 'p' from the 'point' blueprint", out)
        self.assertIn("create a new object called 'r' from the 'rect' blueprint", out)

    def test_object_creation_with_arithmetic_argument(self):
        out = cpp("int main() { Matrix m(rows * cols, 0); }").lower()
        self.assertIn("create a new object called 'm' from the 'matrix' blueprint", out)

    def test_declared_constructor_inside_a_class_does_not_run(self):
        out = cpp(
            "class Logger {\n"
            "public:\n"
            "    Logger(const string &prefix);\n"
            "    ~Logger();\n"
            "    void write(const string &m);\n"
            "};"
        )
        self.assertIn("Whenever a new logger is created", out)
        self.assertIn("'prefix' (some text)", out)
        self.assertIn("set-up steps are written elsewhere", out)
        self.assertIn("thrown away", out)
        self.assertNotIn("Run the set of instructions called 'Logger'", out)
        self.assertNotIn("Run this instruction: `~Logger()`", out)

    def test_out_of_class_method_definition_is_explained(self):
        out = cpp("void Logger::write(const string &m) {\n    n_ = n_ + 1;\n}")
        self.assertIn("Give every logger an ability called 'write'", out)
        self.assertIn("outside the 'Logger' blueprint", out)
        self.assertIn("'m' (some text)", out)
        self.assertNotIn("Under the instruction", out)

    def test_out_of_class_constructor_and_destructor(self):
        out = cpp(
            "Logger::Logger(int n) : n_(n) {\n"
            "    n_ = 0;\n"
            "}\n"
            "Logger::~Logger() {\n"
            "    n_ = 0;\n"
            "}"
        )
        self.assertIn("Whenever a new logger is created", out)
        self.assertIn("stores the value of 'n' as its 'n_'", out)
        self.assertIn("When a logger is thrown away", out)
        self.assertNotIn("Under the instruction", out)

    def test_const_override_method_is_explained(self):
        out = cpp(
            "class Rect {\n"
            "public:\n"
            "    double area() const override {\n"
            "        return w * h;\n"
            "    }\n"
            "};"
        )
        self.assertIn("Give every rect an ability called 'area'", out)
        self.assertIn("hands back a number with decimals", out)
        self.assertNotIn("Under the instruction", out)
        self.assertNotIn("verride", out)

    def test_one_line_constructor_with_a_starting_list(self):
        out = cpp("class A {\npublic:\n    A(int a) : x(a) {}\n    A() {}\n};")
        self.assertIn("stores the value of 'a' as its 'x'", out)
        self.assertIn("Whenever a new a is created, nothing else happens.", out)
        self.assertNotIn("Run this instruction: `A(int a)", out)


class TestReadabilityRegressions(unittest.TestCase):
    """Defects found by reading real programs as a non-programmer would."""

    # -- error handling ------------------------------------------------

    def test_try_and_catch_are_explained_not_dumped(self):
        out = cpp(
            "void f() {\n"
            "  try {\n"
            "    g();\n"
            "  } catch (const std::exception &e) {\n"
            "    h();\n"
            "  }\n"
            "}"
        )
        self.assertIn(
            "Try the following steps, keeping watch in case something goes wrong:",
            out,
        )
        self.assertIn(
            "If anything went wrong above, do the following instead "
            "(the problem is called 'e'):",
            out,
        )
        self.assertNotIn("Under the instruction", out)
        self.assertNotIn("`} catch", out)

    def test_catch_everything_has_its_own_wording(self):
        out = cpp("void f() {\n  try {\n    g();\n  } catch (...) {\n    h();\n  }\n}")
        self.assertIn("If anything at all went wrong above", out)

    def test_catch_without_a_name_still_reads_as_error_handling(self):
        out = cpp("void f() {\n  try {\n    g();\n  } catch (int) {\n    h();\n  }\n}")
        self.assertIn("If anything went wrong above, do the following instead:", out)

    def test_throw_reports_a_problem(self):
        out = cpp('void f() {\n    throw std::runtime_error("bad");\n}')
        self.assertIn(
            'Stop everything here and report a problem, saying: the text "bad"', out
        )
        self.assertNotIn("Run this instruction: `throw", out)

    def test_bare_throw_passes_the_problem_on(self):
        out = cpp("void f() {\n  throw;\n}")
        self.assertIn("Pass this problem on to whoever used these instructions.", out)

    # -- stream settings -----------------------------------------------

    def test_stream_settings_do_not_claim_to_print_anything(self):
        out = cpp("int main() {\n    cout << fixed << setprecision(2);\n}")
        self.assertIn("Set up how values are printed:", out)
        self.assertIn("show 2 digits after the decimal point", out)
        self.assertNotIn("the value of 'fixed'", out)
        self.assertNotIn("called 'setprecision'", out)

    def test_stream_settings_mixed_with_real_output(self):
        out = cpp('int main() {\n    cout << setw(8) << name << endl;\n}')
        self.assertIn("make the next value at least 8 characters wide", out)
        self.assertIn("display the value of 'name' on the screen", out)
        self.assertIn("move to a new line", out)

    def test_variables_named_left_and_right_are_still_printed(self):
        out = cpp('int main() {\n    cout << left << " vs " << right << endl;\n}')
        self.assertIn("the value of 'left'", out)
        self.assertIn("the value of 'right'", out)
        self.assertNotIn("Set up how values are printed", out)

    def test_std_qualified_left_is_a_setting(self):
        out = cpp("int main() {\n    cout << std::left << name << endl;\n}")
        self.assertIn("line values up on the left", out)
        self.assertNotIn("the value of 'left'", out)

    def test_setprecision_of_one_says_digit(self):
        out = cpp("int main() {\n    cout << setprecision(1);\n}")
        self.assertIn("show 1 digit after the decimal point", out)

    # -- wrapped stream chains -----------------------------------------

    def test_wrapped_cout_chain_is_one_sentence(self):
        out = cpp(
            "int main() {\n"
            '    cout << "Total: " << a\n'
            '         << " and " << b << endl;\n'
            "}"
        )
        self.assertIn('the text "Total: "', out)
        self.assertIn('the text " and "', out)
        self.assertIn("the value of 'b'", out)
        self.assertNotIn("Run this instruction: `<<", out)

    def test_wrapped_cout_chain_keeps_a_note_in_the_middle(self):
        out = cpp(
            "int main() {\n"
            '    cout << "a"   // greeting\n'
            '         << "b" << endl;\n'
            "}"
        )
        self.assertIn('the text "b"', out)
        self.assertIn('Note from the programmer: "greeting"', out)
        self.assertNotIn("Run this instruction: `<<", out)

    def test_wrapped_cin_chain_is_one_sentence(self):
        out = cpp("int main() {\n    cin >> a\n        >> b;\n}")
        self.assertIn("'a' and 'b'", out)
        self.assertNotIn("Run this instruction: `>>", out)

    # -- singular nouns for class names --------------------------------

    def test_class_name_ending_in_y_is_not_mangled(self):
        out = cpp("class Inventory {\npublic:\n    Inventory() : x_(0) {}\n};")
        self.assertIn("Whenever a new inventory is created", out)
        self.assertNotIn("a new inventorie", out)

    def test_class_name_ending_in_x_is_not_mangled(self):
        out = cpp("class Box {\npublic:\n    Box() : n_(1) {}\n};")
        self.assertIn("Whenever a new box is created", out)
        self.assertNotIn("a new boxe", out)

    def test_constructor_with_only_a_starting_list_uses_a_comma(self):
        out = cpp("class Bus {\npublic:\n    Bus() : n_(0) {}\n};")
        self.assertIn("Whenever a new bus is created, it stores 0 as its 'n_'", out)
        self.assertNotIn("is created;", out)

    # -- struct fields -------------------------------------------------

    def test_text_field_in_a_struct_is_a_piece_not_an_action(self):
        out = cpp("struct Task {\n    string title;\n    bool done;\n};")
        self.assertIn("One piece: some text called 'title'.", out)
        self.assertNotIn("Create some text called 'title'", out)

    def test_list_field_in_a_struct_is_a_piece_not_an_action(self):
        out = cpp("struct Bag {\n    vector<int> items;\n};")
        self.assertIn("One piece: a growable list called 'items'", out)
        self.assertNotIn("Create an empty growable list", out)

    # -- conditions ----------------------------------------------------

    def test_negated_field_is_spelled_out(self):
        out = cpp("void f() {\n    if (!item.ready) { h(); }\n}")
        self.assertIn("If the 'ready' of 'item' is not true", out)
        self.assertNotIn("NOT the case", out)
        self.assertNotIn("`item.ready`", out)

    def test_negated_field_of_a_list_item_is_spelled_out(self):
        out = cpp("void f() {\n    if (!tasks[i].done) { h(); }\n}")
        self.assertIn(
            "If the 'done' of the item at position 'i' in 'tasks' is not true", out
        )
        self.assertNotIn("`tasks[i].done`", out)

    def test_plain_field_condition_is_spelled_out(self):
        out = cpp("void f() {\n    if (item.ready) { h(); }\n}")
        self.assertIn("If the 'ready' of 'item' is true", out)
        self.assertNotIn("`item.ready`", out)

    def test_break_in_a_loop_does_not_hedge_about_cases(self):
        out = c("int main() { while (1) { break; } }")
        self.assertIn(
            "stop repeating right here and move on to whatever comes after "
            "this repeating block",
            out,
        )
        self.assertNotIn("set of cases", out)

    def test_break_inside_a_switch_still_mentions_the_cases(self):
        out = c(
            "int main() {\n"
            "    switch (n) {\n"
            "        case 1:\n"
            "            break;\n"
            "    }\n"
            "}"
        )
        self.assertIn("cases", out)

    # -- long pushed values --------------------------------------------

    def test_long_push_back_names_the_list_first(self):
        out = cpp('void f() {\n    history.push_back("Opened with " + to_string(x));\n}')
        self.assertIn("Add this to the end of the list 'history':", out)
        self.assertTrue(out.rstrip().endswith("the value of 'x'.\n".rstrip()))

    def test_short_push_back_keeps_the_plain_wording(self):
        out = cpp("void f() {\n    v.push_back(x);\n}")
        self.assertIn("Add the value of 'x' to the end of the list 'v'.", out)

    # -- standard-toolbox objects --------------------------------------

    def test_input_file_stream_is_explained(self):
        out = cpp("void f() {\n    std::ifstream in(path);\n}")
        self.assertIn(
            "Open the file named by the value of 'path' to read from, calling it 'in'.",
            out,
        )
        self.assertNotIn("Run this instruction", out)

    def test_output_file_stream_is_explained(self):
        out = cpp('void f() {\n    std::ofstream out("log.txt");\n}')
        self.assertIn('Open the file named by the text "log.txt" to write to', out)

    def test_string_stream_is_explained(self):
        out = cpp("void f() {\n    std::stringstream ss;\n}")
        self.assertIn("Create a text workspace called 'ss'", out)
        self.assertNotIn("Run this instruction", out)

    def test_unknown_std_type_still_names_the_value(self):
        out = cpp("void f() {\n    std::pair<int, int> p;\n}")
        self.assertIn("Create a value called 'p' of the 'pair' kind", out)
        self.assertNotIn("Run this instruction", out)

    def test_std_sort_is_still_a_call_not_a_declaration(self):
        out = cpp("void f() {\n    std::sort(v.begin(), v.end());\n}")
        self.assertIn("Sort the list 'v' from smallest to largest.", out)


class TestOneVoiceGlossary(unittest.TestCase):
    """The project-wide wording every language shares, word for word.

    These sentences used to be phrased differently in C and C++ than in the
    other nine languages; each test below pins one of them down so it cannot
    drift back.
    """

    def test_function_definition_says_inputs_answer_and_lead_in(self):
        out = c("int add(int a, char *label) {\n    return a;\n}")
        self.assertIn("Define a set of instructions called 'add'.", out)
        self.assertIn(
            "To use it, you give it 'a' (a whole number) and 'label' (some text).",
            out,
        )
        self.assertIn("When it finishes, it hands back a whole number.", out)
        self.assertIn("Here is what it does:", out)
        self.assertNotIn("To work, it must be given", out)
        self.assertNotIn("When done, it hands back", out)
        self.assertNotIn("It does the following:", out)

    def test_function_with_no_inputs_and_no_answer(self):
        out = c("void tick(void) {\n    n++;\n}")
        self.assertIn("It needs nothing to start.", out)
        self.assertIn("It hands nothing back.", out)
        self.assertIn("Here is what it does:", out)

    def test_three_inputs_are_listed_with_commas_then_and(self):
        out = c("void f(char *a, int b, double c) {\n    b++;\n}")
        self.assertIn(
            "To use it, you give it 'a' (some text), 'b' (a whole number) and "
            "'c' (a number with decimals).",
            out,
        )

    def test_main_uses_the_shared_lead_in(self):
        out = c("int main(void) {\n    return 0;\n}")
        self.assertIn("The program starts here. Here is what it does:", out)

    def test_method_is_an_ability_of_the_blueprint_noun(self):
        out = cpp(
            "class Cart {\npublic:\n"
            "    int size;\n"
            "    int label(int n) {\n        return n;\n    }\n"
            "};"
        )
        self.assertIn("Give every cart an ability called 'label'.", out)
        self.assertIn("To use it, you give it 'n' (a whole number).", out)
        self.assertIn("Here is what it does:", out)
        for banned in (
            "action called",
            "behavior called",
            "a set of instructions called 'label'",
        ):
            self.assertNotIn(banned, out)
        self.assertNotIn("Give each one an ability", out)

    def test_announced_method_is_an_ability_not_a_set_of_instructions(self):
        out = cpp(
            "class Logger {\npublic:\n    int n_;\n"
            "    void write(const std::string &m);\n};\n"
            "int add(int a, int b);"
        )
        self.assertIn(
            "Give every logger an ability called 'write' — its full steps are "
            "written elsewhere.",
            out,
        )
        # a plain function keeps the "set of instructions" wording
        self.assertIn(
            "Announce ahead of time that a set of instructions called 'add' exists",
            out,
        )
        self.assertNotIn("set of instructions called 'write'", out)

    def test_announced_method_without_a_noun_falls_back_to_give_it(self):
        out = cpp("struct Task {\n    bool done;\n    void finish();\n};")
        self.assertIn(
            "Give it an ability called 'finish' — its full steps are written "
            "elsewhere.",
            out,
        )
        self.assertNotIn("set of instructions called 'finish'", out)

    def test_blueprint_with_values_says_what_it_keeps_track_of(self):
        out = cpp("class Point {\npublic:\n    int x;\n    int y;\n};")
        self.assertIn(
            "Define a blueprint called 'Point' for making points. "
            "Each one keeps track of:",
            out,
        )

    def test_blueprint_with_no_values_still_works_like_this(self):
        out = cpp(
            "class Shape {\npublic:\n    virtual double area() const = 0;\n};"
        )
        self.assertIn(
            "Define a blueprint called 'Shape' for making shapes. "
            "It works like this:",
            out,
        )
        self.assertNotIn("keeps track of", out)

    def test_struct_uses_the_same_blueprint_sentence(self):
        out = c("struct Pair {\n    int a;\n    int b;\n};")
        self.assertIn(
            "Define a blueprint called 'Pair' for making pairs. "
            "Each one keeps track of:",
            out,
        )

    def test_going_through_a_collection_uses_the_shared_skeleton(self):
        out = cpp(
            "void f() {\n    for (double p : prices) {\n        sum += p;\n    }\n}"
        )
        self.assertIn(
            "Go through 'prices' one item at a time; call each one 'p' "
            "(a number with decimals) and do the following:",
            out,
        )
        self.assertNotIn("do the following for each:", out)

    def test_value_growing_into_itself_is_an_increase(self):
        out = c(
            "void f(void) {\n"
            "    total = total + price;\n"
            "    total += price;\n"
            "    total = total - price;\n"
            "}"
        )
        self.assertEqual(out.count("Increase 'total' by 'price'."), 2)
        self.assertIn("Decrease 'total' by 'price'.", out)
        self.assertNotIn("Change 'total' to", out)

    def test_break_in_a_loop_and_break_in_a_switch_say_different_things(self):
        out = c(
            "void f(int n) {\n"
            "    while (n) {\n"
            "        break;\n"
            "    }\n"
            "    switch (n) {\n"
            "        case 1:\n"
            "            break;\n"
            "    }\n"
            "}"
        )
        self.assertIn(
            "Stop repeating right here and move on to whatever comes after "
            "this repeating block.",
            out,
        )
        self.assertIn("Stop here and leave this set of cases.", out)
        self.assertNotIn("skip past the remaining cases", out)

    def test_break_of_a_loop_inside_a_case_is_not_called_a_case_break(self):
        out = c(
            "void f(int n) {\n"
            "    switch (n) {\n"
            "        case 1:\n"
            "            while (n) {\n"
            "                break;\n"
            "            }\n"
            "            break;\n"
            "    }\n"
            "}"
        )
        self.assertIn(
            "Stop repeating right here and move on to whatever comes after "
            "this repeating block.",
            out,
        )
        self.assertIn("Stop here and leave this set of cases.", out)

    def test_continue_starts_the_next_round(self):
        out = c("void f(void) {\n    while (1) {\n        continue;\n    }\n}")
        self.assertIn("Skip the rest of this round and start the next round.", out)
        self.assertNotIn("start the next one", out)

    def test_return_hands_a_value_back_as_the_answer(self):
        out = c("int f(void) {\n    return 42;\n}")
        self.assertIn("Hand back 42 as the answer.", out)

    def test_text_is_always_called_some_text(self):
        out = cpp(
            'void f(std::string who) {\n'
            '    std::string name = "Ada";\n'
            '    printf("%s", name);\n'
            "}"
        )
        self.assertIn("'who' (some text)", out)
        self.assertIn("Create some text called 'name'", out)
        self.assertNotIn("a piece of text", out)


class TestKeysAreNotPositions(unittest.TestCase):
    """Square brackets on a look-up table hold a key, not a numbered position."""

    def test_compound_assignment_to_a_map_reads_as_an_entry(self):
        out = cpp(
            "void tally(void) {\n"
            "    std::map<std::string, int> totals;\n"
            "    totals[name] += value;\n"
            "}"
        )
        self.assertIn("Increase the entry for 'name' in 'totals' by 'value'.", out)
        self.assertNotIn("position 'name'", out)

    def test_compound_and_plain_assignment_agree_on_the_wording(self):
        out = cpp(
            "void tally(void) {\n"
            "    std::map<std::string, int> totals;\n"
            "    totals[name] = value;\n"
            "    totals[name] += value;\n"
            "}"
        )
        self.assertIn("Change the entry for 'name' in 'totals' to", out)
        self.assertIn("Increase the entry for 'name' in 'totals' by", out)
        self.assertNotIn("positions start at 0", out)

    def test_reading_a_map_entry_reads_as_an_entry(self):
        out = cpp(
            "void f(void) {\n"
            "    std::map<std::string, int> ages;\n"
            "    std::cout << ages[who];\n"
            "    if (ages[who] > 18) { g(); }\n"
            "}"
        )
        self.assertIn("the entry for 'who' in 'ages'", out)
        self.assertNotIn("at position 'who'", out)

    def test_counting_up_a_map_entry_reads_as_an_entry(self):
        out = cpp(
            "void f(void) {\n"
            "    std::unordered_map<char, int> hits;\n"
            "    hits[c]++;\n"
            "}"
        )
        self.assertIn("Increase the entry for 'c' in 'hits' by 1.", out)
        self.assertNotIn("position 'c'", out)

    def test_a_map_handed_to_a_set_of_instructions_is_still_keyed(self):
        out = cpp(
            "void tally(std::map<std::string, int>& totals) {\n"
            "    totals[name] += 1;\n"
            "}"
        )
        self.assertIn("the entry for 'name' in 'totals'", out)

    def test_a_map_reached_through_a_field_is_still_keyed(self):
        out = cpp(
            "struct Shop { std::map<std::string, int> totals; };\n"
            "void f(Shop& s) {\n"
            "    s.totals[name] += 1;\n"
            "}"
        )
        self.assertIn("the entry for 'name' in the 'totals' of 's'", out)

    def test_a_nickname_for_a_map_type_is_still_keyed(self):
        out = cpp(
            "using Ages = std::map<std::string, int>;\n"
            "void f(void) {\n"
            "    Ages ages;\n"
            "    ages[who] += 1;\n"
            "}"
        )
        self.assertIn("the entry for 'who' in 'ages'", out)

    def test_typedef_nickname_for_a_map_type_is_still_keyed(self):
        out = cpp(
            "typedef std::map<std::string, int> Ages;\n"
            "void f(void) {\n"
            "    Ages ages;\n"
            "    ages[who] += 1;\n"
            "}"
        )
        self.assertIn("the entry for 'who' in 'ages'", out)

    def test_a_plain_array_keeps_reading_as_positions(self):
        out = cpp(
            "void f(void) {\n"
            "    int arr[10];\n"
            "    arr[i] += 3;\n"
            "    arr[2] = 4;\n"
            "}"
        )
        self.assertIn("the item at position 'i' in 'arr'", out)
        self.assertIn("the item at position 2 in 'arr'", out)
        self.assertNotIn("entry for", out)

    def test_a_growable_list_keeps_reading_as_positions(self):
        out = cpp(
            "void f(void) {\n"
            "    std::vector<int> nums;\n"
            "    nums[i] += 3;\n"
            "}"
        )
        self.assertIn("the item at position 'i' in 'nums'", out)
        self.assertNotIn("entry for", out)

    def test_an_unknown_name_keeps_reading_as_positions(self):
        out = cpp("void f(void) {\n    scores[key] += 1;\n}")
        self.assertIn("the item at position 'key' in 'scores'", out)

    def test_a_set_of_instructions_handing_back_a_map_is_not_a_map(self):
        out = cpp(
            "std::map<std::string, int> tally(void) {\n"
            "    return t;\n"
            "}\n"
            "void f(void) {\n"
            "    tally[i] += 1;\n"
            "}"
        )
        self.assertIn("the item at position 'i' in 'tally'", out)

    def test_text_in_the_brackets_is_a_key_even_without_a_declaration(self):
        out = cpp('void f(void) {\n    counts["bob"] += 1;\n}')
        self.assertIn('the entry for the text "bob" in \'counts\'', out)


class TestBraceBuiltItems(unittest.TestCase):
    """`list.push_back({...})` when we can say what is being built."""

    TASK = (
        "struct Task {\n"
        "    std::string title;\n"
        "    bool done;\n"
        "    int priority;\n"
        "};\n"
    )

    def test_braced_value_names_each_piece_of_the_blueprint(self):
        out = cpp(
            self.TASK
            + "void f(void) {\n"
            "    std::vector<Task> tasks;\n"
            '    tasks.push_back({"Buy milk", false, 1});\n'
            "}"
        )
        self.assertIn(
            "Add a new task to the end of the list 'tasks', with its 'title' set "
            'to the text "Buy milk", its \'done\' set to false and its '
            "'priority' set to 1.",
            out,
        )
        self.assertNotIn('`{"Buy milk", false, 1}`', out)

    def test_too_few_values_does_not_guess_which_piece_is_which(self):
        out = cpp(
            self.TASK
            + "void f(void) {\n"
            "    std::vector<Task> tasks;\n"
            '    tasks.push_back({"Buy milk"});\n'
            "}"
        )
        self.assertIn(
            "Add a new task to the end of the list 'tasks', built from the text "
            '"Buy milk".',
            out,
        )
        self.assertNotIn("its 'title' set to", out)

    def test_a_blueprint_with_its_own_set_up_steps_is_not_filled_in_by_position(self):
        out = cpp(
            "struct Point {\n"
            "    int x;\n"
            "    int y;\n"
            "    Point(int b, int a) : x(a), y(b) {}\n"
            "};\n"
            "void f(void) {\n"
            "    std::vector<Point> pts;\n"
            "    pts.push_back({3, 4});\n"
            "}"
        )
        self.assertIn(
            "Add a new point to the end of the list 'pts', built from 3 and 4.", out
        )
        self.assertNotIn("its 'x' set to", out)

    def test_a_blueprint_built_on_another_is_not_filled_in_by_position(self):
        out = cpp(
            "struct Shape { int sides; };\n"
            "struct Square : Shape { int side; };\n"
            "void f(void) {\n"
            "    std::vector<Square> squares;\n"
            "    squares.push_back({4, 2});\n"
            "}"
        )
        self.assertIn(
            "Add a new square to the end of the list 'squares', built from 4 and 2.",
            out,
        )
        self.assertNotIn("its 'side' set to", out)

    def test_pieces_kept_out_of_reach_are_not_filled_in_by_position(self):
        out = cpp(
            "class Card {\n"
            "private:\n"
            "    int rank;\n"
            "    int suit;\n"
            "};\n"
            "void f(void) {\n"
            "    std::vector<Card> hand;\n"
            "    hand.push_back({1, 2});\n"
            "}"
        )
        self.assertIn(
            "Add a new card to the end of the list 'hand', built from 1 and 2.", out
        )
        self.assertNotIn("its 'rank' set to", out)

    def test_a_class_keeps_its_pieces_to_itself_unless_it_says_public(self):
        out = cpp(
            "class Card {\n"
            "    int rank;\n"
            "    int suit;\n"
            "};\n"
            "void f(void) {\n"
            "    std::vector<Card> cards;\n"
            "    cards.push_back({1, 2});\n"
            "}"
        )
        self.assertIn(
            "Add a new card to the end of the list 'cards', built from 1 and 2.", out
        )
        self.assertNotIn("its 'rank' set to", out)

    def test_a_class_that_says_public_does_name_each_piece(self):
        out = cpp(
            "class Chip {\n"
            "public:\n"
            "    int value;\n"
            "    int colour;\n"
            "};\n"
            "void f(void) {\n"
            "    std::vector<Chip> chips;\n"
            "    chips.push_back({5, 3});\n"
            "}"
        )
        self.assertIn(
            "Add a new chip to the end of the list 'chips', with its 'value' set "
            "to 5 and its 'colour' set to 3.",
            out,
        )

    def test_a_list_set_up_with_a_size_still_knows_what_it_holds(self):
        out = cpp(
            self.TASK
            + "void f(void) {\n"
            "    std::vector<Task> tasks(3);\n"
            '    tasks.push_back({"Buy milk", false, 1});\n'
            "}"
        )
        self.assertIn("with its 'title' set to the text \"Buy milk\"", out)

    def test_pieces_named_in_the_braces_are_left_exactly_as_written(self):
        out = cpp(
            self.TASK
            + "void f(void) {\n"
            "    std::vector<Task> tasks;\n"
            '    tasks.push_back({.title = "x", .done = true, .priority = 2});\n'
            "}"
        )
        self.assertIn('{.title = "x", .done = true, .priority = 2}', out)
        self.assertNotIn("its 'title' set to", out)

    def test_one_braced_number_is_just_that_number(self):
        out = cpp(
            "void f(void) {\n"
            "    std::vector<int> nums;\n"
            "    nums.push_back({7});\n"
            "}"
        )
        self.assertIn("Add 7 to the end of the list 'nums'.", out)

    def test_a_braced_list_inside_a_list_is_described_as_a_list(self):
        out = cpp(
            "void f(void) {\n"
            "    std::vector<std::vector<int>> rows;\n"
            "    rows.push_back({1, 2});\n"
            "}"
        )
        self.assertIn(
            "Add a new growable list holding 1 and 2 to the end of the list 'rows'.",
            out,
        )

    def test_an_unknown_list_keeps_the_honest_fallback(self):
        out = cpp('void f(void) {\n    things.push_back({"a", 1});\n}')
        self.assertIn('`{"a", 1}`', out)


class TestNeverHangs(unittest.TestCase):
    """The invariant that no input can make translate() crawl or raise."""

    def _under_a_second(self, code, language):
        import time

        start = time.time()
        translate(code, language=language)
        elapsed = time.time() - start
        self.assertLess(elapsed, 1.0, f"{language} took {elapsed:.2f}s")

    def test_unterminated_block_comment_is_fast(self):
        for language in ("c", "cpp"):
            self._under_a_second("/*" + "*" * 20000 + "\nint x = 1;", language)

    def test_deeply_nested_parentheses_are_fast(self):
        code = "int x = " + "(" * 20000 + "1" + ")" * 20000 + ";"
        for language in ("c", "cpp"):
            self._under_a_second(code, language)

    def test_long_comparison_chain_is_fast(self):
        code = "int f(void) { return " + " == ".join(["a"] * 5000) + "; }"
        for language in ("c", "cpp"):
            self._under_a_second(code, language)

    def test_many_braceless_headers_are_fast(self):
        code = "\n".join(["if (a)"] * 3000 + ["x = 1;"])
        for language in ("c", "cpp"):
            self._under_a_second(code, language)

    def test_many_look_up_table_declarations_are_fast(self):
        code = "void f(void) {\n" + "std::map<std::string, int> m;\n" * 3000 + "}"
        for language in ("c", "cpp"):
            self._under_a_second(code, language)

    def test_one_huge_line_of_template_openings_is_fast(self):
        code = "std::map<" * 20000 + "int x = 1;"
        for language in ("c", "cpp"):
            self._under_a_second(code, language)

    def test_a_deeply_nested_blueprint_file_is_fast(self):
        code = "".join(f"struct S{i} {{ int a;\n" for i in range(2000)) + "};" * 2000
        for language in ("c", "cpp"):
            self._under_a_second(code, language)

    def test_block_comment_still_becomes_a_note(self):
        out = c("/****\n * Adds two numbers.\n ****/\nint x = 1;")
        self.assertIn('Note from the programmer: "Adds two numbers."', out)


if __name__ == "__main__":
    unittest.main()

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
        self.assertIn("a decimal number", out)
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
        self.assertIn("a decimal number called 'rate'", out)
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

    def test_struct_is_a_bundle(self):
        out = c("struct Point {\n    int x;\n    int y;\n};").lower()
        self.assertIn("bundle", out)
        self.assertIn("'point'", out)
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
        self.assertIn("5 decimal numbers", out)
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
        self.assertIn("'r' (a decimal number)", out)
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
        self.assertIn("a piece of text leads to a whole number", out)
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
        self.assertIn("room for 20 decimal numbers", out)

    def test_plus_equals_text_appends(self):
        out = cpp('name += " more";').lower()
        self.assertIn('add the text " more" to the end of \'name\'', out)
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
        self.assertIn("leave this repeating block", out)
        self.assertIn("no separate steps to repeat", out)
        self.assertNotIn("loop", out.lower())


if __name__ == "__main__":
    unittest.main()

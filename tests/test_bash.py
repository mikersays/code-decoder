"""Tests for the Bash translator (stdlib unittest only)."""

import textwrap
import unittest

import code_decoder  # noqa: F401  (imports register every language)
from code_decoder.core import detect_language, translate


def bash(code: str) -> str:
    return translate(textwrap.dedent(code), language="bash")


class TestBashBasics(unittest.TestCase):
    def test_shebang_is_explained(self):
        out = bash('#!/bin/bash\necho "hi"')
        low = out.lower()
        self.assertIn("bash program", low)
        self.assertIn("the first line", low)
        self.assertIn("note to the computer", low)
        self.assertIn("'/bin/bash'", low)

    def test_echo_plain_message(self):
        out = bash('echo "Hello there"')
        self.assertIn('Display the message "Hello there" on the screen', out)

    def test_echo_with_variable_becomes_blank(self):
        out = bash('echo "Backup saved to $archive"')
        low = out.lower()
        self.assertIn('display the message "backup saved to ___"', low)
        self.assertIn("filling the blank in with the value of 'archive'", low)

    def test_assignment_creates_then_changes(self):
        out = bash('count=0\ncount=5')
        low = out.lower()
        self.assertIn("create a value called 'count' and set it to 0", low)
        self.assertIn("change 'count' to 5", low)

    def test_command_substitution_assignment(self):
        out = bash("today=$(date +%Y-%m-%d)")
        low = out.lower()
        self.assertIn("'today'", low)
        self.assertIn("current date and time", low)
        self.assertIn("year-month-day", low)

    def test_generic_command_substitution(self):
        out = bash("who=$(guess_name)")
        low = out.lower()
        self.assertIn("run the command `guess_name`", low)
        self.assertIn("'who'", low)

    def test_backtick_substitution(self):
        out = bash("folder=`pwd`")
        low = out.lower()
        self.assertIn("'folder'", low)
        self.assertIn("folder the script is currently in", low)

    def test_arithmetic_expansion(self):
        out = bash("total=$((price * count))")
        low = out.lower()
        self.assertIn("'total'", low)
        self.assertIn("'price' times 'count'", low)

    def test_arithmetic_statement_increment(self):
        out = bash("((count++))")
        self.assertIn("Increase 'count' by 1", out)

    def test_comments_become_programmer_notes(self):
        out = bash("# tidy up first\nrm old.log # remove the log")
        low = out.lower()
        self.assertIn('note from the programmer: "tidy up first"', low)
        self.assertIn('the programmer notes: "remove the log"', low)


class TestBashStructure(unittest.TestCase):
    def test_if_file_test_and_else(self):
        out = bash(
            """
            if [ -f "$archive" ]; then
                echo "ok"
            else
                exit 1
            fi
            """
        )
        low = out.lower()
        self.assertIn("if there is a file named in 'archive'", low)
        self.assertIn("otherwise, do the following instead", low)
        self.assertIn("stop the whole script", low)
        self.assertIn("something went wrong (failure code 1)", low)

    def test_elif_and_numeric_compare(self):
        out = bash(
            """
            if [ "$age" -ge 18 ]; then
                echo "adult"
            elif [ "$age" -gt 12 ]; then
                echo "teen"
            fi
            """
        )
        low = out.lower()
        self.assertIn("if 'age' is at least 18", low)
        self.assertIn("otherwise, if 'age' is more than 12", low)

    def test_double_bracket_string_compare(self):
        out = bash('if [[ "$answer" == "yes" ]]; then\n  echo ok\nfi')
        low = out.lower()
        self.assertIn("if 'answer' is exactly", low)
        self.assertIn('"yes"', low)

    def test_z_and_n_tests(self):
        out = bash('if [ -z "$name" ]; then\n  echo empty\nfi\nif [ -n "$name" ]; then\n  echo full\nfi')
        low = out.lower()
        self.assertIn("'name' is empty", low)
        self.assertIn("'name' is not empty", low)

    def test_dir_test(self):
        out = bash('if [ -d "$backup_dir" ]; then\n  echo yes\nfi')
        self.assertIn("there is a folder named in 'backup_dir'", out)

    def test_for_in_list_of_words(self):
        out = bash(
            """
            for fruit in apple banana cherry; do
                echo "$fruit"
            done
            """
        )
        low = out.lower()
        self.assertIn("go through these one at a time", low)
        self.assertIn('"apple"', low)
        self.assertIn("call each one 'fruit' and do the following:", low)

    def test_for_range_brace_expansion(self):
        out = bash("for i in {1..5}; do\n  echo $i\ndone")
        low = out.lower()
        self.assertIn("count from 1 to 5", low)
        self.assertIn("call the current number 'i' and do the following:", low)

    def test_for_over_program_inputs(self):
        out = bash('for arg in "$@"; do\n  echo "$arg"\ndone')
        low = out.lower()
        self.assertIn("every input given to the program", low)
        self.assertIn("call each one 'arg' and do the following:", low)

    def test_while_loop_with_condition(self):
        out = bash("while [ $tries -lt 3 ]; do\n  tries=$((tries + 1))\ndone")
        low = out.lower()
        self.assertIn("keep repeating the following as long as", low)
        self.assertIn("'tries' is less than 3", low)

    def test_while_true_forever(self):
        out = bash("while true; do\n  sleep 1\ndone")
        low = out.lower()
        self.assertIn("over and over, without end", low)
        self.assertIn("wait for 1 second", low)

    def test_until_loop(self):
        out = bash('until [ -e "done.txt" ]; do\n  sleep 5\ndone')
        low = out.lower()
        self.assertIn("keep repeating the following until", low)
        self.assertIn("file or folder called 'done.txt'", low)

    def test_case_statement(self):
        out = bash(
            """
            case "$1" in
                start)
                    echo "starting"
                    ;;
                stop|halt)
                    echo "stopping"
                    ;;
                *)
                    echo "unknown"
                    ;;
            esac
            """
        )
        low = out.lower()
        self.assertIn("pick whichever of the following cases matches", low)
        self.assertIn('if it is "start"', low)
        self.assertIn('if it is "stop" or "halt"', low)
        self.assertIn("if it is anything else", low)

    def test_function_definition_both_forms(self):
        out = bash(
            """
            greet() {
                echo "hi"
            }
            function cleanup {
                rm -f temp.txt
            }
            greet
            """
        )
        low = out.lower()
        self.assertIn(
            "define a set of instructions called 'greet'. here is what it does:",
            low,
        )
        self.assertIn(
            "define a set of instructions called 'cleanup'. here is what it "
            "does:",
            low,
        )
        self.assertIn("run the set of instructions called 'greet'", low)

    def test_positional_inputs_inside_function(self):
        out = bash('welcome() {\n  echo "Hi $1"\n}')
        self.assertIn("the first input given to these instructions", out)

    def test_nesting_produces_deeper_indentation(self):
        out = bash(
            """
            for i in {1..3}; do
                if [ $i -gt 1 ]; then
                    echo "$i"
                fi
            done
            """
        )
        lines = out.splitlines()
        loop_line = next(l for l in lines if "Count from 1 to 3" in l)
        if_line = next(l for l in lines if "is more than 1" in l)
        echo_line = next(l for l in lines if "Display" in l)
        indent = lambda l: len(l) - len(l.lstrip())
        self.assertLess(indent(loop_line), indent(if_line))
        self.assertLess(indent(if_line), indent(echo_line))


class TestBashCommandsAndPlumbing(unittest.TestCase):
    def test_local_and_export(self):
        out = bash('setup() {\n  local name="Amy"\n  export MODE=fast\n}')
        low = out.lower()
        self.assertIn("'name'", low)
        self.assertIn("only inside these instructions", low)
        self.assertIn("'mode'", low)
        self.assertIn("share it with any other programs", low)

    def test_read_with_prompt(self):
        out = bash('read -p "Your name: " name')
        low = out.lower()
        self.assertIn('ask the person at the keyboard: "your name: "', low)
        self.assertIn("save their answer as a value called 'name'", low)

    def test_common_file_commands(self):
        out = bash(
            """
            mkdir -p "$backup_dir"
            cp notes.txt notes.bak
            mv draft.txt final.txt
            rm -rf old_folder
            cd "$HOME"
            """
        )
        low = out.lower()
        self.assertIn("make a new folder named in 'backup_dir'", low)
        self.assertIn("copy 'notes.txt' to 'notes.bak'", low)
        self.assertIn("move (or rename) 'draft.txt' to 'final.txt'", low)
        self.assertIn("delete the folder 'old_folder' and everything inside it", low)
        self.assertIn("go into the folder", low)

    def test_tar_pack_and_unpack(self):
        out = bash('tar -czf "$archive" "$source_dir"\ntar -xzf backup.tar.gz')
        low = out.lower()
        self.assertIn("pack the file or folder named in 'source_dir'", low)
        self.assertIn("compressed archive file named in 'archive'", low)
        self.assertIn("unpack everything inside", low)

    def test_pipe_chain(self):
        out = bash("cat names.txt | sort")
        low = out.lower()
        self.assertIn("entire contents of the file 'names.txt'", low)
        self.assertIn("hand everything it prints to the next step", low)
        self.assertIn("arrange the lines", low)

    def test_and_chain_after_test(self):
        out = bash('[ -f cache.txt ] && rm cache.txt')
        low = out.lower()
        self.assertIn("if there is a file called 'cache.txt'", low)
        self.assertIn("delete the file 'cache.txt'", low)

    def test_or_chain_reads_as_if_that_fails(self):
        out = bash("make_backup || exit 1")
        low = out.lower()
        self.assertIn("if that fails", low)
        self.assertIn("stop the whole script", low)

    def test_redirection_to_file_and_append(self):
        # a redirected echo never reaches the screen, so the sentence has to
        # open with the file — a reader who stops halfway must not be misled
        out = bash('echo "start" > log.txt\necho "more" >> log.txt')
        low = out.lower()
        self.assertIn(
            "write the message \"start\" into the file 'log.txt' "
            "(replacing anything already there)",
            low,
        )
        self.assertIn(
            "add the message \"more\" onto the end of the file 'log.txt'", low
        )
        self.assertNotIn("on the screen", low)

    def test_dev_null_silencing(self):
        out = bash("ping -c 1 example.com > /dev/null 2>&1")
        low = out.lower()
        self.assertIn("hiding any messages or complaints it prints", low)

    def test_special_variables(self):
        out = bash('echo "$#"\necho "$?"')
        low = out.lower()
        self.assertIn("how many inputs were given to the program", low)
        self.assertIn("success report of the previous step", low)

    def test_array_literal_and_count(self):
        out = bash('colors=(red green blue)\necho "${#colors[@]}"')
        low = out.lower()
        self.assertIn("create a list called 'colors'", low)
        self.assertIn('"red"', low)
        self.assertIn("how many items the list 'colors' holds", low)

    def test_parameter_default_expansion(self):
        out = bash('name="${1:-friend}"\necho "Hi $name"')
        low = out.lower()
        self.assertIn("or", low)
        self.assertIn("if it is empty", low)

    def test_heredoc_is_graceful(self):
        out = bash(
            """
            cat <<EOF
            Dear reader,
            this is a letter.
            EOF
            echo "after"
            """
        )
        low = out.lower()
        self.assertIn("block of text written on the lines just below", low)
        self.assertIn("down to the line that says eof", low)
        self.assertNotIn("dear reader", low)
        self.assertIn('display the message "after"', low)

    def test_set_e_is_explained(self):
        out = bash("set -e")
        self.assertIn("the moment any step fails", out)

    def test_shift_break_continue_exit_zero(self):
        out = bash("shift\nbreak\ncontinue\nexit 0")
        low = out.lower()
        self.assertIn("slide the remaining inputs forward", low)
        self.assertIn(
            "stop repeating right here and move on to whatever comes after "
            "this repeating block.",
            low,
        )
        self.assertIn("skip the rest of this round and start the next round.", low)
        self.assertIn("everything went fine", low)
        self.assertNotIn("loop", low)

    def test_garbage_input_does_not_crash(self):
        garbage = ")))((( fi done esac ;; << $((((( '''\x00\xff~ [[ ]] do |&&|"
        out = translate(garbage, language="bash")
        self.assertTrue(out.strip())
        out2 = translate("", language="bash")
        self.assertIn("empty", out2.lower())

    def test_unmatched_structure_does_not_crash(self):
        out = bash("if [ -f x ]; then\nfor i in\ndone\nfi\nfi\ndone\nesac\n}")
        self.assertTrue(out.strip())


class TestBashDetection(unittest.TestCase):
    def test_autodetection_picks_bash(self):
        snippet = textwrap.dedent(
            """
            #!/bin/bash
            backups="$HOME/backups"
            mkdir -p "$backups"
            if [ -d "$backups" ]; then
                echo "ready"
            fi
            for f in *.txt; do
                echo "$f"
            done
            """
        )
        self.assertEqual(detect_language(snippet), "bash")

    def test_aliases_and_extension(self):
        out = translate('echo "hi"', language="sh")
        self.assertIn("Bash program", out)
        out = translate('echo "hi"', language="zsh")
        self.assertIn("Bash program", out)
        self.assertEqual(detect_language('echo "hi"', filename="run.sh"), "bash")
        self.assertEqual(detect_language('echo "hi"', filename="run.bash"), "bash")

    def test_no_banned_jargon_in_common_output(self):
        out = bash(
            """
            #!/bin/sh
            files=(a.txt b.txt)
            for f in "${files[@]}"; do
                grep -q "todo" "$f" && echo "$f has chores"
            done
            """
        ).lower()
        for word in ("iterate", "boolean", "string", "integer", "increment",
                     "parameter", "concatenate", "null", "variable", "array"):
            self.assertNotIn(word, out)


class TestBashRegressions(unittest.TestCase):
    def test_while_read_from_file_names_the_file(self):
        out = bash(
            """
            while read -r line; do
              echo "$line"
            done < names.txt
            """
        )
        self.assertIn("Read the file 'names.txt' one line at a time", out)
        self.assertNotIn("incoming text", out)

    def test_while_read_without_redirect_reads_incoming_text(self):
        out = bash('while read -r line; do\n  echo "$line"\ndone')
        self.assertIn("Read the incoming text one line at a time", out)

    def test_if_with_two_bracket_tests_joined_by_and(self):
        out = bash(
            """
            if [ "$a" -gt 5 ] && [ "$b" -lt 3 ]; then
              cp file.txt backup.txt
            fi
            """
        )
        self.assertIn("If 'a' is more than 5 and 'b' is less than 3", out)
        self.assertNotIn("`5 ]`", out)
        self.assertNotIn('`[ "$b"`', out)

    def test_if_with_two_bracket_tests_joined_by_or(self):
        out = bash('if [ "$a" -gt 5 ] || [ "$b" -lt 3 ]; then\n  ls\nfi')
        self.assertIn("If 'a' is more than 5 or 'b' is less than 3", out)

    def test_grep_piped_to_wc_counts_lines(self):
        out = bash('grep "error" log.txt | wc -l')
        self.assertIn('every line containing the text "error"', out)
        self.assertNotIn("the text the text", out)
        self.assertIn("count how many lines its input holds", out.lower())


class TestBashErrorRedirects(unittest.TestCase):
    """`2> file` sends only the complaints, and the 2 is not an input."""

    def test_stderr_to_file_is_not_a_phantom_argument(self):
        out = bash("grep foo file.txt 2> errors.log")
        self.assertIn("saving any complaints it prints into the file "
                      "'errors.log'", out)
        self.assertNotIn("the file '2'", out)
        self.assertNotIn("saving whatever it prints", out)

    def test_stderr_append_to_file(self):
        out = bash("mycmd 2>> err.log")
        self.assertIn("adding any complaints it prints onto the end of the "
                      "file 'err.log'", out)
        self.assertNotIn("giving it 2", out)

    def test_stdout_and_stderr_to_separate_files(self):
        out = bash("make build > out.log 2> err.log")
        self.assertIn("saving whatever it prints into the file 'out.log'", out)
        self.assertIn("saving any complaints it prints into the file "
                      "'err.log'", out)
        self.assertNotIn("Run this instruction", out)

    def test_stderr_to_dev_null_hides_only_complaints(self):
        out = bash("cmd 2>/dev/null")
        self.assertIn("hiding any complaints it prints", out)
        self.assertNotIn("giving it 2", out)

    def test_plain_redirects_still_describe_normal_output(self):
        self.assertIn(
            "saving whatever it prints into the file 'out.txt'",
            bash("cmd > out.txt"),
        )
        self.assertIn(
            "adding whatever it prints onto the end of the file 'out.txt'",
            bash("cmd >> out.txt"),
        )
        self.assertIn("hiding whatever it prints", bash("cmd >/dev/null"))
        self.assertIn(
            "hiding any messages or complaints it prints",
            bash("cmd >/dev/null 2>&1"),
        )
        self.assertIn(
            "hiding any messages or complaints it prints", bash("cmd &>/dev/null")
        )
        self.assertIn(
            "sending its complaints to the same place as its normal messages",
            bash("cmd 2>&1"),
        )
        self.assertIn("as an error message", bash('echo "oops" >&2'))

    def test_both_streams_to_one_file(self):
        out = bash("cmd &> all.log")
        self.assertIn("everything it prints (complaints included)", out)
        self.assertIn("'all.log'", out)

    def test_input_redirect_names_the_file(self):
        out = bash("sort < in.txt")
        self.assertIn("reading its input from the file 'in.txt'", out)
        self.assertNotIn("the file '<'", out)

    def test_input_and_output_redirect_together(self):
        out = bash("sort < in.txt > out.txt")
        self.assertIn("reading its input from the file 'in.txt'", out)
        self.assertIn("saving whatever it prints into the file 'out.txt'", out)


class TestBashArithmeticBrackets(unittest.TestCase):
    """Brackets change the order a sum happens in and must not be dropped."""

    def test_bracketed_average_is_not_flattened(self):
        out = bash("avg=$(( (first + second) / 2 ))")
        self.assertIn("`(first + second) / 2`", out)
        self.assertNotIn("'first' plus 'second' divided by 2", out)

    def test_bracketed_sum_inside_a_message(self):
        out = bash('echo "Average is $(( (a + b) / 2 ))"')
        self.assertIn("`(a + b) / 2`", out)
        self.assertNotIn("'a' plus 'b' divided by 2", out)

    def test_bracketed_sum_inside_a_check(self):
        out = bash("if (( (x + y) * 2 > 10 )); then\n  echo hi\nfi")
        self.assertIn("`(x + y) * 2`", out)
        self.assertNotIn("'x' plus 'y' times 2", out)

    def test_bracketed_remainder_is_not_flattened(self):
        out = bash("n=$(( (total + 1) % 3 ))")
        self.assertIn("`(total + 1) % 3`", out)
        self.assertNotIn("the remainder of dividing 'total'", out)

    def test_plain_sums_are_still_spelled_out(self):
        self.assertIn("'a' plus 'b'", bash("x=$(( a + b ))"))
        self.assertIn("'a' times 'b'", bash("x=$(( a * b ))"))
        self.assertIn(
            "the remainder of dividing 'total' by 3", bash("n=$(( total % 3 ))")
        )


class TestBashEscapes(unittest.TestCase):
    """A `\\n` is a line break, not the letter n."""

    def test_printf_newline_leaves_no_stray_letter(self):
        out = bash('printf "Total: %d items\\n" "$count"')
        self.assertIn("items", out)
        self.assertNotIn("itemsn", out)

    def test_echo_newline_escape_does_not_glue_an_n_in(self):
        out = bash('echo "Line1\\nLine2"')
        self.assertNotIn("Line1nLine2", out)
        self.assertIn("Line1 Line2", out)

    def test_echo_tab_escape_does_not_leave_a_t(self):
        out = bash('echo -e "a\\tb"')
        self.assertNotIn('"atb"', out)
        self.assertIn('"a b"', out)

    def test_escaped_quotes_and_dollars_are_kept(self):
        self.assertIn('say "hi"', bash('echo "say \\"hi\\""'))
        self.assertIn("cost $5", bash('echo "cost \\$5"'))


class TestBashEchoSeveralWords(unittest.TestCase):
    """Raw shell syntax must never leak into the plain-English message."""

    def test_quoted_value_among_several_words_is_described(self):
        out = bash('echo "Backup of" "$src" "done"')
        self.assertNotIn("$src", out)
        self.assertIn('"Backup of ___ done"', out)
        self.assertIn("filling the blank in with the value of 'src'", out)

    def test_known_name_among_several_words_is_described(self):
        out = bash('echo "User:" "$USER"')
        self.assertNotIn("$USER", out)
        self.assertIn("the name of the person logged in", out)

    def test_command_output_among_several_words_is_described(self):
        out = bash('echo "Done at" "$(date)"')
        self.assertNotIn("$(date)", out)
        self.assertIn("the current date and time", out)

    def test_single_quoted_dollar_stays_literal(self):
        out = bash("echo 'cost is $5' now")
        self.assertIn('"cost is $5 now"', out)

    def test_plain_words_still_join_into_one_message(self):
        self.assertIn('"one two three"', bash("echo one two three"))


class TestBashBlockRedirects(unittest.TestCase):
    """A redirect written on `done` / `fi` / `}` covers the whole block."""

    def test_loop_output_redirected_on_done(self):
        out = bash('for i in 1 2 3; do\n  echo "$i"\ndone > numbers.txt')
        self.assertIn(
            "Everything the steps above print is saved into the file "
            "'numbers.txt'",
            out,
        )

    def test_group_output_appended_on_closing_brace(self):
        out = bash("{ echo one; } >> combined.txt")
        self.assertIn(
            "Everything the steps above print is added onto the end of the "
            "file 'combined.txt'",
            out,
        )

    def test_if_output_redirected_on_fi(self):
        out = bash("if true; then echo hi; fi > result.txt")
        self.assertIn("'result.txt'", out)
        self.assertIn("the steps above", out)

    def test_loop_complaints_redirected_on_done(self):
        out = bash('for f in a b; do\n  echo "$f"\ndone 2> err.log')
        self.assertIn(
            "Any complaints the steps above print are saved into the file "
            "'err.log'",
            out,
        )

    def test_while_read_keeps_its_source_when_output_also_redirected(self):
        out = bash(
            """
            while read -r line; do
              echo "$line"
            done < in.txt > out.txt
            """
        )
        self.assertIn("Read the file 'in.txt' one line at a time", out)
        self.assertNotIn("incoming text", out)
        self.assertIn(
            "Everything the steps above print is saved into the file "
            "'out.txt'",
            out,
        )

    def test_block_output_thrown_away(self):
        out = bash("for f in a b; do\n  echo x\ndone >/dev/null")
        self.assertIn(
            "Everything the steps above print is thrown away instead of shown",
            out,
        )

    def test_block_piped_onwards_is_not_dropped(self):
        out = bash("for f in a b; do\n  echo x\ndone | sort")
        self.assertIn("Take everything the steps above print", out)
        self.assertIn("in order", out)


class TestBashReadOptions(unittest.TestCase):
    """`-n 1` and `-t 5` take a setting, not a name to store the answer in."""

    def test_read_single_keypress_with_prompt(self):
        out = bash('read -n 1 -p "Continue? " answer')
        self.assertIn('Ask the person at the keyboard: "Continue? "', out)
        self.assertIn("save their answer as a value called 'answer'", out)
        self.assertIn("stopping as soon as they have typed 1 letter", out)
        self.assertNotIn("'1'", out)
        self.assertNotIn("split their answer", out)

    def test_read_with_timeout(self):
        out = bash("read -t 5 answer")
        self.assertIn("save their answer as a value called 'answer'", out)
        self.assertIn("giving up if they take longer than 5 seconds", out)
        self.assertNotIn("'5'", out)

    def test_read_bundled_flags_with_setting(self):
        out = bash("read -rn 1 key")
        self.assertIn("save their answer as a value called 'key'", out)
        self.assertNotIn("'1'", out)

    def test_read_plain_flag_still_works(self):
        out = bash('read -r -p "Name: " name')
        self.assertIn('Ask the person at the keyboard: "Name: "', out)
        self.assertIn("save their answer as a value called 'name'", out)

    def test_read_array_flag_still_names_the_value(self):
        out = bash("read -a items")
        self.assertIn("'items'", out)

    def test_read_two_names_still_splits(self):
        out = bash("read first last")
        self.assertIn("split their answer into values called 'first' and "
                      "'last'", out)


class TestBashPipeDoesNotClaimTheScreen(unittest.TestCase):
    """On the left of a `|` nothing reaches the screen."""

    def test_echo_into_a_program_does_not_say_on_the_screen(self):
        out = bash('echo "scale=2; ($degrees - 32) * 5 / 9" | bc')
        self.assertNotIn("on the screen", out)
        self.assertIn('Take the message "scale=2; (___ - 32) * 5 / 9"', out)
        self.assertIn("filling the blank in with the value of 'degrees'", out)
        self.assertIn("run the program 'bc'", out)

    def test_cat_into_grep_does_not_say_on_the_screen(self):
        out = bash('cat file.txt | grep "x"')
        self.assertNotIn("on the screen", out)
        self.assertIn("Take the entire contents of the file 'file.txt'", out)

    def test_last_link_of_a_pipe_still_reaches_the_screen(self):
        out = bash('cat a.txt | head -n 3')
        self.assertIn("on the screen", out)

    def test_plain_echo_still_reaches_the_screen(self):
        self.assertIn(
            'Display the message "hi" on the screen', bash('echo "hi"')
        )

    def test_middle_link_of_a_three_step_pipe_is_also_silent(self):
        out = bash('cat a.txt | sort | wc -l')
        self.assertNotIn("and display them", out)
        self.assertIn("count how many lines its input holds", out.lower())


class TestBashLookupTables(unittest.TestCase):
    """`declare -A` tables, and keys that must never grow an extra `$`."""

    def test_variable_key_is_not_read_as_a_process_number(self):
        out = bash('printf "%s\\n" "${counts[$word]}"')
        self.assertNotIn("process number", out)
        self.assertNotIn("___word", out)
        self.assertIn("the value of 'word'", out)

    def test_declared_table_names_its_entries(self):
        out = bash('declare -A counts\necho "${counts[$word]}"')
        self.assertIn("Create an empty lookup table called 'counts'", out)
        self.assertIn("the entry named by 'word' in the lookup table 'counts'", out)
        self.assertNotIn("process number", out)

    def test_bare_key_in_a_declared_table_is_a_literal_name(self):
        out = bash('declare -A counts\necho "${counts[cat]}"')
        self.assertIn('the entry named "cat" in the lookup table \'counts\'', out)
        self.assertNotIn("the value of 'cat'", out)

    def test_writing_one_entry_is_translated_not_dumped(self):
        out = bash(
            'declare -A counts\ncounts["$word"]=$(( ${counts["$word"]:-0} + 1 ))'
        )
        self.assertNotIn("Run this instruction", out)
        self.assertIn("Set the entry named by 'word' in the lookup table "
                      "'counts' to", out)
        self.assertIn("(or 0 if it is empty) plus 1", out)

    def test_loop_over_the_entry_names_of_a_table(self):
        out = bash(
            'declare -A counts\nfor word in "${!counts[@]}"; do\n  echo "$word"\ndone'
        )
        self.assertIn("Go through every entry name in the lookup table 'counts'",
                      out)
        self.assertNotIn("`${!counts[@]}`", out)


class TestBashDeclaredKinds(unittest.TestCase):
    """`declare -i` means `+=` is arithmetic, not gluing text on the end."""

    def test_declare_int_says_whole_number(self):
        out = bash("declare -i total_words=0")
        self.assertIn("Create a whole number called 'total_words', starting at 0",
                      out)

    def test_declare_int_without_a_value_still_starts_at_zero(self):
        self.assertIn(
            "Create a whole number called 'files_read', starting at 0",
            bash("declare -i files_read"),
        )

    def test_plus_equals_on_a_whole_number_increases_it(self):
        out = bash("declare -i total=0\ntotal+=1")
        self.assertIn("Increase 'total' by 1", out)
        self.assertNotIn("onto the end of 'total'", out)

    def test_plus_equals_on_plain_text_still_glues_on_the_end(self):
        out = bash('msg="hi"\nmsg+=" there"')
        self.assertIn('Add the text " there" onto the end of \'msg\'', out)

    def test_declare_array_says_list(self):
        self.assertIn("Create an empty list called 'items'", bash("declare -a items"))

    def test_local_table_keeps_its_inside_only_note(self):
        out = bash("g() {\n  local -A m\n}")
        self.assertIn("Create an empty lookup table called 'm'", out)
        self.assertIn("only inside these instructions", out)

    def test_numbered_slot_of_a_list_is_written_in_words(self):
        self.assertIn("Set the first item in the list 'arr' to 5", bash("arr[0]=5"))


class TestBashLocalScope(unittest.TestCase):
    """A name that only lived inside a function is new again outside it."""

    def test_top_level_name_reused_after_a_function_local_is_created(self):
        out = bash(
            """
            f() {
                local unit="$1"
                echo "$unit"
            }
            unit="$2"
            other="$3"
            """
        )
        self.assertIn("Create a value called 'unit' and set it to the second "
                      "input given to the program", out)
        self.assertNotIn("Change 'unit'", out)

    def test_top_level_name_is_still_changed_when_it_really_existed(self):
        out = bash('count=0\ncount=5')
        self.assertIn("Change 'count' to 5", out)


class TestBashFileArgumentsReadAsEnglish(unittest.TestCase):
    def test_mv_with_two_values_names_the_files(self):
        out = bash('mv "$tmp" "$TODO_FILE"')
        self.assertIn("Move (or rename) the file named in 'tmp' to the file "
                      "named in 'TODO_FILE'", out)

    def test_cp_with_two_values_names_the_files(self):
        self.assertIn(
            "Copy the file named in 'a' to the file named in 'b'",
            bash('cp "$a" "$b"'),
        )

    def test_plain_file_names_are_left_alone(self):
        self.assertIn(
            "Move (or rename) 'old.txt' to 'new.txt'", bash("mv old.txt new.txt")
        )

    def test_setting_an_existing_name_from_a_command_reads_as_set_to(self):
        out = bash("local tmp\ntmp=$(mktemp)")
        self.assertIn("Set 'tmp' to the name of a brand-new scratch file", out)
        self.assertNotIn("Set 'tmp' holding", out)


class TestBashHeadTailAndSortFlags(unittest.TestCase):
    def test_head_line_count_from_a_value_is_not_a_file(self):
        out = bash('head -n "$TOP_N"')
        self.assertNotIn("the file named in 'TOP_N'", out)
        self.assertNotIn('"$TOP_N"', out)
        self.assertIn("as many lines as the value of 'TOP_N' says", out)
        self.assertIn("of its input", out)

    def test_head_with_a_number_and_a_file_still_works(self):
        self.assertIn(
            "only the first 5 lines of the file 'log.txt'", bash("head -5 log.txt")
        )
        self.assertIn(
            "only the first 3 lines of the file 'log.txt'",
            bash("head -n 3 log.txt"),
        )

    def test_tail_reads_its_input_when_only_a_count_is_given(self):
        self.assertIn("only the last 3 lines of its input", bash("tail -n 3"))

    def test_sort_reverse_numeric_says_biggest_first(self):
        self.assertIn("in order from the biggest number down", bash("sort -rn"))

    def test_sort_numeric_says_smallest_first(self):
        self.assertIn("in order from the smallest number up", bash("sort -n"))

    def test_sort_reverse_alone_is_alphabetical(self):
        self.assertIn("in reverse alphabetical order", bash("sort -r"))

    def test_plain_sort_is_unchanged(self):
        self.assertIn(
            "Arrange the lines of its input in order and display them",
            bash("sort"),
        )

    def test_sort_unique_mentions_dropping_repeats(self):
        self.assertIn("dropping repeats", bash("sort -u"))


class TestBashSharedVoice(unittest.TestCase):
    """The wording every language in this project shares for the same idea."""

    def test_function_definition_uses_the_shared_sentence(self):
        out = bash('greet() {\n  echo "hi"\n}')
        self.assertIn(
            "Define a set of instructions called 'greet'. Here is what it does:",
            out,
        )
        self.assertNotIn("to use later in the script", out)

    def test_loop_over_a_list_uses_the_shared_sentence(self):
        out = bash('files=(a b)\nfor f in "${files[@]}"; do\n  echo "$f"\ndone')
        self.assertIn(
            "Go through 'files' one item at a time; call each one 'f' and do "
            "the following:",
            out,
        )

    def test_loop_over_command_output_shares_the_naming_clause(self):
        out = bash('for w in $(ls); do\n  echo "$w"\ndone')
        self.assertIn("call each one 'w' and do the following:", out)

    def test_while_read_shares_the_naming_clause(self):
        out = bash('while read -r line; do\n  echo "$line"\ndone')
        self.assertIn(
            "Read the incoming text one line at a time; call each line 'line' "
            "and do the following:",
            out,
        )

    def test_growing_a_value_into_itself_reads_as_increase(self):
        out = bash("total=0\nprice=2\ntotal=$((total + price))")
        self.assertIn("Increase 'total' by 'price'.", out)
        self.assertNotIn("Change 'total' to 'total' plus 'price'", out)

    def test_shrinking_a_value_into_itself_reads_as_decrease(self):
        out = bash("tries=5\ntries=$((tries - 1))")
        self.assertIn("Decrease 'tries' by 1.", out)
        self.assertNotIn("'tries' minus 1", out)

    def test_arithmetic_block_assignment_also_reads_as_increase(self):
        self.assertIn(
            "Increase 'count' by 1.", bash("count=0\n((count = count + 1))")
        )

    def test_multiplying_into_itself_reads_as_multiply(self):
        out = bash("total=1\ntotal=$((total * 2))")
        self.assertIn("Multiply 'total' by 2.", out)
        self.assertNotIn("'total' times 2", out)

    def test_dividing_into_itself_reads_as_divide(self):
        out = bash("total=8\ntotal=$((total / 2))")
        self.assertIn("Divide 'total' by 2.", out)
        self.assertNotIn("'total' divided by 2", out)

    def test_multiply_and_divide_match_their_compound_forms(self):
        out = bash(
            "total=1\n"
            "total=$((total * 3))\n"
            "((total *= 3))\n"
            "total=$((total / 3))\n"
            "((total /= 3))\n"
        )
        self.assertEqual(out.count("Multiply 'total' by 3."), 2)
        self.assertEqual(out.count("Divide 'total' by 3."), 2)

    def test_multiplying_reads_the_same_through_a_dollar_reference(self):
        out = bash("total=1\ntotal=$(($total * 3))\ntotal=$((${total} / 2))")
        self.assertIn("Multiply 'total' by 3.", out)
        self.assertIn("Divide 'total' by 2.", out)

    def test_arithmetic_block_assignment_also_reads_as_multiply(self):
        self.assertIn(
            "Multiply 'total' by 3.", bash("total=1\n((total = total * 3))")
        )

    def test_multiplying_something_else_is_not_folded_into_multiply(self):
        out = bash("total=1\nother=2\ntotal=$((other * 3))")
        self.assertNotIn("Multiply 'total'", out)
        self.assertIn("'other' times 3", out)

    def test_a_longer_product_is_not_folded_into_multiply(self):
        # `total * 3 + 5` multiplies before it adds, and `total / a / b` divides
        # by both — neither is "by 3 + 5" or "by 'a' divided by 'b'".
        out = bash("total=1\ntotal=$((total * 3 + 5))")
        self.assertNotIn("Multiply 'total'", out)
        self.assertIn("`total * 3 + 5`", out)
        out = bash("total=1\ntotal=$((total / a / b))")
        self.assertNotIn("Divide 'total'", out)
        self.assertIn("'total' divided by 'a' divided by 'b'", out)

    def test_a_longer_sum_is_not_folded_into_increase(self):
        out = bash("total=0\ntotal=$((total - a + b))")
        self.assertNotIn("Increase 'total'", out)
        self.assertNotIn("Decrease 'total'", out)
        self.assertIn("`total - a + b`", out)

    def test_leaving_a_loop_early_uses_the_shared_sentence(self):
        out = bash("for f in a b; do\n  break\ndone")
        self.assertIn(
            "Stop repeating right here and move on to whatever comes after "
            "this repeating block.",
            out,
        )

    def test_skipping_a_round_uses_the_shared_sentence(self):
        out = bash("for f in a b; do\n  continue\ndone")
        self.assertIn("Skip the rest of this round and start the next round.", out)

    def test_return_stays_an_exit_status_not_a_handed_back_answer(self):
        """Shell `return` reports success or failure; it hands no value back."""
        out = bash("f() {\n  return 1\n}\ng() {\n  return 0\n}")
        self.assertIn("reporting that they failed (failure code 1)", out)
        self.assertIn("reporting that they worked", out)
        self.assertNotIn("Hand back", out)


class TestBashPathologicalInput(unittest.TestCase):
    def test_stacked_redirects_finish_quickly(self):
        code = "cmd " + "> a.log " * 4000
        self.assertIn("plain English", bash(code))

    def test_wall_of_brackets_in_arithmetic_finishes_quickly(self):
        code = "x=$(( " + "(" * 8000 + "1" + ")" * 8000 + " ))"
        self.assertIn("plain English", bash(code))

    def test_stacked_block_redirects_finish_quickly(self):
        self.assertIn("plain English", bash("done " + "> a.txt " * 3000))

    def test_a_wall_of_unclosed_loops_does_not_stall_the_look_ahead(self):
        # each `for` looks ahead for its own `done`; the shared budget keeps
        # that from turning into a crawl
        code = "for i in 1; do\n" * 2000 + "done | sort\n"
        self.assertIn("plain English", bash(code))


class TestBashRedirectedOutputLeadsWithItsDestination(unittest.TestCase):
    """A redirected command never prints on the screen, so the sentence must
    open with where the text really goes — not correct itself halfway."""

    def test_append_opens_with_the_file(self):
        out = bash('echo "$line" >> "$tmp"')
        self.assertIn(
            "Add the message \"___\" onto the end of the file named in 'tmp'", out
        )
        self.assertIn("filling the blank in with the value of 'line'", out)
        self.assertNotIn("on the screen", out)

    def test_overwrite_opens_with_the_file(self):
        out = bash('echo "hi" > out.txt')
        self.assertIn(
            "Write the message \"hi\" into the file 'out.txt' (replacing "
            "anything already there)",
            out,
        )
        self.assertNotIn("on the screen", out)

    def test_dev_null_says_thrown_away_rather_than_shown(self):
        out = bash('echo "hi" >/dev/null')
        self.assertIn('Throw the message "hi" away instead of showing it', out)
        self.assertNotIn("on the screen", out)

    def test_both_streams_to_one_file_from_a_printing_command(self):
        out = bash('echo "hi" &> all.log')
        self.assertIn("complaints and all", out)
        self.assertIn("'all.log'", out)
        self.assertNotIn("on the screen", out)

    def test_complaints_only_redirect_still_reaches_the_screen(self):
        # `2>` moves the complaints; the normal message really does still show
        out = bash('echo "hi" 2> err.log')
        self.assertIn('Display the message "hi" on the screen', out)
        self.assertIn("saving any complaints it prints into the file 'err.log'", out)

    def test_error_message_redirect_still_reaches_the_screen(self):
        out = bash('echo "oops" >&2')
        self.assertIn("on the screen", out)
        self.assertIn("as an error message", out)

    def test_file_contents_copied_into_a_file_opens_with_the_file(self):
        out = bash("cat notes.txt > copy.txt")
        self.assertIn(
            "Write the entire contents of the file 'notes.txt' into the file "
            "'copy.txt'",
            out,
        )
        self.assertNotIn("on the screen", out)

    def test_listing_and_sorting_into_a_file_do_not_claim_the_screen(self):
        out = bash("ls > list.txt\nsort names.txt > sorted.txt")
        self.assertNotIn("on the screen", out)
        self.assertNotIn("display them", out)
        self.assertIn("Make a list of the files in the current folder", out)
        self.assertIn("saving whatever it prints into the file 'list.txt'", out)
        self.assertIn("saving whatever it prints into the file 'sorted.txt'", out)

    def test_searching_into_a_file_neither_displays_nor_passes_on(self):
        out = bash('grep "error" log.txt > found.txt')
        self.assertIn(
            'Search the file \'log.txt\' and pick out every line containing '
            'the text "error"',
            out,
        )
        self.assertIn("saving whatever it prints into the file 'found.txt'", out)
        self.assertNotIn("display", out.lower())

    def test_counting_lines_into_a_file_does_not_claim_the_screen(self):
        out = bash("wc -l notes.txt > count.txt")
        self.assertIn("Count how many lines the file 'notes.txt' holds", out)
        self.assertNotIn("display the count", out)

    def test_a_block_of_text_written_into_a_file_opens_with_the_file(self):
        out = bash("cat <<EOF > notes.txt\nhello\nEOF")
        self.assertIn(
            "Write the block of text written on the lines just below (down to "
            "the line that says EOF) into the file 'notes.txt'",
            out,
        )
        self.assertNotIn("on the screen", out)

    def test_a_block_of_text_added_to_a_file_opens_with_the_file(self):
        out = bash("cat <<EOF >> log.txt\nhello\nEOF")
        self.assertIn("onto the end of the file 'log.txt'", out)
        self.assertNotIn("on the screen", out)

    def test_a_plain_block_of_text_still_reaches_the_screen(self):
        out = bash("cat <<EOF\nhello\nEOF")
        self.assertIn("on the screen", out)

    def test_appending_to_dev_null_hides_the_output_and_eats_no_arrow(self):
        out = bash('echo "hi" >> /dev/null')
        self.assertIn('Throw the message "hi" away instead of showing it', out)
        self.assertNotIn('"hi >"', out)
        self.assertNotIn("on the screen", out)

    def test_appending_complaints_to_dev_null_hides_only_complaints(self):
        out = bash("mycmd 2>> /dev/null")
        self.assertIn("hiding any complaints it prints", out)
        self.assertNotIn("`mycmd 2>`", out)

    def test_an_unknown_command_keeps_its_plain_trailing_clause(self):
        # nothing here ever claimed the screen, so the old wording still fits
        out = bash("mycmd >> out.txt")
        self.assertIn("Run the program 'mycmd'", out)
        self.assertIn("adding whatever it prints onto the end of the file "
                      "'out.txt'", out)


class TestBashLoopWithItsWholeOutputDiverted(unittest.TestCase):
    """`done | cmd` / `done > file` covers every step inside the loop, so the
    steps inside must not claim the screen either."""

    def test_echo_inside_a_piped_loop_is_handed_on_not_shown(self):
        out = bash(
            """
            for f in *.txt; do
              echo "$f"
            done | sort
            """
        )
        self.assertNotIn("on the screen", out)
        self.assertIn(
            'Hand the message "___" on to the next command instead of the '
            "screen",
            out,
        )
        self.assertIn("Take everything the steps above print", out)

    def test_echo_inside_a_loop_redirected_to_a_file_is_not_shown(self):
        out = bash(
            """
            for i in 1 2 3; do
              echo "$i"
            done > numbers.txt
            """
        )
        self.assertNotIn("on the screen", out)
        self.assertIn('Send the message "___" out, but not to the screen', out)
        self.assertIn(
            "Everything the steps above print is saved into the file "
            "'numbers.txt'",
            out,
        )

    def test_body_of_a_loop_nested_inside_a_piped_loop_is_also_silent(self):
        out = bash(
            """
            for a in 1 2; do
              for b in 3 4; do
                echo "$a$b"
              done
            done | uniq
            """
        )
        self.assertNotIn("on the screen", out)
        self.assertIn("on to the next command", out)

    def test_loop_written_on_one_line_still_silences_its_body(self):
        out = bash('for f in a b; do echo "$f"; done | wc -l')
        self.assertNotIn("on the screen", out)
        self.assertIn("on to the next command", out)

    def test_two_nested_loops_written_on_one_line_find_the_right_closer(self):
        out = bash("for a in 1; do for b in 2; do echo x; done; done | sort")
        self.assertNotIn("on the screen", out)
        self.assertIn("on to the next command", out)

    def test_a_plain_loop_beside_a_piped_one_keeps_its_screen_wording(self):
        out = bash(
            'for a in 1; do echo "x"; done; for b in 2; do echo "y"; done | sort'
        )
        self.assertIn('Display the message "x" on the screen', out)
        self.assertIn('Hand the message "y" on to the next command', out)

    def test_only_the_loops_complaints_redirected_leaves_the_screen_alone(self):
        out = bash(
            """
            for f in a b; do
              echo "$f"
            done 2> err.log
            """
        )
        self.assertIn("on the screen", out)
        self.assertIn(
            "Any complaints the steps above print are saved into the file "
            "'err.log'",
            out,
        )

    def test_loop_output_sent_to_the_error_stream_still_reaches_the_screen(self):
        out = bash("for f in a b; do\n  echo x\ndone >&2")
        self.assertIn("on the screen", out)

    def test_a_loop_that_never_closes_keeps_the_plain_wording(self):
        # nothing to look ahead to: better plain than wrong
        out = bash("for f in a b; do\n  echo x")
        self.assertIn("on the screen", out)

    def test_steps_after_a_piped_loop_reach_the_screen_again(self):
        out = bash('for f in a b; do echo x; done | sort\necho "after"')
        self.assertIn('Display the message "after" on the screen', out)

    def test_a_plain_loop_still_prints_on_the_screen(self):
        out = bash('for x in a b; do\n  echo "plain"\ndone')
        self.assertIn('Display the message "plain" on the screen', out)

    def test_body_of_a_piped_if_does_not_claim_the_screen(self):
        out = bash('if true; then\n  echo "hi"\nfi | sort')
        self.assertNotIn("on the screen", out)
        self.assertIn('Hand the message "hi" on to the next command', out)
        self.assertIn("Take everything the steps above print", out)

    def test_body_of_a_piped_case_does_not_claim_the_screen(self):
        out = bash('case "$x" in\n  a) echo "hi";;\nesac | sort')
        self.assertNotIn("on the screen", out)
        self.assertIn("on to the next command", out)

    def test_body_of_a_grouped_block_written_to_a_file_is_not_shown(self):
        out = bash("{ echo one; } >> combined.txt")
        self.assertNotIn("on the screen", out)
        self.assertIn('Send the text "one" out, but not to the screen', out)
        self.assertIn(
            "Everything the steps above print is added onto the end of the "
            "file 'combined.txt'",
            out,
        )

    def test_a_function_defined_inside_a_piped_loop_is_counted_correctly(self):
        # the `}` closing the function must not be mistaken for the loop's own
        out = bash(
            """
            for i in 1; do
              f() { echo "x"; }
              f
            done | sort
            """
        )
        self.assertNotIn("on the screen", out)
        self.assertIn("Take everything the steps above print", out)

    def test_a_brace_on_its_own_line_belongs_to_the_function_header(self):
        out = bash(
            """
            for i in 1; do
              f()
              {
                echo "x"
              }
              f
            done | sort
            """
        )
        self.assertNotIn("on the screen", out)
        self.assertIn("Take everything the steps above print", out)

    def test_the_command_after_a_piped_block_still_reaches_the_screen(self):
        # `sort` is the last link, so its own output really is shown
        out = bash('if true; then\n  echo "hi"\nfi | sort')
        self.assertIn("arrange the lines of its input in order and display them",
                      out)


class TestBashKeepsTheProgramsOwnSpacing(unittest.TestCase):
    """Spaces inside quoted text belong to the program, not to us."""

    def test_echo_keeps_leading_spaces(self):
        out = bash('echo "  indented line"')
        self.assertIn('"  indented line"', out)

    def test_printf_keeps_the_leading_spaces_of_its_pattern(self):
        out = bash('printf "  %s\\n" "$name"')
        self.assertIn('"  [the value of \'name\']"', out)

    def test_printf_keeps_runs_of_spaces_between_the_pieces(self):
        out = bash('printf "%s:  %s\\n" "$a" "$b"')
        self.assertIn(":  [the value of 'b']", out)

    def test_printf_with_no_fill_ins_keeps_its_spacing(self):
        out = bash('printf "  plain  text\\n"')
        self.assertIn('"  plain  text"', out)

    def test_printf_still_drops_the_gap_a_trailing_line_break_leaves(self):
        out = bash('printf "Total: %d items\\n" "$count"')
        self.assertIn('items"', out)
        self.assertNotIn("itemsn", out)


if __name__ == "__main__":
    unittest.main()

"""Tests for the command-line front end itself (argument handling, I/O)."""

import io
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from code_decoder import cli

REPO_ROOT = Path(__file__).resolve().parent.parent


def run_cli(args, stdin_bytes=None):
    """Run the CLI in a subprocess and return (exit_code, stdout, stderr)."""
    proc = subprocess.run(
        [sys.executable, "-m", "code_decoder", *args],
        input=stdin_bytes if stdin_bytes is not None else b"",
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        cwd=REPO_ROOT,
    )
    return (
        proc.returncode,
        proc.stdout.decode("utf-8", errors="replace"),
        proc.stderr.decode("utf-8", errors="replace"),
    )


class TestPipedInput(unittest.TestCase):
    def test_plain_utf8_is_translated(self):
        code, out, _ = run_cli(["-l", "python"], b"x = 1\n")
        self.assertEqual(code, 0)
        self.assertIn("Create a value called 'x'", out)

    def test_non_utf8_bytes_do_not_crash(self):
        # Latin-1 accented byte in a comment: must degrade, never traceback.
        code, out, err = run_cli(["-l", "python"], b"x = 1  # caf\xe9\n")
        self.assertEqual(code, 0, err)
        self.assertNotIn("Traceback", err)
        self.assertIn("Create a value called 'x'", out)

    def test_binary_input_does_not_crash(self):
        code, _, err = run_cli(["-l", "python"], bytes(range(256)) * 4)
        self.assertEqual(code, 0, err)
        self.assertNotIn("Traceback", err)

    def test_empty_input_is_handled(self):
        code, out, err = run_cli(["-l", "python"], b"")
        self.assertEqual(code, 0, err)
        self.assertIn("empty", out)

    def test_text_stdin_without_buffer_still_works(self):
        # A StringIO-patched stdin has no .buffer attribute; the CLI must cope.
        real_stdin = sys.stdin
        real_stdout = sys.stdout
        sys.stdin = io.StringIO("x = 1\n")
        sys.stdout = io.StringIO()
        try:
            status = cli.main(["-l", "python"])
            captured = sys.stdout.getvalue()
        finally:
            sys.stdin = real_stdin
            sys.stdout = real_stdout
        self.assertEqual(status, 0)
        self.assertIn("Create a value called 'x'", captured)


class TestFileInput(unittest.TestCase):
    def test_missing_file_reports_cleanly(self):
        code, _, err = run_cli(["no/such/file.py"])
        self.assertEqual(code, 1)
        self.assertIn("cannot read", err)
        self.assertNotIn("Traceback", err)

    def test_extension_picks_the_language(self):
        with tempfile.NamedTemporaryFile("w", suffix=".rb", delete=False) as handle:
            handle.write("puts 'hi'\n")
            path = handle.name
        try:
            code, out, err = run_cli([path])
        finally:
            Path(path).unlink()
        self.assertEqual(code, 0, err)
        self.assertIn("Ruby program", out)


class TestOtherFlags(unittest.TestCase):
    def test_list_names_every_language(self):
        code, out, _ = run_cli(["--list"])
        self.assertEqual(code, 0)
        for name in ("python", "javascript", "java", "go", "ruby", "rust", "php", "bash"):
            self.assertIn(name, out.split())

    def test_unknown_language_exits_two(self):
        code, _, err = run_cli(["-l", "cobol"], b"x = 1\n")
        self.assertEqual(code, 2)
        self.assertIn("No translator", err)

    def test_undetectable_input_exits_two(self):
        code, _, err = run_cli([], b"~~~ !!! ???\n")
        self.assertEqual(code, 2)
        self.assertIn("Could not tell which programming language", err)


if __name__ == "__main__":
    unittest.main()

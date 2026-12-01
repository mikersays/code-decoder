---
type: Playbook
title: Build, run, and test Code Decoder
description: Commands to run the CLI, install the code-decoder command, and run the full or partial unittest suite from the repository root.
tags: [playbook, cli, testing, install]
generated: { by: claude-code/claude-opus-5-5, at: "2026-12-01T15:21:53Z" }
status: draft
sources:
  - id: claude-md
    resource: https://github.com/mikersays/code-decoder/blob/master/CLAUDE.md
    title: CLAUDE.md
    last_modified: "2026-07-28T08:59:58-07:00"
  - id: readme
    resource: https://github.com/mikersays/code-decoder/blob/master/README.md
    title: README.md
    last_modified: "2026-07-28T08:59:58-07:00"
  - id: cli
    resource: https://github.com/mikersays/code-decoder/blob/master/code_decoder/cli.py
    title: code_decoder/cli.py
    last_modified: "2026-07-28T08:59:58-07:00"
  - id: tests-dir
    resource: https://github.com/mikersays/code-decoder/tree/c0f92ce/tests
    title: Count of test methods in tests/ at commit c0f92ce
---

# Prerequisites

You need Python 3.10 or later and nothing else. Run every command from the repository
root.[^readme][^claude-md]

# Run the CLI

The following commands run the decoder without installing it:[^claude-md][^readme]

```sh
python3 -m code_decoder examples/cart.js            # explain one file
cat file | python3 -m code_decoder -l ruby          # pipe input and force the language
python3 -m code_decoder --list                      # list the registered languages
```

The CLI takes an optional `file`, `-l`/`--language`, and `--list`. With no file and no piped
input, it stops with "give me a source file, or pipe code on standard input". It decodes files
and piped bytes as UTF-8 with replacement characters, so invalid bytes do not crash it.[^cli]

The CLI returns the following exit codes:[^cli]

| Code | Meaning |
| --- | --- |
| `0` | Success, or `--list`. |
| `1` | The file could not be read. |
| `2` | Unknown language, or no language detected (`UnknownLanguageError`). |

# Install the command

To use `code-decoder` from anywhere, install the package in editable mode:[^readme]

```sh
pip install -e .
code-decoder examples/weather.go
```

# Run the tests

The tests use stdlib `unittest`, not pytest, and must run from the repository root:[^claude-md]

```sh
python3 -m unittest discover -q                     # full suite
python3 -m unittest tests.test_go -v                # one language's tests
python3 -m unittest tests.test_go.TestName.test_x   # one test
python3 -m unittest tests.test_invariants -q        # never-raise and never-crawl sweep, all languages
```

`CLAUDE.md` gives the full suite as 1017 tests in about 11 seconds.[^claude-md] At commit
`c0f92ce`, `tests/` holds 1017 `test_` methods, which matches.[^tests-dir]

If `tests/test_docs.py` fails after a translator or example change, follow
[Update the site after a code change](update-the-site.md).

[^claude-md]: CLAUDE.md
[^readme]: README.md
[^cli]: code_decoder/cli.py
[^tests-dir]: Count of test methods in tests/ at commit c0f92ce

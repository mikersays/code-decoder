# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

Code Decoder translates source code into plain English for people who cannot read code. Zero dependencies — stdlib only, Python 3.10+. Deterministic rule-based translation; no AI, no network.

## Commands

```sh
python3 -m unittest discover -q                     # full test suite (144 tests, <1s)
python3 -m unittest tests.test_go -v                # one language's tests
python3 -m unittest tests.test_go.TestName.test_x   # single test
python3 -m code_decoder examples/cart.js            # run the CLI on a file
cat file | python3 -m code_decoder -l ruby          # pipe input, forced language
python3 -m code_decoder --list                      # registered languages
```

Tests are stdlib `unittest` (not pytest) and must be run from the repo root.

## Architecture

Everything flows through `code_decoder/core.py`:

- `Translator` (ABC) — one subclass per language, decorated with `@register`, which instantiates it into a module-level registry keyed by `name` and `aliases`. `code_decoder/languages/__init__.py` auto-imports every module in that package via `pkgutil`, so **dropping a new module in `code_decoder/languages/` is all it takes to register a language** — no manual import anywhere. `c_family.py` registers two translators (`c` and `cpp`).
- `translate(code, language=None, filename=None)` — the single public entry point (CLI and tests both go through it). Picks a translator by explicit name, filename extension, or content detection.
- Content detection (`detect_language`) scores the code against every translator's `signature_patterns` regexes; **highest match count wins across all 7 languages**. Adding or loosening a pattern in one language can silently steal detection from another — after touching `signature_patterns`, verify every file in `examples/` still detects correctly when piped without a filename: `cat examples/X | python3 -m code_decoder`.
- `Explanation` — the shared output builder. Translators call `exp.add(depth, sentence)`; render nests by depth (0 = `1.`, 1 = `a)`, 2+ = `-`). Start from `self.new_explanation()` to get the standard intro line.
- Shared line-parsing helpers in core: `iter_code_lines(code)` yields `(depth, line)` for brace languages (handles braces inside string literals), `mask_strings(line)`, `quote(name)`.

Per-language translators (`code_decoder/languages/*.py`) are large (1.3–2.3k lines each) rule-based line/AST walkers. Python uses the stdlib `ast` module with a line-by-line fallback on `SyntaxError`; the others are structure-aware line translators.

## Invariants

- `translate()` must **never raise**, on any input. Unrecognized lines get a graceful fallback ("Run this instruction: `...`"); garbage input is covered by tests.
- Output must stay readable by someone with zero programming knowledge. Banned jargon includes: instantiate, iterate, boolean, string, integer, increment, invoke, parameter, concatenate, index, null — say "create", "repeat for each", "true/false value", "text", "whole number", "increase by 1", etc. When an expression is too gnarly to translate, quote it verbatim in backticks — being vague is acceptable, being wrong is not.
- Tests assert on plain-English **substrings** of the output. If you reword a translator's phrasing, the corresponding `tests/test_<module>.py` assertions need updating (never delete tests to make them pass).
- `examples/` files double as end-to-end and auto-detection fixtures; keep them translating cleanly.

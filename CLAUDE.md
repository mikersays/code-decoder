# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

Code Decoder translates source code into plain English for people who cannot read code. Zero dependencies — stdlib only, Python 3.10+. Deterministic rule-based translation; no AI, no network.

## Commands

```sh
python3 -m unittest discover -q                     # full test suite (1017 tests, ~11s)
python3 -m unittest tests.test_go -v                # one language's tests
python3 -m unittest tests.test_go.TestName.test_x   # single test
python3 -m unittest tests.test_invariants -q        # never-raise / never-crawl sweep, all languages
python3 -m code_decoder examples/cart.js            # run the CLI on a file
cat file | python3 -m code_decoder -l ruby          # pipe input, forced language
python3 -m code_decoder --list                      # registered languages
```

Tests are stdlib `unittest` (not pytest) and must be run from the repo root.

## Architecture

Everything flows through `code_decoder/core.py`:

- `Translator` (ABC) — one subclass per language, decorated with `@register`, which instantiates it into a module-level registry keyed by `name` and `aliases`. `code_decoder/languages/__init__.py` auto-imports every module in that package via `pkgutil`, so **dropping a new module in `code_decoder/languages/` is all it takes to register a language** — no manual import anywhere. `c_family.py` registers two translators (`c` and `cpp`).
- `translate(code, language=None, filename=None)` — the single public entry point (CLI and tests both go through it). Picks a translator by explicit name, filename extension, or content detection.
- Content detection (`detect_language`) scores the code against every translator's `signature_patterns` regexes; **highest match count wins across all 10 languages**. Adding or loosening a pattern in one language can silently steal detection from another — after touching `signature_patterns`, verify every file in `examples/` still detects correctly when piped without a filename: `cat examples/X | python3 -m code_decoder`.
- `Explanation` — the shared output builder. Translators call `exp.add(depth, sentence)`; render nests by depth (0 = `1.`, 1 = `a)`, 2+ = `-`). Start from `self.new_explanation()` to get the standard intro line.
- Shared line-parsing helpers in core: `iter_code_lines(code)` yields `(depth, line)` for brace languages (handles braces inside string literals), `mask_strings(line)`, `quote(name)`.
- Two optional pre-passes run *before* `iter_code_lines` (C/C++, Java, JavaScript call them; add the call yourself if a new brace language needs them): `join_wrapped_lines(code)` puts a wrapped bracket list or an Allman-style lone `{` back onto the line it belongs to — it deliberately refuses to join when the brackets wrap a block of their own, since that would bury real steps inside one sentence; `join_multiline_strings(code)` folds a backtick text block onto one line with `[new line]` markers (JavaScript only, so far).

Per-language translators (`code_decoder/languages/*.py`) are large (1.3–2.3k lines each) rule-based line/AST walkers. Python uses the stdlib `ast` module with a line-by-line fallback on `SyntaxError`; most others are structure-aware line translators built on `iter_code_lines`. Bash is not brace-structured, so `bash.py` has its own stack-based walker (if/fi, do/done, case/esac); don't reach for `iter_code_lines` there.

## Invariants

- `translate()` must **never raise**, on any input. Unrecognized lines get a graceful fallback ("Run this instruction: `...`"); garbage input is covered by tests.
- Output must stay readable by someone with zero programming knowledge. Banned jargon includes: instantiate, iterate, boolean, string, integer, increment, invoke, parameter, concatenate, index, null — say "create", "repeat for each", "true/false value", "text", "whole number", "increase by 1", etc. When an expression is too gnarly to translate, quote it verbatim in backticks — being vague is acceptable, being wrong is not.
- Tests assert on plain-English **substrings** of the output. If you reword a translator's phrasing, the corresponding `tests/test_<module>.py` assertions need updating (never delete tests to make them pass).
- `examples/` files double as end-to-end and auto-detection fixtures; keep them translating cleanly.
- `translate()` must also never *hang*: expression splitters must stay roughly linear on pathological input (100k-char lines, thousands of nested parens). `ruby.py`, `rust.py`, and `java.py` use recursion-depth caps that degrade to verbatim backtick fallbacks — keep that convention when adding recursive expression describers. `tests/test_invariants.py` enforces never-raise and never-crawl for **every** registered language automatically, so a new language module is covered the moment it registers; the classic offenders are lazy regexes with two variable-length runs (`/\*+(.*?)\*+/` on an unterminated comment went cubic in four translators) and per-line rescans of a multi-line literal.
- The GitHub Pages site (`docs/`) embeds the decoder twice: `docs/assets/py/` is a byte-for-byte vendored copy of `code_decoder/` (listed in `manifest.txt`, loaded by Pyodide) and `docs/assets/demos.js` holds pre-rendered translations of every `examples/` file. **Any change to a translator or example requires re-vendoring the copy and regenerating demos.js** — run `python3 tools/build_site.py` from the repo root. This is no longer a thing to remember: `tests/test_docs.py` fails until you do, and it also pins the hardcoded hero translation in `docs/assets/app.js` and the README's quoted source, quoted output and language table to what the code actually produces.

## One voice: the shared glossary

All ten languages describe the same idea with the same words — the site's promise is "Ten languages, one voice", and a reader who decodes a Python file then a Go file must not have to learn the vocabulary twice. Before rewording anything, check what the other nine already say (`translate()` the equivalent snippet in each); when adding a language, adopt these:

| Idea | Wording |
| --- | --- |
| function | `Define a set of instructions called 'greet'.` + `To use it, you give it 'name' (some text).` (or `It needs nothing to start.`) + `Here is what it does:` |
| what it returns | `When it finishes, it hands back a whole number.` / `It hands nothing back.` — only if your language can know |
| method | `Give every cart an ability called 'label'.` then the same input/return/lead-in sentences. Never "action", "behavior", or "a set of instructions" for a method |
| class/struct | `Define a blueprint called 'Point' for making points. Each one keeps track of:` (`It works like this:` when it lists no fields) |
| loop | `Go through 'items' one item at a time; call each one 'item' and do the following:` |
| accumulate | `Increase 'total' by 'price'.` / `Decrease` / `Multiply 'total' by 3.` / `Divide` — never `Change 'total' to 'total' plus 'price'` |
| break | `Stop repeating right here and move on to whatever comes after this repeating block.` (leaving a switch instead: `Stop here and leave this set of cases.`) |
| continue | `Skip the rest of this round and start the next round.` |
| return | `Hand back 42 as the answer.` |
| types | some text, a whole number, a number with decimals, a true/false value, a list of ..., a lookup table ... |

**Truth outranks uniformity.** Diverge only when converging would make the English *wrong*, and say why in a comment: bash's `return` sets an exit status; Python's constructors and properties are not abilities you call; the accumulate shortcut may only fold in a lone operand, because `total - a + b` and `total * a + b` do not regroup.

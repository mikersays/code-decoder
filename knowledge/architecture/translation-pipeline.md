---
type: Architecture
title: Translation pipeline
description: How translate() picks a translator from the registry, detects the language, and builds the numbered plain-English outline in code_decoder/core.py.
resource: https://github.com/mikersays/code-decoder/blob/master/code_decoder/core.py
tags: [architecture, core, registry, detection]
generated: { by: claude-code/claude-opus-5-5, at: "2026-12-01T15:21:53Z" }
status: draft
sources:
  - id: core
    resource: https://github.com/mikersays/code-decoder/blob/master/code_decoder/core.py
    title: code_decoder/core.py
    last_modified: "2026-07-28T08:59:58-07:00"
  - id: languages-init
    resource: https://github.com/mikersays/code-decoder/blob/master/code_decoder/languages/__init__.py
    title: code_decoder/languages/__init__.py
    last_modified: "2026-07-17T02:02:49-07:00"
  - id: cli
    resource: https://github.com/mikersays/code-decoder/blob/master/code_decoder/cli.py
    title: code_decoder/cli.py
    last_modified: "2026-07-28T08:59:58-07:00"
  - id: claude-md
    resource: https://github.com/mikersays/code-decoder/blob/master/CLAUDE.md
    title: CLAUDE.md
    last_modified: "2026-07-28T08:59:58-07:00"
  - id: wc
    resource: https://github.com/mikersays/code-decoder/tree/c0f92ce/code_decoder/languages
    title: Line counts of the translator modules at commit c0f92ce (wc -l)
---

# Overview

Everything flows through `code_decoder/core.py`.[^claude-md] The CLI, the tests, and the
in-browser site all call one public entry point:
`translate(code, language=None, filename=None)`.[^core]

# Registry

Each language is a subclass of the abstract class `Translator`. A subclass sets the following
attributes:[^core]

- `name`: the canonical lowercase name, such as `"python"`. It must not be empty, or `register`
  raises `ValueError`.
- `display_name`: the name readers see, such as `"Python"`.
- `aliases`: extra names that `--language` accepts.
- `extensions`: file extensions, with the dot, that identify the language.
- `signature_patterns`: regexes whose match counts vote for the language during detection.

The `@register` class decorator instantiates the subclass and stores the instance in `_REGISTRY`
(keyed by `name`) and `_BY_ALIAS` (keyed by `name` and each alias, lowercased).[^core]
`code_decoder/languages/__init__.py` imports every module in its package through `pkgutil`, so a
new module in `code_decoder/languages/` registers itself with no manual import.[^languages-init]
`c_family.py` registers two translators, `c` and `cpp`.[^claude-md]

# Language selection

`translate()` uses the explicit `language` argument when it gets one. Otherwise it calls
`detect_language(code, filename)`, which works in this order:[^core]

1. If `filename` has an extension that some translator lists in `extensions`, that translator wins.
2. Otherwise, every translator scores the code: `score()` sums the matches of each
   `signature_patterns` regex (with `re.MULTILINE`). The highest score wins across all ten
   languages. A score of 0 for every language means no match.

If no language is found, `translate()` raises `UnknownLanguageError`, a subclass of `ValueError`.
An unknown `--language` name raises the same error.[^core] The CLI catches it and exits with
status 2; an unreadable file exits with status 1.[^cli]

Because the scores compete, a new or looser pattern in one language can silently steal detection
from another. After you change `signature_patterns`, pipe every file in `examples/` through the
CLI without a filename and confirm that it still detects correctly.[^claude-md]

# Output

`Explanation` is the shared output builder. A translator calls `exp.add(depth, sentence)`, and
`render()` nests the steps by depth: depth 0 renders as `1.`, depth 1 as `a)`, and depth 2 or
more as `-`.[^claude-md] `Translator.new_explanation()` starts the outline with the standard
intro line, "This is a {label} program. In plain English, here is what it does:".[^core]

# Shared parsing helpers

`core.py` also holds helpers for line-based translators:[^core][^claude-md]

- `iter_code_lines(code)` yields `(depth, line)` pairs for brace languages and handles braces
  inside string literals.
- `mask_strings(line)` and `quote(name)` handle string literals and quoted names.
- `join_wrapped_lines(code)` moves a wrapped bracket list, or an Allman-style lone `{`, back onto
  the line it belongs to. It refuses to join when the brackets wrap a block of their own, because
  that would bury real steps inside one sentence.
- `join_multiline_strings(code)` folds a backtick text block onto one line with `[new line]`
  markers. Only JavaScript uses it so far.

C/C++, Java, and JavaScript call the two `join_*` pre-passes before `iter_code_lines`. A new brace
language must add the call itself if it needs them.[^claude-md]

# Translator modules

Each translator in `code_decoder/languages/` is a large rule-based walker. At commit `c0f92ce`, the
modules range from 1,975 lines (`python.py`) to 3,587 lines (`c_family.py`).[^wc] `CLAUDE.md` still
says 1.3–2.3k lines, which is out of date.[^claude-md]

- Python uses the stdlib `ast` module, with a line-by-line fallback on `SyntaxError`.[^claude-md]
- Most other languages are structure-aware line translators built on `iter_code_lines`.[^claude-md]
- Bash is not brace-structured, so `bash.py` has its own stack-based walker for `if`/`fi`,
  `do`/`done`, and `case`/`esac`. Do not use `iter_code_lines` there.[^claude-md]

See [Never raise, never hang](../decisions/never-raise-never-hang.md) for the rules every
translator must keep.

[^core]: code_decoder/core.py
[^languages-init]: code_decoder/languages/__init__.py
[^cli]: code_decoder/cli.py
[^claude-md]: CLAUDE.md
[^wc]: Line counts of the translator modules at commit c0f92ce (wc -l)

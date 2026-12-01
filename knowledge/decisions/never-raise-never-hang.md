---
type: Decision
title: Never raise, never hang
description: translate() must answer every input with readable text, never an exception and never a long stall, and tests/test_invariants.py enforces this for every registered language.
tags: [decision, invariants, robustness, testing]
generated: { by: claude-code/claude-opus-5-5, at: "2026-12-01T15:21:53Z" }
status: draft
sources:
  - id: claude-md
    resource: https://github.com/mikersays/code-decoder/blob/master/CLAUDE.md
    title: CLAUDE.md
    last_modified: "2026-07-28T08:59:58-07:00"
  - id: test-invariants
    resource: https://github.com/mikersays/code-decoder/blob/master/tests/test_invariants.py
    title: tests/test_invariants.py
    last_modified: "2026-07-28T08:59:58-07:00"
---

# Decision

`translate()` must never raise, on any input. A line that no rule recognizes gets a graceful
fallback: "Run this instruction: `...`".[^claude-md]

`translate()` must also never hang. Expression splitters must stay roughly linear on pathological
input, such as 100k-character lines and thousands of nested parentheses.[^claude-md]

# Conventions

- `ruby.py`, `rust.py`, and `java.py` cap recursion depth and fall back to verbatim backtick
  quotes past the cap. Keep this convention when you add a recursive expression
  describer.[^claude-md]
- Avoid the two classic causes of slowdowns: lazy regexes with two variable-length runs, and
  rescanning a multi-line literal on every line. For example, `/\*+(.*?)\*+/` on an unterminated
  comment went cubic in four translators.[^claude-md]

# Enforcement

`tests/test_invariants.py` runs every registered translator against the same set of hostile
inputs, so a new language is covered as soon as it registers.[^test-invariants] The inputs include
empty text, a 6,000-character line, 3,000 nested parentheses, brackets, and braces, unterminated
text and comments, null bytes, high bytes, Windows line endings, and Unicode.[^test-invariants]

Each input has a budget of `BUDGET_SECONDS = 2.0`. The test file keeps the budget modest so the
whole suite still finishes in seconds; the failures it guards against took 13-23
seconds.[^test-invariants] A second test checks that language detection never raises on
junk.[^test-invariants]

[^claude-md]: CLAUDE.md
[^test-invariants]: tests/test_invariants.py

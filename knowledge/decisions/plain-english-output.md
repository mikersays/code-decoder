---
type: Decision
title: Plain English for readers with no programming knowledge
description: Output avoids programming jargon and quotes code verbatim when a translation would be wrong, because being vague is acceptable and being wrong is not.
tags: [decision, output, wording]
generated: { by: claude-code/claude-opus-5-5, at: "2026-12-01T15:21:53Z" }
status: draft
sources:
  - id: claude-md
    resource: https://github.com/mikersays/code-decoder/blob/master/CLAUDE.md
    title: CLAUDE.md
    last_modified: "2026-07-28T08:59:58-07:00"
  - id: git-ee028b8
    resource: https://github.com/mikersays/code-decoder/commit/ee028b8
    title: "Commit ee028b8: Fix 82 readability defects found by reading the English, not the code"
---

# Decision

The output must stay readable by someone with zero programming knowledge.[^claude-md]

# Rules

The following words are banned jargon, with the plain-English replacements in parentheses where
`CLAUDE.md` gives one:[^claude-md]

- instantiate ("create")
- iterate ("repeat for each")
- boolean ("true/false value")
- string ("text")
- integer ("whole number")
- increment ("increase by 1")
- invoke, parameter, concatenate, index, null

`CLAUDE.md` ends this list with "etc.", so the list is not complete.[^claude-md]

When an expression is too complex to translate, quote it verbatim in backticks. Being vague is
acceptable; being wrong is not.[^claude-md]

# How it is checked

Tests assert on plain-English substrings of the output. If you reword a translator's phrasing,
update the matching assertions in `tests/test_<module>.py`. Never delete tests to make them
pass.[^claude-md]

Commit `ee028b8` records one audit method: write realistic 40-80 line programs in each language
and read the translations as a non-programmer would. That round reproduced every claim before
accepting it: 82 defects were fixed, 15 were rejected as design choices or phrasing preferences,
and 21 were deferred with reasons.[^git-ee028b8]

The shared wording across languages is a separate decision; see
[One voice: the shared glossary](one-voice-glossary.md).

[^claude-md]: CLAUDE.md
[^git-ee028b8]: Commit ee028b8: Fix 82 readability defects found by reading the English, not the code

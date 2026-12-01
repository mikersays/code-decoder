---
type: Decision
title: "One voice: the shared glossary"
description: All ten translators word the same idea with the same sentence, and diverge only when the shared wording would make the English wrong.
tags: [decision, wording, glossary]
generated: { by: claude-code/claude-opus-5-5, at: "2026-12-01T15:21:53Z" }
status: draft
sources:
  - id: claude-md
    resource: https://github.com/mikersays/code-decoder/blob/master/CLAUDE.md
    title: CLAUDE.md
    last_modified: "2026-07-28T08:59:58-07:00"
  - id: git-d60b628
    resource: https://github.com/mikersays/code-decoder/commit/d60b628
    title: "Commit d60b628: Make the ten languages speak with one voice, and enforce the doc invariants"
  - id: git-d762a16
    resource: https://github.com/mikersays/code-decoder/commit/d762a16
    title: "Commit d762a16: Finish the deferred work: honest redirects, and one wording for every idea"
---

# Decision

All ten languages describe the same idea with the same words. The site promises "Ten languages,
one voice", and a reader who decodes a Python file and then a Go file must not have to learn the
vocabulary twice.[^claude-md]

Before the change, the same idea had up to eight wordings: 6 sentences for `break`, 6 for
defining a method, 4 for a self-accumulating total, and 8 for looping over a collection.[^git-d60b628]

# Glossary

The following table is the wording every translator adopts:[^claude-md]

| Idea | Wording |
| --- | --- |
| function | `Define a set of instructions called 'greet'.` + `To use it, you give it 'name' (some text).` (or `It needs nothing to start.`) + `Here is what it does:` |
| what it returns | `When it finishes, it hands back a whole number.` / `It hands nothing back.` Use it only if the language can know. |
| method | `Give every cart an ability called 'label'.` then the same input, return, and lead-in sentences. Never "action", "behavior", or "a set of instructions" for a method. |
| class/struct | `Define a blueprint called 'Point' for making points. Each one keeps track of:` (`It works like this:` when it lists no fields) |
| loop | `Go through 'items' one item at a time; call each one 'item' and do the following:` |
| accumulate | `Increase 'total' by 'price'.` / `Decrease` / `Multiply 'total' by 3.` / `Divide`. Never `Change 'total' to 'total' plus 'price'`. |
| break | `Stop repeating right here and move on to whatever comes after this repeating block.` (leaving a switch instead: `Stop here and leave this set of cases.`) |
| continue | `Skip the rest of this round and start the next round.` |
| return | `Hand back 42 as the answer.` |
| types | some text, a whole number, a number with decimals, a true/false value, a list of ..., a lookup table ... |

Before you reword anything, `translate()` the equivalent snippet in the other nine languages and
check what they already say.[^claude-md]

# Truth outranks uniformity

Diverge only when the shared wording would make the English wrong, and explain why in a code
comment. `CLAUDE.md` names three such cases:[^claude-md]

- Bash's `return` sets an exit status, so it keeps its own sentence.
- Python's constructors and properties are not abilities you call.
- The accumulate shortcut may fold in only a lone operand, because `total - a + b` and
  `total * a + b` do not regroup.

Commit `d762a16` finished the convergence for `*=` and `/=`. The same work found that JavaScript
alone read `total = total - a - b` as "Decrease 'total' by 'a' minus 'b'", which takes away only
one of the two values.[^git-d762a16]

[^claude-md]: CLAUDE.md
[^git-d60b628]: Commit d60b628: Make the ten languages speak with one voice, and enforce the doc invariants
[^git-d762a16]: Commit d762a16: Finish the deferred work: honest redirects, and one wording for every idea

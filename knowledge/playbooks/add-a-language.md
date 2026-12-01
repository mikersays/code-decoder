---
type: Playbook
title: Add a language
description: Steps to add a translator module for a new language, adopt the shared glossary, and keep detection, tests, the README table, and the site demos in step.
tags: [playbook, translators, languages]
generated: { by: claude-code/claude-opus-5-5, at: "2026-12-01T15:21:53Z" }
status: draft
sources:
  - id: readme
    resource: https://github.com/mikersays/code-decoder/blob/master/README.md
    title: README.md
    last_modified: "2026-07-28T08:59:58-07:00"
  - id: claude-md
    resource: https://github.com/mikersays/code-decoder/blob/master/CLAUDE.md
    title: CLAUDE.md
    last_modified: "2026-07-28T08:59:58-07:00"
  - id: test-docs
    resource: https://github.com/mikersays/code-decoder/blob/master/tests/test_docs.py
    title: tests/test_docs.py
    last_modified: "2026-07-28T08:59:58-07:00"
---

# Steps

1. Create a module in `code_decoder/languages/` and subclass `Translator` from
   `code_decoder.core`.[^readme]
2. Decorate the class with `@register`. Set `name` (lowercase, used by `--language`),
   `display_name` (what readers see), optional `aliases`, `extensions` (for file-name detection),
   and `signature_patterns` (regexes that recognize the language in piped code).[^readme]
3. Implement `translate(self, code)`. The name matters: it is the abstract method that
   `Translator` requires. Start from `self.new_explanation()` and add steps with
   `exp.add(depth, sentence)`.[^readme]
4. Word every idea the way [the shared glossary](../decisions/one-voice-glossary.md) does, and
   avoid the jargon listed in [Plain English output](../decisions/plain-english-output.md).[^claude-md]
5. For a brace language, call `join_wrapped_lines` (and `join_multiline_strings` if needed) before
   `iter_code_lines`. See [Translation pipeline](../architecture/translation-pipeline.md).[^claude-md]
6. Pipe every file in `examples/` through `python3 -m code_decoder` without a filename and confirm
   that each one still detects as its own language. New `signature_patterns` compete with all
   the others.[^readme][^claude-md]
7. Add `tests/test_<module>.py` with assertions on plain-English substrings of the
   output.[^claude-md]
8. Add an example program to `examples/`, a row to the README's language table, and an entry to
   `docs/assets/demos.js`. `tests/test_docs.py` checks that the table and the demos cover every
   registered language.[^test-docs]
9. Run `python3 tools/build_site.py`, then the full test suite. See
   [Update the site after a code change](update-the-site.md).

# Example

The README gives this minimal translator:[^readme]

```python
from ..core import Explanation, Translator, register


@register
class KotlinTranslator(Translator):
    name = "kotlin"
    display_name = "Kotlin"
    extensions = (".kt",)
    signature_patterns = (r"^\s*fun\s+\w+\s*\(", r"\bval\s+\w+\s*=")

    def translate(self, code: str) -> Explanation:
        exp = self.new_explanation()
        for line in code.splitlines():
            if line.strip():
                exp.add(0, f"Run this instruction: `{line.strip()}`.")
        return exp
```

# Warnings

- Every module in `code_decoder/languages/` is imported at startup. A module that fails to import
  takes the whole tool down with it.[^readme]
- `tests/test_invariants.py` covers the new language as soon as it registers. It must never
  raise and never stall on hostile input; see
  [Never raise, never hang](../decisions/never-raise-never-hang.md).[^claude-md]

[^readme]: README.md
[^claude-md]: CLAUDE.md
[^test-docs]: tests/test_docs.py

---
type: Decision
title: Deterministic, rule-based translation with no dependencies
description: Code Decoder uses hand-written rules on the Python standard library only, with no AI and no network, so the same code always gives the same explanation.
tags: [decision, design, dependencies]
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
  - id: pyproject
    resource: https://github.com/mikersays/code-decoder/blob/master/pyproject.toml
    title: pyproject.toml
    last_modified: "2026-07-17T02:02:49-07:00"
---

# Decision

Code Decoder translates code with deterministic pattern-matching rules. It uses no AI and no
network, and it depends only on the Python standard library (Python 3.10+).[^claude-md]
`pyproject.toml` declares no runtime dependencies; `setuptools>=68` is a build requirement
only.[^pyproject]

# Consequences

- The same code always produces the same explanation.[^readme]
- No setup beyond Python is needed, and the browser version runs the same package unchanged
  under Pyodide. See [GitHub Pages site](../architecture/github-pages-site.md).
- Tests can assert on exact plain-English substrings of the output.[^claude-md]
- Each language needs its own hand-written translator, which is why the modules in
  `code_decoder/languages/` are large. See [Translation pipeline](../architecture/translation-pipeline.md).
- A construct that no rule recognizes falls back to a verbatim sentence rather than a guess.
  See [Never raise, never hang](never-raise-never-hang.md).

[^claude-md]: CLAUDE.md
[^readme]: README.md
[^pyproject]: pyproject.toml
